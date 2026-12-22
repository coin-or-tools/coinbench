"""Summaries and comparisons of runs.

  tables()   per-instance tables (instance x label) of each measure
  compare()  head-to-head report of one run against others (the SYMPHONY and Cbc harnesses'
             compare.py / headtohead.py): outcome counts, solved counts, shifted geometric means
  diff()     run-by-run regression check of a new build against a base: which runs give the
             same answer with the same number of nodes, which differ, which got slower or failed

Solved means OPT/INF/UNBD (and, after reference checks, not WRONG); unsolved runs count as the
time limit; shifted geometric means use a shift of 10 s for times and 1 for nodes.
"""

import io
import math

import numpy as np
import pandas as pd

from .solvers.base import LIMITS, SOLVED

CLEAN = set(SOLVED) | set(LIMITS)


def sgm(x, shift=10.0):
    """Shifted geometric mean."""
    x = np.asarray(x, dtype=float)
    if len(x) == 0:
        return float('nan')
    return float(np.exp(np.mean(np.log(x + shift))) - shift)


def timeLimit(df):
    """The time limit of the runs in df (the largest stated one, else the largest wall time of
    a solved or stopped run)."""
    t = pd.to_numeric(df['timelimit'], errors='coerce').dropna()
    if len(t):
        return float(t.max())
    w = df.loc[df.status.isin(CLEAN), 'wall']
    return float(w.max()) if len(w) else 1.0


def failed(status, exitcode):
    """A run that ended in a way that points to a bug or a resource problem."""
    return status not in CLEAN or (exitcode is not None and not pd.isna(exitcode)
                                   and exitcode != 0)


def tables(df, names=None, quiet=False):
    """Per-instance tables (index (testset, instance), one column per label) over the instances
    every label ran. Adds 'solved', 't' (wall time with unsolved runs at the time limit) and
    'hasSol'."""
    names = names or list(dict.fromkeys(df.label))
    cols = ('status', 'wall', 'nodes', 'obj', 'bound', 'rootbound', 'pdgap', 'exit', 'note',
            'elapsed')
    dup = df.duplicated(['label', 'testset', 'instance'])
    if dup.any():
        r = df[dup].iloc[0]
        raise SystemExit('%s has more than one run of %s/%s' % (r.label, r.testset, r.instance))
    T = {c: df.pivot(index=['testset', 'instance'], columns='label', values=c)[names]
         for c in cols if c in df}
    common = T['status'].dropna().index
    for n in names:
        missing = sorted(set(T['status'].index) - set(T['status'][n].dropna().index))
        if missing and not quiet:
            print('note: %s has no result for %d instances (%s%s); they are left out'
                  % (n, len(missing), ', '.join('/'.join(m) for m in missing[:5]),
                     ', ...' if len(missing) > 5 else ''))
    T = {c: t.loc[common] for c, t in T.items()}
    tlim = timeLimit(df)
    T['solved'] = T['status'].isin(SOLVED)
    T['t'] = T['wall'].astype(float).where(T['solved'], tlim).clip(upper=tlim)
    T['hasSol'] = T['obj'].notna() & (T['status'] != 'WRONG')
    T['tlim'] = tlim
    return names, T


def compare(df, names=None):
    """Head-to-head report (a string): outcomes of every label, then the first label against
    each of the others."""
    names, T = tables(df, names)
    out = io.StringIO()
    p = lambda *a: print(*a, file=out)  # noqa: E731
    s = T['status']
    p('Outcomes (%d instances; solved = %s)' % (len(s), '/'.join(SOLVED)))
    p(s.apply(lambda c: c.value_counts()).fillna(0).astype(int).to_string())
    p()
    for n in names:
        p('  %-20s solved %4d, has a solution %4d, sgm wall %8.1f s'
          % (n, T['solved'][n].sum(), T['hasSol'][n].sum(), sgm(T['t'][n])))
    p()
    for b in names[1:]:
        pair(names[0], b, T, p)
    return out.getvalue()


def pair(a, b, T, p):
    s, t, w, nd, g, hs = T['status'], T['t'], T['wall'], T['nodes'], T['pdgap'], T['hasSol']
    sa, sb = T['solved'][a], T['solved'][b]
    p('=' * 100)
    p('%s vs %s' % (a, b))
    p('=' * 100)
    p(pd.crosstab(s[a], s[b], margins=True).to_string())
    p()
    both = sa & sb
    p('solved: %s %d, %s %d; both %d, %s only %d, %s only %d, neither %d' % (
        a, sa.sum(), b, sb.sum(), both.sum(), a, (sa & ~sb).sum(), b, (~sa & sb).sum(),
        (~sa & ~sb).sum()))
    p('sgm wall, all %d (unsolved = %g s): %s %.1f, %s %.1f' % (
        len(t), T['tlim'], a, sgm(t[a]), b, sgm(t[b])))
    if both.any():
        wa, wb = w.loc[both, a].astype(float), w.loc[both, b].astype(float)
        na, nb = nd.loc[both, a].astype(float), nd.loc[both, b].astype(float)
        r = wa.clip(lower=1) / wb.clip(lower=1)
        p('solved by both (%d): sgm wall %s %.1f, %s %.1f; sgm nodes (shift 1) %s %.0f, %s %.0f'
          % (both.sum(), a, sgm(wa), b, sgm(wb), a, sgm(na, 1), b, sgm(nb, 1)))
        p('  time ratio %s/%s: median %.2f; %s faster by >10%%: %d, slower by >10%%: %d, '
          'slower by >10x: %d' % (a, b, r.median(), a, (r < 1 / 1.1).sum(), (r > 1.1).sum(),
                                  (r > 10).sum()))
    neither = ~sa & ~sb
    if neither.any():
        ha, hb = hs.loc[neither, a], hs.loc[neither, b]
        ga, gb = g.loc[neither, a].astype(float), g.loc[neither, b].astype(float)
        p('neither solves (%d): solution found by %s %d, %s %d (only %s %d, only %s %d); '
          'final gap smaller for %s %d, %s %d; median gap %s %.3f, %s %.3f'
          % (neither.sum(), a, ha.sum(), b, hb.sum(), a, (ha & ~hb).sum(), b, (~ha & hb).sum(),
             a, (ga < gb - 1e-6).sum(), b, (gb < ga - 1e-6).sum(), a, ga.median(), b,
             gb.median()))
    cols = {'status': s, 'wall': w.astype(float).round(1)}
    for who, mask in ((a + ' only', sa & ~sb), (b + ' only', ~sa & sb)):
        if mask.any():
            p()
            p('solved by %s:' % who)
            p(pd.concat({k: v.loc[mask, [a, b]] for k, v in cols.items()}, axis=1).to_string())
    p()


def close(x, y, tol):
    if x is None or y is None or x != x or y != y:
        return x is None and y is None
    return abs(x - y) <= tol * max(1.0, abs(x), abs(y))


def diffCategory(b, n, tol=1e-6):
    """The category of a pair of runs of one instance (base b, new n: rows as dicts)."""
    if b is None or n is None:
        return 'incomplete', ''
    bs, ns = b['status'], n['status']
    bf, nf = failed(bs, b.get('exit')), failed(ns, n.get('exit'))
    if nf and not bf:
        return 'NEW-FAILURE', 'base %s, new %s %s' % (bs, ns, n.get('note') or '')
    if bf and not nf:
        return 'base-failure', 'base %s %s, new %s' % (bs, b.get('note') or '', ns)
    if bf and nf:
        return 'both-fail', 'base %s, new %s' % (bs, ns)
    bsolved, nsolved = bs in SOLVED, ns in SOLVED
    if bsolved and nsolved:
        if bs != ns or not close(b['obj'], n['obj'], tol):
            return 'DISAGREE', 'base %s %s, new %s %s' % (bs, b['obj'], ns, n['obj'])
        if b['nodes'] != n['nodes']:
            return 'match-diff-nodes', 'nodes %s -> %s' % (b['nodes'], n['nodes'])
        return 'match', ''
    if bsolved:
        return 'new-slower', 'new %s, best %s (base %s %s in %.1f s)' % (
            ns, n['obj'], bs, b['obj'], b['wall'])
    if nsolved:
        return 'new-faster', 'base %s, best %s (new %s %s in %.1f s)' % (
            bs, b['obj'], ns, n['obj'], n['wall'])
    return 'both-limit', 'best: base %s, new %s' % (b['obj'], n['obj'])


DIFF_ORDER = ['DISAGREE', 'NEW-FAILURE', 'new-slower', 'new-faster', 'match-diff-nodes',
              'base-failure', 'both-fail', 'both-limit', 'incomplete', 'match']
DIFF_LIST = {'DISAGREE', 'NEW-FAILURE', 'new-slower', 'new-faster', 'match-diff-nodes',
             'base-failure', 'both-fail', 'incomplete'}


def diff(df, base, new, tol=1e-6, listAll=False):
    """Run-by-run comparison of label new against label base (a string report and the
    per-instance categories as a DataFrame)."""
    rows = {}
    for (lab, t, i), r in df.set_index(['label', 'testset', 'instance']).iterrows():
        if lab in (base, new):
            rows.setdefault((t, i), {})[lab] = r.to_dict()
    cats = []
    for (t, i), d in sorted(rows.items()):
        c, why = diffCategory(d.get(base), d.get(new), tol)
        cats.append(dict(testset=t, instance=i, category=c, detail=why))
    C = pd.DataFrame(cats, columns=['testset', 'instance', 'category', 'detail'])
    out = io.StringIO()
    p = lambda *a: print(*a, file=out)  # noqa: E731
    p('%s (new) against %s (base): %d instances' % (new, base, len(C)))
    for c in DIFF_ORDER:
        g = C[C.category == c]
        if not len(g):
            continue
        p('== %s: %d' % (c, len(g)))
        if c in DIFF_LIST or listAll:
            for _, r in g.iterrows():
                p('   %s/%s %s' % (r['testset'], r['instance'], r['detail']))
    m = C[C.category == 'match']
    if len(m):
        rn, rw = [], []
        for _, r in m.iterrows():
            b, n = rows[(r['testset'], r['instance'])][base], rows[(r['testset'], r['instance'])][new]
            rn.append(math.log((max(n['nodes'], 0) + 1) / (max(b['nodes'], 0) + 1)))
            rw.append(math.log((n['wall'] + 0.1) / (b['wall'] + 0.1)))
        p('geometric mean ratio new/base on the %d matches: nodes %.3f, wall %.3f'
          % (len(m), math.exp(np.mean(rn)), math.exp(np.mean(rw))))
    return out.getvalue(), C
