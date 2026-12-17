"""Runs the real launcher, schedulers and processes, with a scripted model and a fake Lean."""
import json
import pickle
import subprocess
import sys

import pytest

from conftest import BACKEND

CONFIG = '''
from prover.utils import AttrDict
from prover.algorithms import {algorithm}
data_path = {data_path!r}
data_split = 'valid'
lean_max_concurrent_requests = 1
lean_memory_limit = -1
lean_timeout = 30
lean_repl_args = {repl_args!r}
batch_size = 4
model_path = {model_path!r}
model_args = AttrDict({model_args})
n_search_procs = 1
sampler = dict(algorithm={algorithm}, sample_num=3, concurrent_num=1, ckpt_interval=2, log_interval=1)
'''


def launch(tmp_path, recorded, repl_args, algorithm, model_args, model_path=None):
    (tmp_path / 'data.jsonl').write_text(json.dumps(recorded['data']) + '\n')
    (tmp_path / 'cfg.py').write_text(CONFIG.format(
        algorithm=algorithm, data_path=str(tmp_path / 'data.jsonl'), repl_args=repl_args,
        model_args=model_args, model_path=model_path))
    process = subprocess.run(
        [sys.executable, '-m', 'prover.launch', '--config', str(tmp_path / 'cfg.py'), '--log_dir', str(tmp_path / 'logs')],
        cwd=BACKEND, capture_output=True, text=True, timeout=120)
    results = {'success': [], 'failure': []}
    for path in (tmp_path / 'logs').glob('0_*/*.pkl'):
        results[path.name.split('-')[0]] += pickle.loads(path.read_bytes())
    return process, results


@pytest.mark.parametrize('algorithm', ['RMaxTS', 'Sampling'])
def test_search_finds_the_recorded_proof(tmp_path, recorded, repl_args, algorithm):
    outputs = ['  wrong_tactic\n```', recorded['proof'] + '\n```\nignored text']
    process, results = launch(tmp_path, recorded, repl_args, algorithm,
                              f'mode="cot", max_tokens=2048, scripted_outputs={outputs!r}')
    assert process.returncode == 0, process.stderr
    assert results['success'], process.stdout
    assert results['success'][0]['proof_code'].rstrip() == recorded['proof']
    assert results['success'][0]['sample_info']['cost'] == 2
    assert results['success'][0]['result']['strict_reason'] == 'proved'


def test_wrong_proofs_are_not_successes(tmp_path, recorded, repl_args):
    process, results = launch(tmp_path, recorded, repl_args, 'Sampling',
                              'mode="cot", max_tokens=2048, scripted_outputs=["  wrong_tactic"]')
    assert process.returncode == 0, process.stderr
    assert not results['success'] and len(results['failure']) == 3


def test_crashed_generator_stops_the_run(tmp_path, recorded, repl_args):
    process, results = launch(tmp_path, recorded, repl_args, 'RMaxTS',
                              'mode="cot", max_tokens=2048, scripted_outputs=[]')
    assert process.returncode == 1 and 'worker crashed' in process.stderr
    assert not results['success']
