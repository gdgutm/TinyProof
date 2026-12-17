import argparse
import multiprocessing as mp
import os
import sys
import time

from prover import algorithms
from prover.lean.verifier import Lean4ServerScheduler
from prover.utils import get_datetime, load_config
from prover.workers import DataLoader, GeneratorProcess, ProcessScheduler, Scheduler, SearchProcess


def run(cfg, log_dir, node_rank=0, world_size=1):
    """Search for proofs of every problem in cfg.data_path. Returns True if all workers finished cleanly."""
    os.makedirs(log_dir, exist_ok=True)
    data_loader = DataLoader(
        data_path=cfg.data_path,
        data_split=cfg.get('data_split', None),
        data_repeat=cfg.get('data_repeat', 1),
        node_rank=node_rank,
        world_size=world_size,
        log_dir=log_dir,
    )

    # build Lean verifier
    verifier_scheduler = Lean4ServerScheduler(
        max_concurrent_requests=cfg.lean_max_concurrent_requests,
        memory_limit=cfg.lean_memory_limit,
        timeout=cfg.lean_timeout,
        name='verifier',
        repl_args=cfg.get('lean_repl_args', None),
    )

    # one generator per GPU; scripted generators (tests) need no model
    scripted = cfg.model_args.get('scripted_outputs') is not None
    num_generators = 1
    if not scripted:
        import torch
        num_generators = max(1, torch.cuda.device_count())
    generator_scheduler = ProcessScheduler(batch_size=cfg.batch_size, name='generator')
    llm_processes = [
        GeneratorProcess(
            local_rank=local_rank,
            node_rank=node_rank,
            model_path=cfg.model_path,
            task_queue=generator_scheduler.task_queue,
            request_statuses=generator_scheduler.request_statuses,
            lock=generator_scheduler.lock,
            args=cfg.model_args,
        )
        for local_rank in range(num_generators)
    ]

    # create a unified scheduler interface
    scheduler = Scheduler(dict(verifier=verifier_scheduler, generator=generator_scheduler))

    search_processes = [
        SearchProcess(
            idx=i + node_rank * cfg.n_search_procs,
            log_dir=log_dir,
            tokenizer_path=None if scripted else cfg.model_path,
            scheduler=scheduler,
            data_loader=data_loader,
            cfg=cfg,
        )
        for i in range(min(cfg.n_search_procs, data_loader.size()))
    ]
    for p in search_processes + llm_processes:
        p.start()
    print(f'Complete launching {len(search_processes)} SearchProcesses and {len(llm_processes)} LLMProcesses')

    # searches wait forever for a dead worker, so stop them if one crashes
    crashed = False
    while any(p.is_alive() for p in search_processes) and not crashed:
        time.sleep(0.2)
        crashed = any(p.exitcode is not None for p in llm_processes + verifier_scheduler.processes)
    if crashed:
        print('A generator or Lean worker crashed; stopping the search.', file=sys.stderr)
        for p in search_processes:
            p.terminate()
    for p in search_processes:
        p.join()

    scheduler.close()
    for p in llm_processes:
        p.join()
    return not crashed and all(p.exitcode == 0 for p in search_processes)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=str, required=True)
    parser.add_argument("--log_dir", type=str, default=f'logs/{get_datetime()}')
    parser.add_argument("--node_rank", type=int, default=0)
    parser.add_argument("--world_size", type=int, default=1)
    # overrides, so one config can run the baseline comparisons
    parser.add_argument("--model", type=str, help="model name or path")
    parser.add_argument("--algorithm", choices=['RMaxTS', 'Sampling'])
    parser.add_argument("--samples", type=int, help="generated proofs per problem")
    parser.add_argument("--data", type=str, help="jsonl problem file; uses every problem in it")
    args = parser.parse_args()

    cfg = load_config(args.config)
    if args.model:
        cfg.model_path = args.model
    if args.algorithm:
        cfg.sampler['algorithm'] = getattr(algorithms, args.algorithm)
    if args.samples:
        cfg.sampler['sample_num'] = args.samples
    if args.data:
        cfg.data_path, cfg.data_split = args.data, None

    # same behaviour on macOS and Linux, and safe with CUDA
    mp.set_start_method('spawn')
    sys.exit(0 if run(cfg, args.log_dir, args.node_rank, args.world_size) else 1)


if __name__ == "__main__":
    main()
