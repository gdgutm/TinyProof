import os
import time
import json
import ctypes
import resource
import signal
import subprocess
import tempfile
import traceback
import multiprocessing as mp
from pathlib import Path

from prover.lean.ast_parser import lean4_parser
from prover.workers import ProcessScheduler
from prover.utils import AttrDict


# scripts/setup_lean.sh creates this layout. Mathlib is the official checkout, so its prebuilt
# cache applies; the REPL fork (needed for `ast` output) is built next to it.
LEAN_DIR = Path(os.environ.get('TINYPROOF_LEAN_DIR', Path(__file__).parents[2] / 'lean')).resolve()
LAKE_PATH = Path.home() / '.elan' / 'bin' / 'lake'
DEFAULT_LEAN_WORKSPACE = str(LEAN_DIR / 'mathlib4')
REPL_PATH = LEAN_DIR / 'repl' / '.lake' / 'build' / 'bin' / 'repl'
DEFAULT_REPL_COMMAND = [str(LAKE_PATH), 'env', str(REPL_PATH)]


def check_lean_setup():
    """Fail early: without this, a missing Lean install looks like every proof being wrong."""
    missing = [str(p) for p in (LAKE_PATH, Path(DEFAULT_LEAN_WORKSPACE), REPL_PATH) if not p.exists()]
    if missing:
        raise RuntimeError('Lean is not set up (run scripts/setup_lean.sh). Missing: ' + ', '.join(missing))


def run_repl(command, stdin, cwd, timeout):
    """Run the REPL in its own process group, so a timeout kills Lean and not just `lake`."""
    process = subprocess.Popen(
        command, stdin=stdin, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, encoding='utf-8', cwd=cwd, start_new_session=True,
    )
    try:
        return process.communicate(timeout=timeout)
    except BaseException:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.communicate()
        raise


def verify_lean4_file(code, repl_command=DEFAULT_REPL_COMMAND, lean_workspace=DEFAULT_LEAN_WORKSPACE, last_env=None, verbose=False, timeout=300, allTactics=False, ast=False, premises=False, tactics=False):
    command = dict(cmd=code, allTactics=allTactics, ast=ast, tactics=tactics, premises=premises)
    if last_env is not None:
        command.update(env=last_env)
    message_str = json.dumps(command, ensure_ascii=False)
    if verbose:
        print(message_str)
    start_time = time.time()
    system_messages = ''
    try:
        with tempfile.TemporaryFile(mode='w+', encoding='utf-8') as temp_file:
            temp_file.write(message_str + "\r\n\r\n")
            temp_file.seek(0)
            stdout, system_messages = run_repl(repl_command, temp_file, lean_workspace, timeout)
        result = json.loads(stdout)
        if 'env' not in result:  # a REPL error has no `messages`, so it would otherwise count as a pass
            raise RuntimeError(f'REPL error: {stdout.strip()}')
        ast_results = lean4_parser(code, result['ast']) if 'ast' in result and result['ast'] else {}
        result = {
            "sorries" : result.get('sorries', []), 
            "tactics" : result.get('tactics', []),
            "errors" : [m for m in result.get('messages', []) if m['severity'] == 'error'],
            "warnings" : [m for m in result.get('messages', []) if m['severity'] == 'warning'],
            "infos" : [m for m in result.get('messages', []) if m['severity'] == 'info'],
            "system_messages" : system_messages,
            "system_errors" : None,
            "ast" : ast_results,
            "verified_code" : code,
        }
        result['pass'] = not result['errors']
        result['complete'] = result['pass'] and not result['sorries'] and not any("declaration uses 'sorry'" in warning['data'] or 'failed' in warning['data'] for warning in result['warnings'])
    except Exception:
        result = {
            "pass": False,
            "complete": False,
            "system_errors": traceback.format_exc(),
            "system_messages": system_messages
        }
    result['verify_time'] = time.time() - start_time
    return result


class Lean4ServerProcess(mp.Process):
    def __init__(self, idx, task_queue, request_statuses, lock, extra_args=AttrDict()):
        super().__init__()
        self.idx = idx
        self.task_queue = task_queue
        self.request_statuses = request_statuses
        self.lock = lock
        self.extra_args = extra_args

        self.timeout = extra_args.get('timeout', 300)
        self.memory_limit = extra_args.get('memory_limit', -1)
        self.last_output_time = mp.Value(ctypes.c_double, time.time())
        self.complete_count = mp.Value(ctypes.c_int, 0)
    
    def run(self):
        if self.memory_limit > 0:
            resource.setrlimit(
                resource.RLIMIT_AS,
                (self.memory_limit * (1000 ** 3), self.memory_limit * (1000 ** 3))
            )
        while True:
            inputs = self.task_queue.get()
            if inputs is None: # Terminate when receiving None
                break
            for _, request_id, task in inputs:
                if isinstance(task, str):
                    task = dict(code=task)
                if 'timeout' not in task:
                    task['timeout'] = self.timeout
                task = {**self.extra_args.get('repl_args', {}), **task}
                result = verify_lean4_file(**task)
                if len(result['system_messages']) > 0:
                    retry_start_time = time.time()
                    while ('lean::exception: failed to create thread' in result['system_messages'] or
                           'std::bad_alloc: std::bad_alloc' in result['system_messages'] or
                           'Cannot allocate memory' in result['system_messages']) \
                          and time.time() - retry_start_time < self.timeout:
                        time.sleep(0.1)
                        result = verify_lean4_file(**task)
                with self.lock:
                    self.request_statuses[request_id] = result
                    self.last_output_time.value = time.time()
                    self.complete_count.value += 1


class Lean4ServerScheduler(ProcessScheduler):
    def __init__(self, max_concurrent_requests=64, timeout=300, memory_limit=-1, name='verifier', repl_args=None):
        if repl_args is None:
            check_lean_setup()
        super().__init__(batch_size=1, name=name)

        self.processes = [
            Lean4ServerProcess(
                idx=idx,
                task_queue=self.task_queue,
                request_statuses=self.request_statuses,
                lock=self.lock,
                extra_args=AttrDict(
                    timeout=timeout,
                    memory_limit=memory_limit,
                    repl_args=repl_args or {},
                )
            )
            for idx in range(max_concurrent_requests)
        ]
        for p in self.processes:
            p.start()
        print(f'Complete launching {len(self.processes)} LeanServerProcesses')

    def __getstate__(self):
        return {k: v for k, v in super().__getstate__().items() if k != 'processes'}

    def close(self):
        super().close()
        for p in self.processes:
            p.join()
        print(f'All {len(self.processes)} LeanServerProcesses stopped')

