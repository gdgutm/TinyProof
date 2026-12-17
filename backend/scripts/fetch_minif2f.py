"""Download DeepSeek's miniF2F file and write a fixed validation subset. Run from anywhere."""
import argparse
import json
import random
import ssl
import urllib.request
from pathlib import Path

import certifi

URL = ('https://raw.githubusercontent.com/deepseek-ai/DeepSeek-Prover-V1.5/'
       '2c4ba9119eef74d0d611f494261b2c5bae98c69a/datasets/minif2f.jsonl')
DATASETS = Path(__file__).parents[1] / 'datasets'


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--subset', type=int, default=20, help='number of validation problems')
    args = parser.parse_args()

    context = ssl.create_default_context(cafile=certifi.where())  # python.org builds on macOS ship no certificates
    text = urllib.request.urlopen(URL, timeout=60, context=context).read().decode('utf-8')
    (DATASETS / 'minif2f.jsonl').write_text(text, encoding='utf-8')
    valid = sorted((row for row in map(json.loads, text.splitlines()) if row['split'] == 'valid'), key=lambda r: r['name'])
    # same seed and order, so a smaller subset is contained in a larger one
    random.Random(0).shuffle(valid)
    path = DATASETS / f'minif2f_valid_{args.subset}.jsonl'
    path.write_text(''.join(json.dumps(row, ensure_ascii=False) + '\n' for row in valid[:args.subset]), encoding='utf-8')
    print(f'Wrote {path} ({min(args.subset, len(valid))} of {len(valid)} validation problems)')


if __name__ == '__main__':
    main()
