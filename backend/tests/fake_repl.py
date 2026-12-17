"""Stands in for the Lean REPL: answers known inputs from a table and rejects everything else."""
import json
import sys
import time

code = json.loads(sys.stdin.buffer.read())['cmd'].rstrip()
with open(sys.argv[1], encoding='utf-8') as f:
    answers = json.load(f)
if 'HANG' in code:
    time.sleep(60)
if 'PROTOCOL_ERROR' in code:
    print(json.dumps(dict(message='Unknown environment.')))
else:
    print(json.dumps(answers.get(code) or dict(env=0, messages=[
        dict(severity='error', pos=dict(line=1, column=0), endPos=None, data='unknown code')])))
