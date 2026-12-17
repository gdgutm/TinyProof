from prover.utils import AttrDict
from prover.algorithms import RMaxTS

# Free Colab: one 16 GB T4, 2 CPU cores, about 12 GB of RAM.
# dataset
data_path = 'datasets/minif2f.jsonl'
data_split = 'valid'  # keep 'test' for one final evaluation
data_repeat = 1

# verifier (each process loads all of Mathlib, so RAM is the limit)
lean_max_concurrent_requests = 2
lean_memory_limit = 10
lean_timeout = 300

# model
batch_size = 8
model_path = 'deepseek-ai/DeepSeek-Prover-V1.5-RL'
model_args = AttrDict(
    mode='cot', # `cot` or `non_cot`
    temperature=1,
    max_tokens=2048,
    top_p=0.95,
    quantization='4bit',
)

# algorithm
n_search_procs = 1
sampler = dict(
    algorithm=RMaxTS,
    gamma=0.99,
    sample_num=32,
    concurrent_num=8,
    tactic_state_comment=True,
    ckpt_interval=16,
    log_interval=8,
)
