"""Check a real Lean install with the prover's own verifier, and time it. Run from backend/."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

from prover.lean.proof import ProofSummarizer  # noqa: E402
from prover.lean.strict import build_strict_code, judge  # noqa: E402
from prover.lean.verifier import check_lean_setup, verify_lean4_file  # noqa: E402
from prover.utils import LEAN4_DEFAULT_HEADER  # noqa: E402

TRUE = dict(name='check_true', formal_statement='theorem check_true (x y : ℝ) : (x + y) ^ 2 = x ^ 2 + 2 * x * y + y ^ 2 := by\n')
FALSE = dict(name='check_false', formal_statement='theorem check_false : 2 + 2 = 5 := by\n')
CASES = [  # theorem, proof, should it count as proved?
    ('true theorem, right proof', TRUE, '  ring', True),
    ('true theorem, wrong proof', TRUE, '  rfl', False),
    ('false theorem', FALSE, '  norm_num', False),
    ('false theorem with sorry', FALSE, '  sorry', False),
    ('native_decide', dict(name='n', formal_statement='theorem check_native : 2 + 2 = 4 := by\n'), '  native_decide', False),
]


def main():
    check_lean_setup()
    failures = 0

    result = verify_lean4_file(LEAN4_DEFAULT_HEADER)
    print('import Mathlib only: {:.1f}s {}'.format(result['verify_time'], result['system_errors'] or ''))

    for label, data, proof, expected in CASES:
        result = verify_lean4_file(build_strict_code(data, proof))
        proved, reason = judge(data, proof, result)
        failures += proved != expected
        print('{} {}: proved={} ({}) {:.1f}s'.format(
            'ok  ' if proved == expected else 'FAIL', label, proved, reason, result['verify_time']))
        if proved != expected:
            print(result)

    # the search also needs goals after each tactic, which only the REPL fork reports
    proof = ProofSummarizer(TRUE).analyze('  have h : x = x := rfl\n  ring', require_verification=False)
    result = verify_lean4_file(proof.full_code, ast=True, tactics=True)
    segments = proof.segmentation(result)
    ok = len(segments) == 2 and segments[-1].goal == 'no goals'
    failures += not ok
    print('ok  ' if ok else 'FAIL', 'tactic goals:', [s.goal for s in segments] if ok else result)
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
