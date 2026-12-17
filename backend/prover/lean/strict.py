"""Final check that a proof is real, not merely accepted.

Lean can report no errors for "proofs" that lean on extra axioms or metaprogramming. A search or an
RL reward will find such loopholes, so every counted proof must pass `judge`. The check is
deliberately conservative: it may reject an unusual but honest proof.
"""
import re

from prover.utils import LEAN4_DEFAULT_HEADER

ALLOWED_AXIOMS = {'propext', 'Classical.choice', 'Quot.sound'}

_THEOREM_NAME = re.compile(r'(?:^|\s)(?:theorem|lemma)\s+([^\s:({\[]+)')
_AXIOM_REPORT = re.compile(
    r"^'(?P<name>.+)' (?:does not depend on any axioms|depends on axioms: \[(?P<axioms>.*)\])$", re.DOTALL)

# Not needed inside a tactic proof, and able to add declarations, run code or fake Lean's output.
_FORBIDDEN = re.compile(
    r'(?<![\w.])(?:sorry|admit|axiom|native_decide|unsafe|opaque|theorem|lemma|def|abbrev|example|instance|'
    r'structure|inductive|class|macro|macro_rules|syntax|elab|elab_rules|notation|infix[lr]?|prefix|postfix|'
    r'namespace|section|end|attribute|initialize|simproc|run_tac|run_cmd|run_meta|by_elab|implemented_by|extern)(?![\w\'])'
    r'|#|«|!"|(?<!\w)r"|\bLean\.|\bElab\b|\bIO\.'
)
_SET_OPTION = re.compile(r'\bset_option\s+(\S+)')
_ALLOWED_OPTIONS = {'maxRecDepth', 'maxHeartbeats'}


def theorem_name(data):
    match = _THEOREM_NAME.search(strip_comments(data['formal_statement']))
    if match is None:
        raise ValueError('formal_statement must contain a named theorem or lemma')
    return match.group(1)


def strip_comments(code):
    """Blank out comments (block comments nest) and string contents."""
    out, i = [], 0
    while i < len(code):
        if code.startswith('--', i):
            end = code.find('\n', i)
            i = len(code) if end < 0 else end
        elif code.startswith('/-', i):
            depth, i = 1, i + 2
            while i < len(code) and depth:
                if code.startswith('/-', i):
                    depth, i = depth + 1, i + 2
                elif code.startswith('-/', i):
                    depth, i = depth - 1, i + 2
                else:
                    i += 1
            out.append(' ')
        elif code.startswith(("'\"'", "'\\\"'"), i):  # character literal, not a string start
            i += 3 if code[i + 1] == '"' else 4
        elif code[i] == '"':
            i += 1
            while i < len(code) and code[i] != '"':
                i += 2 if code[i] == '\\' else 1
            i += 1
            out.append('""')
        else:
            out.append(code[i])
            i += 1
    return ''.join(out)


def build_strict_code(data, proof_code):
    return '{}{}{}{}\n\n#print axioms {}\n'.format(
        data.get('header', LEAN4_DEFAULT_HEADER), data['formal_statement'], proof_code.rstrip(), data.get('tailer', ''),
        theorem_name(data))


def judge(data, proof_code, result):
    """Return (is_proved, reason), given the verifier's result for `build_strict_code`."""
    if result.get('system_errors'):
        return False, 'Lean did not finish: ' + result['system_errors'].strip().splitlines()[-1]
    if not result.get('complete'):
        return False, 'Lean rejected the proof'

    code = strip_comments(proof_code)
    forbidden = _FORBIDDEN.search(code)
    if forbidden:
        return False, f'forbidden in a proof: {forbidden.group(0)}'
    for option in _SET_OPTION.findall(code):
        if option not in _ALLOWED_OPTIONS:
            return False, f'forbidden option: {option}'

    name = theorem_name(data)
    last_line = build_strict_code(data, proof_code).count('\n')
    reports = [m for m in result.get('infos', []) if m['pos']['line'] == last_line]
    match = _AXIOM_REPORT.match(reports[0]['data'].strip()) if len(reports) == 1 else None
    if match is None or not (match['name'] == name or match['name'].endswith('.' + name)):
        return False, 'no axiom report for the theorem'
    extra = {a.strip() for a in (match['axioms'] or '').split(',') if a.strip()} - ALLOWED_AXIOMS
    if extra:
        return False, 'uses extra axioms: ' + ', '.join(sorted(extra))
    return True, 'proved'
