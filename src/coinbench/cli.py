"""The coinbench command.

  coinbench run CONFIG [--dry-run] [--limit N] [--jobs N] [--rerun-failed]
  coinbench convert CONFIG.py [-o FILE.toml | -o -] [--force]
  coinbench parse RUNS... [--csv FILE]
  coinbench check RUNS...
  coinbench compare RUNS...
  coinbench diff BASE NEW [--all]
  coinbench profile RUNS... --out FILE [--name LABEL=TEXT] [--short LABEL=TEXT] [--note TEXT]

CONFIG is a TOML or Python file (see config.py); convert writes the TOML version of a Python one.
RUNS are LABEL=DIR (DIR is .../version/scenario/testset, or a directory above it), a directory
(labelled by its path), or labels from a registry: a Python file that defines
RUNS = {label: directory or [candidate directories]} (--registry, or $COINBENCH_REGISTRY).
With --solu FILE, results are checked against reference values in MIPLIB .solu format, and runs
that contradict them become WRONG.
"""

import argparse
import importlib.util
import os
import sys

from . import analysis, backends, config, jobs, reference, results
from .analysis import failed


def loadRegistry(path):
    path = path or os.environ.get('COINBENCH_REGISTRY')
    if not path:
        return None
    spec = importlib.util.spec_from_file_location('coinbenchRegistry', os.path.expanduser(path))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return getattr(module, 'RUNS')


def loadRuns(a, quiet=False):
    runs = results.resolveRuns(a.runs, loadRegistry(a.registry))
    df = results.load(runs, timeLimit=a.time_limit, quiet=quiet)
    if not len(df):
        raise SystemExit('no runs found')
    if a.solu:
        n = reference.applySolu(df, reference.readSolu(a.solu), a.obj_tol)
        if n and not quiet:
            print('%d runs contradict %s and are marked WRONG' % (n, a.solu))
    return df


def cmdRun(a):
    cfg = config.load(a.config)
    rerun = None
    if a.rerun_failed:
        def rerun(outfile):
            r = results.parseRun(outfile, outfile[:-len('.out')] + '.err')
            return failed(r['status'], r['exit'])
    js = jobs.jobs(cfg, rerun)
    if a.limit is not None:
        js = js[:a.limit]
    counts = {}
    for j in js:
        counts[(j.version, j.scenario)] = counts.get((j.version, j.scenario), 0) + 1
    print('%d jobs to run (runs with output are skipped%s), output in %s'
          % (len(js), ' unless they failed' if a.rerun_failed else '', cfg.outputDir))
    for (v, s), n in counts.items():
        print('  %-30s %-20s %d' % (v, s, n))
    if a.dry_run:
        for j in js[:6]:
            print('  e.g. ' + ' '.join(j.cmd))
            if j.paramfile:
                print('       %s: %s' % (os.path.basename(j.paramfile),
                                         ', '.join('%s %s' % kv for kv in j.params.items())))
        return
    if not js:
        return
    missing = sorted({os.path.expanduser(cfg.versions[j.version]['exe']) for j in js}
                     - {e for e in (os.path.expanduser(v['exe']) for v in cfg.versions.values())
                        if os.access(e, os.X_OK)})
    if missing:
        raise SystemExit('not an executable: ' + ', '.join(missing))
    jobs.writeParamFiles(js)
    backends.run(cfg, js, a.jobs)


def cmdConvert(a):
    from . import convert
    if not a.config.endswith('.py'):
        raise SystemExit('convert takes a Python configuration (a .py file)')
    out = a.output or os.path.splitext(a.config)[0] + '.toml'
    if out != '-' and os.path.exists(out) and not a.force:
        raise SystemExit('%s exists; use --force to replace it' % out)
    text, dropped = convert.convert(a.config, None if out == '-' else os.path.abspath(out))
    if out == '-':
        sys.stdout.write(text)
    else:
        with open(out, 'w') as f:
            f.write(text)
        print('wrote %s' % out)
    if dropped:
        print('%s: comments not carried over, on line%s %s' % (
            a.config, 's' if len(dropped) > 1 else '', ', '.join(map(str, dropped))),
            file=sys.stderr)


def cmdParse(a):
    import pandas as pd
    df = loadRuns(a)
    cols = ['label', 'testset', 'instance', 'solver', 'status', 'obj', 'bound', 'pdgap', 'nodes',
            'wall', 'exit', 'note']
    with pd.option_context('display.width', 200, 'display.max_rows', 40):
        print(df[cols])
    print()
    print(df.groupby('label', sort=False).status.value_counts().unstack(fill_value=0).to_string())
    if a.csv:
        df.to_csv(a.csv, index=False)
        print('wrote', a.csv)


def cmdCheck(a):
    df = loadRuns(a)
    wrong = df[df.status == 'WRONG']
    for _, r in wrong.iterrows():
        print('WRONG %s %s/%s: %s' % (r.label, r.testset, r.instance, r.wrong))
    problems = reference.consistency(df, a.obj_tol)
    for name, msg in problems:
        print('INCONSISTENT %s: %s' % (name, msg))
    solved = df[df.status.isin(analysis.SOLVED)].groupby(['testset', 'instance']).ngroups
    print('%d runs of %d instances; %d instances solved by at least one run; %d wrong runs; '
          '%d contradictions between runs' % (len(df), df.groupby(['testset', 'instance']).ngroups,
                                              solved, len(wrong), len(problems)))
    isFailed = [failed(s, e) and s != 'WRONG' for s, e in zip(df.status, df.exit)]
    fails = df[isFailed]
    if len(fails):
        print('%d failed runs:' % len(fails))
        for _, r in fails.iterrows():
            print('  %s %s/%s: %s %s' % (r.label, r.testset, r.instance, r.status, r.note or ''))
    if len(wrong) or problems:
        sys.exit(1)


def cmdCompare(a):
    df = loadRuns(a)
    print(analysis.compare(df, list(results.resolveRuns(a.runs, loadRegistry(a.registry)))))


def cmdDiff(a):
    a.runs = [a.base, a.new]
    df = loadRuns(a)
    labels = list(results.resolveRuns(a.runs, loadRegistry(a.registry)))
    text, _ = analysis.diff(df, labels[0], labels[1], listAll=a.all)
    print(text, end='')


def cmdProfile(a):
    from . import profiles
    df = loadRuns(a, quiet=True)
    names = list(results.resolveRuns(a.runs, loadRegistry(a.registry)))
    print(profiles.profile(df, a.out, names, dict(n.split('=', 1) for n in a.name),
                           dict(n.split('=', 1) for n in a.short), a.note))


def main(argv=None):
    ap = argparse.ArgumentParser(prog='coinbench', description=__doc__.split('\n')[0])
    sub = ap.add_subparsers(dest='command', required=True)

    p = sub.add_parser('run', help='run or submit the jobs of an experiment')
    p.add_argument('config', help='the experiment configuration (a .toml or .py file)')
    p.add_argument('--dry-run', action='store_true', help='list the jobs, run nothing')
    p.add_argument('--limit', type=int, default=None, help='run only the first N jobs')
    p.add_argument('--jobs', type=int, default=1, help='local runs: run N jobs at a time')
    p.add_argument('--rerun-failed', action='store_true',
                   help='also rerun runs whose output shows a failure (crash, memory, ...)')
    p.set_defaults(func=cmdRun)

    p = sub.add_parser('convert', help='write the TOML version of a Python configuration')
    p.add_argument('config', help='the Python configuration')
    p.add_argument('-o', '--output', default=None,
                   help='the TOML file (default: CONFIG with .toml; - for standard output)')
    p.add_argument('--force', action='store_true', help='replace the TOML file if it exists')
    p.set_defaults(func=cmdConvert)

    def common(p, runs=True):
        if runs:
            p.add_argument('runs', nargs='+', help='LABEL=DIR, DIR, or a registry label')
        p.add_argument('--registry', default=None, help='Python file defining RUNS')
        p.add_argument('--solu', default=None, help='reference values (.solu)')
        p.add_argument('--obj-tol', type=float, default=1e-4,
                       help='relative tolerance for objective values (default 1e-4)')
        p.add_argument('--time-limit', type=float, default=None,
                       help='time limit for runs that do not state it')

    p = sub.add_parser('parse', help='parse runs into a table')
    common(p)
    p.add_argument('--csv', default=None, help='write the table to this file')
    p.set_defaults(func=cmdParse)

    p = sub.add_parser('check', help='wrong answers, contradictions between runs, failures')
    common(p)
    p.set_defaults(func=cmdCheck)

    p = sub.add_parser('compare', help='head-to-head comparison of the first run with the others')
    common(p)
    p.set_defaults(func=cmdCompare)

    p = sub.add_parser('diff', help='run-by-run regression check of NEW against BASE')
    p.add_argument('base')
    p.add_argument('new')
    common(p, runs=False)
    p.add_argument('--all', action='store_true', help='list the instances of every category')
    p.set_defaults(func=cmdDiff)

    p = sub.add_parser('profile', help='performance profiles')
    common(p)
    p.add_argument('--out', required=True, help='output image (e.g. profiles.png)')
    p.add_argument('--name', action='append', default=[], help='LABEL=legend text')
    p.add_argument('--short', action='append', default=[], help='LABEL=curve-end text')
    p.add_argument('--note', default=None, help='note under the figure')
    p.set_defaults(func=cmdProfile)

    a = ap.parse_args(argv)
    a.func(a)


if __name__ == '__main__':
    main()
