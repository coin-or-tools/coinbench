"""Cbc. Parameters go on the command line, in order; the output may be in the 2.10 format or
the sectioned format of master. Ported from the Cbc harness (Cbc/scripts-slurm/process.py)."""

import math
import re

from .base import Solver, newResult, num

# Final "Result - ..." line, the same in 2.10 and master
RESULT_STATUS = [
    ('Optimal solution found', 'OPT'),    # also "(within gap tolerance)"
    ('Stopped on time limit', 'TIME'),
    ('Stopped on node limit', 'NODES'),
    ('Stopped on solution limit', 'SOLS'),
    ('Problem proven infeasible', 'INF'),
    ('Linear relaxation infeasible', 'INF'),
    ('Linear relaxation unbounded', 'UNBD'),
    ('Stopped on memory limit', 'MEM'),   # master
    ('Run abandoned', 'ABORT'),
    ('user ctrl-c', 'INTR'),
    ('User ctrl-c', 'INTR'),
    ('user event', 'INTR'),               # master's name for ctrl-c/event stops
]

# Runs that end before branch and bound print one of these instead of a "Result - ..." line
# (master), or no summary at all (read errors)
EARLY_STATUS = [
    ('Pre-processing says infeasible', 'INF'),    # "...or unbounded"
    ('Clique Strengthening says infeasible', 'INF'),
    ('Problem is infeasible', 'INF'),
    ('Problem is unbounded', 'UNBD'),
    ('LP relaxation stopped on time limit', 'TIME'),
    ('** Current model not valid', 'NOREAD'),
    ('errors on input', 'NOREAD'),
]

ROOT_BOUND = re.compile(r'Cut generation complete \S+ \d+ cuts, obj (\S+) \S+ (\S+) in \d+ pass')
TIME_LIMIT_ARG = re.compile(r'(?:^|\s)-?sec(?:onds)?\s+([0-9.eE+]+)')


class Cbc(Solver):
    name = 'cbc'

    def normalizeParams(self, params):
        """Cbc runs its command-line actions in order, so 'solve' is moved to the end."""
        p = dict(params)
        for k in ('-solve', 'solve'):
            if k in p:
                p[k] = p.pop(k)
        return p

    def command(self, exe, instance, params, paramfile):
        cmd = [exe, instance.path]
        for k, v in params.items():
            cmd.append(k)
            if v is not None and v != '':
                cmd.append(str(v))
        return cmd

    def threads(self, params):
        for k in ('-threads', 'threads'):
            if k in params:
                try:
                    return max(1, int(params[k]))
                except ValueError:
                    pass
        return 1

    def timeLimit(self, params, args):
        m = TIME_LIMIT_ARG.search(' '.join(args))
        return float(m.group(1)) if m else None

    def detect(self, text):
        return re.search(r'^(CBC |Welcome to the CBC MILP Solver|Cbc\d{4}I)', text, re.M) is not None

    def parse(self, text, err):
        r = newResult()
        r['fathom_nodes'] = 0
        early = version = buildDate = None
        for line in text.splitlines():
            if not line:
                continue
            # master: "  args: file -sec 3600 -solve"
            # 2.10:   "command line - cbc file -sec 3600 -solve (default strategy 1)"
            if line.startswith('  args:') or line.startswith('command line -'):
                m = TIME_LIMIT_ARG.search(line)
                if m:
                    r['timelimit'] = float(m.group(1))
            # master: "CBC devel (git:79d038ab) — COIN-OR Branch and Cut" ("--" without UTF-8)
            # 2.10:   "Version: 2.10.11" and "Build Date: Oct 30 2026"
            elif line.startswith('CBC '):
                m = re.match('CBC (.*?) (?:—|--) COIN-OR Branch and Cut', line)
                if m:
                    r['version'] = m.group(1)
            elif line.startswith('Version:') and version is None:
                version = ' '.join(line.split()[1:])
            elif line.startswith('Build Date:') and buildDate is None:
                buildDate = ' '.join(line.split()[2:])
            elif line.startswith('Result - '):
                for t, st in RESULT_STATUS:
                    if t in line:
                        r['status'] = st
                        break
            elif line.startswith('Objective value:'):
                r['obj'] = num(line.split()[2])
            elif line.startswith('Lower bound:') or line.startswith('Upper bound:'):
                r['bound'] = num(line.split()[2])
            elif line.startswith('Gap:'):
                # a fraction (obj - bound)/|bound|; negative when maximizing, "inf" when the
                # bound is zero (left as no gap)
                g = num(line.split()[1])
                if g is not None and math.isfinite(g):
                    r['solver_gap'] = 100 * abs(g)
            elif line.startswith('Enumerated nodes:'):
                # N includes the F nodes enumerated inside Clp's fathom() in every version, so it
                # is comparable across versions. master: "Enumerated nodes:   N  (from fathoming F)"
                r['nodes'] = int(line.split()[2])
                m = re.search(r'\(from fathoming (\d+)\)', line)
                if m:
                    r['fathom_nodes'] = int(m.group(1))
            elif line.startswith('Cbc0041I'):
                # 2.10: "... (complete fathoming T times, F nodes taking I iterations)"
                m = re.search(r'complete fathoming \d+ times, (\d+) nodes', line)
                if m:
                    r['fathom_nodes'] = int(m.group(1))
            elif line.startswith('Total time'):
                # master: CPU and wallclock on separate lines (until Oct 2026 one line);
                # 2.10: "Total time (CPU seconds): C   (Wallclock seconds): W"
                m = re.search(r'\(CPU seconds\):\s*(\S+)', line)
                if m:
                    r['cpu'] = num(m.group(1))
                m = re.search(r'\(Wallclock seconds\):\s*(\S+)', line)
                if m:
                    r['wall'] = num(m.group(1))
            elif 'Cut generation complete' in line:
                # master: "✔ Cut generation complete — 218 cuts, obj 43.3356 → 120.662 in 100 passes"
                # (the first one: a restart repeats it)
                m = ROOT_BOUND.search(line)
                if m and r['rootbound'] is None:
                    r['rootbound'] = num(m.group(2))
            else:
                for t, st in EARLY_STATUS:
                    if line.startswith(t):
                        early = st
                        break
        if r['status'] == 'UNK' and early is not None:
            r['status'] = early
        # Development builds before master's new output all say "Devel (unstable)" or "devel";
        # the build date tells them apart
        if version is not None:
            r['version'] = version + (', built ' + buildDate if buildDate else '')
        if r['status'] == 'OPT' and r['obj'] is not None and r['bound'] is None:
            r['bound'] = r['obj']
        return r
