# Getting Started

Install the dependencies in `requirements.txt` using the following command:

```bash
pip install -r requirements.txt
```

To run the server, use the following command:

```bash
python start.py --port 5050
```


## Prover

`prover/` searches for Lean 4 proofs with RMaxTS: a language model writes proof attempts, Lean checks them, and the search favours steps that reach goal states it has not seen before. It is based on [DeepSeek-Prover-V1.5](https://github.com/deepseek-ai/DeepSeek-Prover-V1.5) (MIT, see `prover/LICENSE-CODE`), and uses their released weights, which have their own licence.

The web server does not use it yet.

```bash
pip install -r requirements-prover.txt
python -m pytest tests                  # no GPU or Lean needed

# Linux with a GPU
scripts/setup_lean.sh                   # pinned Lean, Mathlib and REPL; several GB
python scripts/check_lean.py            # every line should start with "ok"
python scripts/fetch_minif2f.py --subset 20
python -m prover.launch --config configs/rtx.py --data datasets/minif2f_valid_20.jsonl --log_dir logs/test
python -m prover.summarize --config configs/rtx.py --data datasets/minif2f_valid_20.jsonl --log_dir logs/test
```

`notebooks/prover_colab.ipynb` runs the same steps on Colab.

Lean is pinned to 4.9.0-rc1, because the parser needs output that only DeepSeek's REPL fork produces. A proof counts only if it passes `prover/lean/strict.py`: no `sorry`, no extra axioms, and no code that could fool the checker.
