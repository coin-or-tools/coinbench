"""Answer checks and comparisons, on small hand-made tables."""

import pandas as pd

from coinbench import analysis, reference


def row(label, instance, status, obj, bound, nodes=10, wall=1.0, testset='S', exit=0):
    return dict(label=label, testset=testset, instance=instance, status=status, obj=obj,
                bound=bound, nodes=nodes, wall=wall, cpu=wall, exit=exit, note='', wrong=None,
                pdgap=0.0 if status == 'OPT' else 1.0, rootbound=None, elapsed=wall,
                timelimit=60.0)


def test_check_answer():
    assert reference.checkAnswer('OPT', 10, 10, ('=opt=', 10)) is None
    assert 'better than the optimum' in reference.checkAnswer('TIME', 9, 5, ('=opt=', 10))
    assert 'cuts off' in reference.checkAnswer('TIME', 12, 11, ('=best=', 10))
    assert 'infeasible' in reference.checkAnswer('OPT', 3, 3, ('=inf=', None))
    assert 'is known' in reference.checkAnswer('INF', None, None, ('=opt=', 10))


def test_apply_solu(tmp_path):
    solu = tmp_path / 'ref.solu'
    solu.write_text('=opt= a 10\n=inf= b\n')
    df = pd.DataFrame([row('x', 'a', 'OPT', 11, 11), row('x', 'b', 'INF', None, None)])
    assert reference.applySolu(df, reference.readSolu(str(solu))) == 1
    assert list(df.status) == ['WRONG', 'INF']


def test_consistency():
    df = pd.DataFrame([
        row('base', 'a', 'OPT', -145, -145), row('new', 'a', 'OPT', -206, -206),   # disagree
        row('base', 'b', 'OPT', 5, 5), row('new', 'b', 'TIME', 6, 4.5),             # fine
        row('base', 'e', 'OPT', 5, 5), row('new', 'e', 'TIME', 4, 3),               # better
        row('base', 'f', 'OPT', 5, 5), row('new', 'f', 'TIME', 6, 5.5),             # cuts off
        row('base', 'c', 'INF', None, None), row('new', 'c', 'TIME', 0, -1),        # inf vs sol
        row('base', 'd', 'OPT', 5, 5), row('new', 'd', 'OPT', 5, 5, testset='T'),   # different sets
    ])
    problems = reference.consistency(df)
    kinds = sorted((name, msg.split(':')[0]) for name, msg in problems)
    assert ('S/a', 'optima disagree') in kinds
    assert ('S/a', 'bound cuts off') in kinds
    assert ('S/e', 'better than optimal') in kinds
    assert ('S/f', 'bound cuts off') in kinds
    assert ('S/c', 'infeasible vs solution') in kinds
    assert not [k for k in kinds if k[0] in ('S/b', 'S/d', 'T/d')]


def test_diff_categories():
    df = pd.DataFrame([
        row('b', 'same', 'OPT', 1, 1), row('n', 'same', 'OPT', 1, 1),
        row('b', 'nodes', 'OPT', 1, 1, nodes=5), row('n', 'nodes', 'OPT', 1, 1, nodes=7),
        row('b', 'wrong', 'OPT', 1, 1), row('n', 'wrong', 'OPT', 2, 2),
        row('b', 'slow', 'OPT', 1, 1), row('n', 'slow', 'TIME', 3, 0),
        row('b', 'crash', 'OPT', 1, 1), row('n', 'crash', 'ABORT', None, None, exit=139),
        row('b', 'lim', 'TIME', 1, 0), row('n', 'lim', 'TIME', 1, 0),
        row('b', 'gone', 'OPT', 1, 1),
    ])
    text, C = analysis.diff(df, 'b', 'n')
    cat = dict(zip(C.instance, C.category))
    assert cat == {'same': 'match', 'nodes': 'match-diff-nodes', 'wrong': 'DISAGREE',
                   'slow': 'new-slower', 'crash': 'NEW-FAILURE', 'lim': 'both-limit',
                   'gone': 'incomplete'}
    assert '== DISAGREE: 1' in text


def test_compare_and_sgm():
    assert abs(analysis.sgm([1, 1, 1], shift=10) - 1) < 1e-12
    df = pd.DataFrame([row('a', 'x', 'OPT', 1, 1, wall=2), row('b', 'x', 'TIME', 2, 0, wall=60),
                       row('a', 'y', 'OPT', 1, 1, wall=4), row('b', 'y', 'OPT', 1, 1, wall=8)])
    text = analysis.compare(df)
    assert 'a vs b' in text and 'solved: a 2, b 1' in text
