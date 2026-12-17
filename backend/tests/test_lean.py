import time

import pytest

from prover.lean.proof import ProofSummarizer
from prover.lean.strict import build_strict_code, judge, strip_comments, theorem_name
from prover.lean.verifier import verify_lean4_file
from prover.utils import AttrDict


def test_parser_converts_byte_offsets_to_characters(recorded, repl_args):
    result = verify_lean4_file(recorded['code'], ast=True, tactics=True, **repl_args)
    assert result['system_errors'] is None and result['complete']
    code = recorded['code']
    tactics = [code[t['pos']:t['endPos']] for t in result['ast']['tactics']]
    assert 'apply mul_pos' in tactics
    assert 'rw [le_div_iff h₁]' in tactics
    assert tactics[-1].startswith('nlinarith [') and tactics[-1].endswith(']')


def test_segments_rebuild_the_proof_and_track_goals(recorded, repl_args):
    result = verify_lean4_file(recorded['code'], ast=True, tactics=True, **repl_args)
    proof = ProofSummarizer(recorded['data']).analyze(recorded['proof'], require_verification=False)
    segments = proof.segmentation(result)
    assert ''.join(s.tactic_code for s in segments).rstrip() == recorded['proof']
    assert segments[-1].goal == 'no goals'
    assert len({s.goal for s in segments}) > 1


def test_repl_failures_never_count_as_proofs(repl_args):
    protocol = verify_lean4_file('PROTOCOL_ERROR', **repl_args)
    assert not protocol['pass'] and 'Unknown environment' in protocol['system_errors']
    start = time.time()
    hung = verify_lean4_file('HANG', timeout=1, **repl_args)
    assert not hung['pass'] and 'TimeoutExpired' in hung['system_errors']
    assert time.time() - start < 10


DATA = dict(header='', formal_statement='theorem t (p : Prop) (h : p) : p := by\n')


def strict_result(proof, report, complete=True):
    line = build_strict_code(DATA, proof).count('\n')
    return dict(complete=complete, system_errors=None,
                infos=[dict(severity='info', pos=dict(line=line, column=0), data=report)])


@pytest.mark.parametrize('report', [
    "'t' does not depend on any axioms",
    "'t' depends on axioms: [propext,\n Classical.choice, Quot.sound]",
])
def test_judge_accepts_honest_proofs(report):
    proof = '  -- no axiom needed, sorry not used\n  set_option maxRecDepth 1000 in\n  exact h'
    assert judge(DATA, proof, strict_result(proof, report)) == (True, 'proved')


@pytest.mark.parametrize('proof, report', [
    ('  exact h', "'t' depends on axioms: [sorryAx]"),
    ('  native_decide', "'t' depends on axioms: [propext]"),
    ('  exact h\n\naxiom cheat : False', "'t' does not depend on any axioms"),
    ('  exact h\n#eval 1', "'t' does not depend on any axioms"),
    ('  set_option debug.skipKernelTC true in exact h', "'t' does not depend on any axioms"),
    ('  run_tac Lean.logInfo "x"', "'t' does not depend on any axioms"),
    ('  exact h', "'other' does not depend on any axioms"),
    ("  cases '\"'\n  sorry", "'t' does not depend on any axioms"),
])
def test_judge_rejects_cheats(proof, report):
    assert not judge(DATA, proof, strict_result(proof, report))[0]


def test_judge_needs_lean_to_accept():
    ok = "'t' does not depend on any axioms"
    assert not judge(DATA, '  exact h', strict_result('  exact h', ok, complete=False))[0]
    assert not judge(DATA, '  exact h', dict(complete=True, infos=[]))[0]


def test_comment_stripping_and_theorem_name():
    assert strip_comments('a /- x /- y -/ z -/ b -- c\nd').split() == ['a', 'b', 'd']
    assert theorem_name(dict(formal_statement="/-- theorem fake : -/\ntheorem real' (x : ℝ) : x = x := by")) == "real'"


def test_tree_rewards_only_new_goal_states(recorded, repl_args):
    """The RMax reward: 1 if a proof reaches a goal state not yet in the tree, else 0."""
    from prover.algorithms import RMaxTS

    result = verify_lean4_file(recorded['code'], ast=True, tactics=True, **repl_args)
    proof = ProofSummarizer(recorded['data']).analyze(recorded['proof'], require_verification=False)
    proof._result = result
    algo = RMaxTS(scheduler=None, tokenizer_path=None, process_print=print,
                  cfg=AttrDict(mode='cot', max_tokens=2048))
    algo.root = algo.node_cls(code=dict(tactic_code='', state_comment=''), depth=0)
    algo.node_list, algo.root_goal = [algo.root], '⊢ root'

    rewards = []
    for _ in range(2):
        node = algo._select_node() if not rewards else algo.root
        if rewards:
            node.start_new_job(gamma=algo.gamma)
        before = node['_discounted_rewards']
        algo._rmax_exploration_summarize_results(node, proof)
        rewards.append(node['_discounted_rewards'] - before * algo.gamma)
    assert rewards == [1, 0]
    assert len(algo.node_list) > 2
