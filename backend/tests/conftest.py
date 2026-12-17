import json
import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).parents[1]
FIXTURES = Path(__file__).parent / 'fixtures'
sys.path.insert(0, str(BACKEND))


@pytest.fixture
def recorded():
    """A real proof and the REPL fork's recorded output for it (test/aime_1983_p9 in xinhjBrant/repl)."""
    code = json.loads((FIXTURES / 'aime_1983_p9.in.json').read_text())['cmd']
    output = json.loads((FIXTURES / 'aime_1983_p9.out.json').read_text())
    header_end = code.index('/--')
    proof_start = code.index(':= by\n') + len(':= by\n')
    return dict(
        code=code,
        output=output,
        data=dict(name='aime_1983_p9', split='valid', header=code[:header_end],
                  formal_statement=code[header_end:proof_start]),
        proof=code[proof_start:].rstrip(),
    )


@pytest.fixture
def repl_args(recorded, tmp_path):
    """Verifier arguments that replace Lean with fake_repl.py, answering from a table of known inputs."""
    from prover.lean.strict import build_strict_code

    data, statement = recorded['data'], recorded['data']['header'] + recorded['data']['formal_statement']
    strict = build_strict_code(data, recorded['proof'])
    pos = dict(line=1, column=0)
    answers = {
        recorded['code'].rstrip(): recorded['output'],
        # written by hand in the REPL's documented format, not recorded from Lean
        (statement + '  sorry').rstrip(): dict(
            env=0, sorries=[dict(pos=pos, endPos=pos, goal='⊢ root', proofState=0)],
            messages=[dict(severity='warning', pos=pos, endPos=pos, data="declaration uses 'sorry'")]),
        strict.rstrip(): dict(env=0, messages=[dict(
            severity='info', pos=dict(line=strict.count('\n'), column=0), endPos=None,
            data="'aime_1983_p9' depends on axioms: [propext, Classical.choice, Quot.sound]")]),
    }
    table = tmp_path / 'answers.json'
    table.write_text(json.dumps(answers))
    return dict(repl_command=[sys.executable, '-I', str(FIXTURES.parent / 'fake_repl.py'), str(table)],
                lean_workspace=str(tmp_path))
