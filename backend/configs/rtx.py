from prover.utils import AttrDict
from prover.algorithms import RMaxTS

# Starting point for one 24 GB GPU. Adjust once the university machine is known.
# dataset
data_path = 'datasets/minif2f.jsonl'
data_split = 'valid'  # keep 'test' for one final evaluation
data_repeat = 1

# verifier (raise to match CPU cores and RAM)
lean_max_concurrent_requests = 8
lean_memory_limit = 10
lean_timeout = 300

# model
batch_size = 16
model_path = 'deepseek-ai/DeepSeek-Prover-V1.5-RL'
model_args = AttrDict(
    mode='cot', # `cot` or `non_cot`
    temperature=1,
    max_tokens=2048,
    top_p=0.95,
    dtype='bfloat16',
)

# algorithm
n_search_procs = 2
sampler = dict(
    algorithm=RMaxTS,
    gamma=0.99,
    sample_num=128,
    concurrent_num=16,
    tactic_state_comment=True,
    ckpt_interval=32,
    log_interval=8,
)
