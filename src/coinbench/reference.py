"""Checking answers: against reference values in MIPLIB .solu format, and across runs.

All checks assume minimization (as in MIPLIB 2017, and as MibS reports). Objective values within
objTol * max(1, |value|) agree.
"""

import collections

from .results import PENALTY


def readSolu(path):
    """Reference results in MIPLIB .solu format ("=opt= name value", "=best= name value",
    "=inf= name", "=unkn= name"): name -> (tag, value or None)."""
    ref = {}
    with open(path) as f:
        for line in f:
            p = line.split()
            if len(p) >= 2 and p[0].startswith('='):
                ref[p[1]] = (p[0], float(p[2]) if len(p) > 2 else None)
    return ref


def checkAnswer(status, obj, bound, ref, objTol=1e-4):
    """How a result contradicts the reference (tag, value), or None."""
    tag, value = ref
    if tag == '=inf=':
        if status in ('OPT', 'UNBD'):
            return '%s on an infeasible instance' % status
        if obj is not None:
            return 'solution %.10g on an infeasible instance' % obj
        return None
    if status in ('INF', 'UNBD') and tag in ('=opt=', '=best='):
        return '%s, but a solution of %.10g is known' % (status, value)
    if value is None:
        return None
    tol = objTol * max(1.0, abs(value))
    if tag == '=opt=' and obj is not None and obj < value - tol:
        return 'solution %.10g is better than the optimum %.10g' % (obj, value)
    if status == 'OPT' and obj is not None and obj > value + tol:
        return 'optimal %.10g, but a solution of %.10g is known' % (obj, value)
    if bound is not None and bound > value + tol:
        return 'bound %.10g cuts off a solution of %.10g' % (bound, value)
    return None


def markWrong(df, i, why):
    df.at[i, 'wrong'] = why
    note = df.at[i, 'note']
    df.at[i, 'note'] = (note + '; ' if note else '') + why
    df.at[i, 'status'] = 'WRONG'
    df.at[i, 'cpu'] = df.at[i, 'wall'] = PENALTY
    df.at[i, 'pdgap'] = 1.0


def applySolu(df, solu, objTol=1e-4):
    """Mark the runs that contradict the reference as WRONG (in place); returns their count."""
    n = 0
    for i, r in df.iterrows():
        ref = solu.get(r['instance'])
        if ref is None:
            continue
        why = checkAnswer(r['status'], nan2none(r['obj']), nan2none(r['bound']), ref, objTol)
        if why:
            markWrong(df, i, why)
            n += 1
    return n


def nan2none(x):
    return None if x is None or x != x else float(x)


def consistency(df, objTol=1e-4):
    """Contradictions between runs of the same instance (same test set and name), e.g. two
    builds or settings that prove different optima. Returns (instance key, message) pairs:

      optima disagree           OPT runs with different objective values
      better than optimal       a solution better than an OPT run's optimum
      bound cuts off            a dual bound above another run's solution
      infeasible vs solution    an INF run, and a run with a solution
    """
    problems = []
    for key, g in df.groupby(['testset', 'instance']):
        runs = [(r['label'], r['status'], nan2none(r['obj']), nan2none(r['bound']))
                for _, r in g.iterrows()]
        opt = [(l, o) for l, s, o, b in runs if s == 'OPT' and o is not None]
        sols = [(l, o) for l, s, o, b in runs if o is not None]
        name = '%s/%s' % key
        if opt:
            vals = [o for _, o in opt]
            lo, hi = min(vals), max(vals)
            if hi - lo > objTol * max(1.0, abs(lo)):
                problems.append((name, 'optima disagree: ' + listing(opt)))
            for l, o in sols:
                if o < lo - objTol * max(1.0, abs(lo)):
                    problems.append((name, 'better than optimal: %s has %.10g, optimum %.10g (%s)'
                                     % (l, o, lo, listing(opt))))
        if sols:
            best = min(o for _, o in sols)
            for l, s, o, b in runs:
                if b is not None and b > best + objTol * max(1.0, abs(best)):
                    who = [x for x, v in sols if v == best][0]
                    problems.append((name, 'bound cuts off: %s has bound %.10g, %s has a '
                                     'solution %.10g' % (l, b, who, best)))
            infs = [l for l, s, o, b in runs if s == 'INF']
            if infs:
                problems.append((name, 'infeasible vs solution: %s INF, %s' % (
                    ', '.join(infs), listing(sols))))
    return problems


def listing(pairs):
    groups = collections.defaultdict(list)
    for l, v in pairs:
        groups['%.10g' % v].append(l)
    return '; '.join('%s: %s' % (v, ', '.join(ls)) for v, ls in groups.items())
