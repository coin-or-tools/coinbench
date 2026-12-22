"""Parsing runs into one table.

Every row has the common fields of solvers.base.newResult(), the solver's extra fields, and:

  label, testset, instance   which run (testset is the name of the directory of the .out file)
  solver      the solver whose banner the output has
  build       checksum of the executable from the harness lines, or the solver's version line
  elapsed     the whole job's elapsed time from the harness (includes reading the instance)
  exit        the job's exit code from the harness (None if the job was killed or ran without
              the batch script)
  host        where it ran
  pdgap       primal-dual gap |obj - bound| / max(|obj|, |bound|), the same formula for every
              solver; 0 when solved, 1 if there is no solution or no bound
  wrong       why the result contradicts a reference (see reference.py), else None

Conventions, the same as in the Cbc and SYMPHONY harnesses:

  status   OPT, INF, UNBD (solved); TIME, NODES, SOLS, GAP (stopped on a limit); ERROR (the
           solver stopped with an error), ABORT (crash), MEM (out of memory), WALL (killed at the
           scheduler's time limit), NOREAD, INTR, UNK; WRONG (contradicts a reference)
  cpu/wall the solver's own times; the time limit for TIME (if it is known); PENALTY for
           failures
"""

import collections
import math
import os

import pandas as pd

from . import solvers
from .solvers.base import LIMITS, SOLVED, errStatus

PENALTY = 100000.0


def readHarness(text):
    """The "harness:" lines that the batch script prints, as a dict."""
    h = {'libs': [], 'params': {}, 'env': {}, 'args': []}
    for line in text.splitlines():
        if not line.startswith('harness: '):
            continue
        p = line[len('harness: '):].split()
        if not p:
            continue
        if p[0] == 'exe' and len(p) >= 4:
            h['exe'], h['sha'] = p[1], p[3]
        elif p[0] == 'lib' and len(p) >= 4:
            h['libs'].append((os.path.basename(p[1]), p[3]))
        elif p[0] == 'args':
            h['args'] = p[1:]
        elif p[0] == 'param' and len(p) >= 2:
            h['params'][p[1]] = ' '.join(p[2:])
        elif p[0] == 'env' and len(p) >= 2:
            k, _, v = p[1].partition('=')
            h['env'][k] = v
        elif p[0] == 'exit' and len(p) >= 4:
            h['exit'], h['elapsed'] = int(p[1]), float(p[3])
        elif p[0] == 'host' and len(p) >= 2:
            h['host'] = p[1]
    return h


def pdgap(obj, bound, status):
    """Primal-dual gap |obj - bound| / max(|obj|, |bound|), at most 1."""
    if status in SOLVED:
        return 0.0
    if obj is None or bound is None or not math.isfinite(obj) or not math.isfinite(bound):
        return 1.0
    if obj == bound:
        return 0.0
    if obj * bound < 0:
        return 1.0
    return min(1.0, abs(obj - bound) / max(abs(obj), abs(bound)))


def read(path):
    if path is None or not os.path.exists(path):
        return ''
    with open(path, encoding='utf-8', errors='replace') as f:
        return f.read()


def parseRun(outPath, errPath=None, timeLimit=None):
    """Parse one run. The solver is detected from the output; the time limit is taken from the
    run's parameters or command line, else from the output, else timeLimit."""
    text = read(outPath)
    err = read(errPath)
    h = readHarness(text)
    solver = solvers.detect(text)
    if solver is None:
        exe = os.path.basename(h.get('exe', ''))
        solver = next((s for n, s in solvers.SOLVERS.items() if n in exe.lower()), None)
    if solver is None:
        r = solvers.base.newResult()
        r['note'] = 'no solver banner'
    else:
        r = solver.parse(text, err)
    tl = solver.timeLimit(h['params'], h['args']) if solver else None
    r['timelimit'] = tl or r.get('timelimit') or timeLimit
    r['solver'] = solver.name if solver else 'unknown'
    r['build'] = h.get('sha') or r.get('version') or 'None'
    r.pop('version', None)
    r['elapsed'] = h.get('elapsed')
    r['exit'] = h.get('exit')
    r['host'] = h.get('host')

    if r['status'] == 'UNK':
        r['status'] = errStatus(err) or r['status']
    if r['status'] == 'UNK' and solver is not None:
        r['status'] = solver.classifyUnknown(r, r['exit'])
    if r['exit'] not in (None, 0):
        sig = r['exit'] - 128 if r['exit'] > 128 else None
        r['note'] = (r['note'] + '; ' if r['note'] else '') + (
            'exit %d (signal %d)' % (r['exit'], sig) if sig else 'exit %d' % r['exit'])
        if r['status'] == 'UNK':
            r['status'] = 'ABORT'

    if r['status'] in SOLVED:
        pass
    elif r['status'] == 'TIME':
        if r['timelimit']:
            r['cpu'] = r['wall'] = float(r['timelimit'])
    elif r['status'] not in LIMITS:
        r['cpu'] = r['wall'] = PENALTY
    if r['wall'] is None:
        r['wall'] = PENALTY
    if r['cpu'] is None:
        r['cpu'] = r['wall']
    r['pdgap'] = pdgap(r['obj'], r['bound'], r['status'])
    r['wrong'] = None
    return r


def instanceName(outname):
    """The instance name from an output file name (also strips 'x.mps.out' and the old
    'x.mp.out' names of the Cbc harness)."""
    name = outname[:-len('.out')]
    for ext in ('.mps', '.mp'):
        if name.endswith(ext):
            return name[:-len(ext)]
    return name


def outputFiles(d):
    """(test set, .out path) for every output under d. d may be one test set's directory
    (.../version/scenario/testset), whose name is then the test set, or any directory above
    it, and then the test set is the path below d (e.g. 'default/MIPLIB2017')."""
    d = os.path.normpath(d)
    for root, dirs, files in os.walk(d):
        dirs.sort()
        t = os.path.basename(d) if root == d else os.path.relpath(root, d)
        for f in sorted(files):
            if f.endswith('.out'):
                yield t, os.path.join(root, f)


def loadDir(label, d, timeLimit=None):
    rows = []
    for t, path in outputFiles(d):
        r = parseRun(path, path[:-len('.out')] + '.err', timeLimit)
        rows.append(dict(label=label, testset=t, instance=instanceName(os.path.basename(path)),
                         **r))
    return rows


def load(runs, timeLimit=None, quiet=False):
    """A DataFrame of every run in runs (label -> directory)."""
    rows = []
    for label, d in runs.items():
        if not os.path.isdir(d):
            raise SystemExit('%s: no such directory %s' % (label, d))
        rs = loadDir(label, d, timeLimit)
        if not rs:
            print('WARNING: %s: no .out files under %s' % (label, d))
        rows += rs
    df = pd.DataFrame(rows)
    if not quiet and len(df):
        for w in checkBuilds(df):
            print('WARNING: ' + w)
    return df


def checkBuilds(df):
    """Warnings if a label has outputs from more than one build, or labels share a build."""
    out = []
    labels = collections.defaultdict(list)
    for label, g in df.groupby('label', sort=False):
        builds = g.loc[g.build != 'None', 'build'].value_counts()
        if len(builds) > 1:
            out.append('%s has outputs from %d builds: %s' % (
                label, len(builds), ', '.join('%s (%d)' % kv for kv in builds.items())))
        for b in builds.index:
            labels[b].append(label)
    for b, ls in labels.items():
        if len(ls) > 1:
            out.append('%s all have outputs from build %s (expected if they are scenarios of '
                       'one version)' % (', '.join(ls), b))
    return out


def resolveRuns(specs, registry=None):
    """LABEL=DIR, or LABEL from a registry ({label: directory or list of candidate
    directories, the first that exists is used}), or DIR (labelled by its path) -> {label: dir}."""
    out = {}
    for s in specs:
        if '=' in s:
            label, d = s.split('=', 1)
            out[label] = os.path.expanduser(d)
        elif registry and s in registry:
            cands = registry[s]
            cands = [cands] if isinstance(cands, str) else cands
            found = [os.path.expanduser(c) for c in cands if os.path.isdir(os.path.expanduser(c))]
            if not found:
                raise SystemExit('%s: none of its directories exist: %s' % (s, ', '.join(cands)))
            out[s] = found[0]
        elif os.path.isdir(os.path.expanduser(s)):
            out[s.rstrip('/')] = os.path.expanduser(s)
        else:
            raise SystemExit('%s: not LABEL=DIR, a directory, or a label in the registry' % s)
    return out
