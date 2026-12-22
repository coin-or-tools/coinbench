"""SYMPHONY. Parameters go in a file passed with -f (one "key value" per line), so any parameter
can be set and the file records what each run used. Ported from SYMPHONY/scripts-slurm."""

import collections
import re

from .base import Solver, newResult, num

# SYMPHONY's boxed final message (master.cpp); checked with startswith after "* "
FINAL_STATUS = [
    ('Optimal Solution Found in Preprocessing', 'OPT'),
    ('Optimal Solution Found', 'OPT'),
    ('Problem Found Infeasible in Preprocessing', 'INF'),
    ('Problem Infeasible', 'INF'),
    ('Problem Found Unbounded in Preprocessing', 'UNBD'),
    ('Relaxation Unbounded', 'UNBD'),
    ('Time Limit Reached', 'TIME'),
    ('Node Limit Reached', 'NODES'),
    ('Target Gap Achieved', 'GAP'),
    ('Stopping After Finding First Feasible Solution', 'SOLS'),
    ('Abort Requested', 'INTR'),
    ('Terminated abnormally with error message', 'ERROR'),
    ('A process has died abnormally', 'ABORT'),
]

NUMBER = re.compile(r'[-+]?\d+(\.\d+)?(e[-+]?\d+)?')
SOLUTION_LINE = re.compile(r'^\S+\s+[-+]?[\d.]+(e[-+]?\d+)?$')


class Symphony(Solver):
    name = 'symphony'
    paramFlag = '-f'

    def command(self, exe, instance, params, paramfile):
        fmt = '-L' if instance.path.endswith(('.lp', '.lp.gz')) else '-F'
        return [exe, fmt, instance.path, '-f', paramfile]

    def threads(self, params):
        """max_active_nodes: an OpenMP build otherwise uses every processor it sees."""
        try:
            return max(1, int(params.get('max_active_nodes', 1)))
        except ValueError:
            return 1

    def timeLimit(self, params, args):
        return num(params.get('time_limit'))

    def detect(self, text):
        return 'SYMPHONY MILP Solver' in text

    def parse(self, text, err):
        r = newResult()
        r['created'] = -1
        noSolution = False
        warnings = collections.Counter()
        inSolution = False
        for line in text.splitlines():
            s = line.strip()
            # Skip the solution listing: variable names like error_17 aren't errors.
            if s.startswith('Column names and values of nonzeros'):
                inSolution = True
                continue
            if inSolution:
                if s.startswith('+++') or SOLUTION_LINE.match(s):
                    continue
                inSolution = False
            if re.search(r'warning|error', s, re.I) and not s.startswith('harness:'):
                # e.g. "#####Warning: lower bound decrease detected"
                warnings[NUMBER.sub('N', s.strip('#* '))] += 1
            if s.startswith('* ') and r['status'] == 'UNK':
                msg = s[2:].rstrip('* ').strip()
                for t, st in FINAL_STATUS:
                    if msg.startswith(t):
                        r['status'] = st
                        if st == 'ERROR':
                            r['note'] = msg
                        break
            elif s.startswith('==  Version:'):
                r['version'] = s.split(':', 1)[1].strip()
            elif s.startswith('==  Build Date:'):
                r['version'] = (r['version'] or '') + ', built ' + s.split(':', 1)[1].strip()
            elif s.startswith('Total User Time'):
                r['cpu'] = num(s.split()[-1])
            elif s.lower().startswith('total wallclock time'):
                r['wall'] = num(s.split()[-1])
            elif s.startswith('Number of analyzed nodes:'):
                r['nodes'] = int(s.split()[-1])
            elif s.startswith('Number of created nodes'):
                r['created'] = int(s.split()[-1])
            elif s.startswith('Lower Bound in Root:'):
                r['rootbound'] = num(s.split()[-1])
            elif s.startswith('Solution Cost:'):
                r['obj'] = num(s.split()[-1])
            elif s.startswith('Current Upper Bound:'):
                if r['obj'] is None:
                    r['obj'] = num(s.split()[-1])
            elif s.startswith('Current Lower Bound:'):
                r['bound'] = num(s.split()[-1])
            elif s.startswith('Gap Percentage:'):
                r['solver_gap'] = num(s.split()[-1])
            elif s.startswith('No Solution Found'):
                noSolution = True
        r['warnings'] = sum(warnings.values())
        r['warning_kinds'] = '; '.join('%s (%d)' % kv for kv in warnings.most_common(3))
        if noSolution:
            r['obj'] = None
        if r['status'] == 'OPT' and r['obj'] is not None:
            r['bound'] = r['obj']
        return r

    def classifyUnknown(self, result, exitCode):
        # Finished normally without a result, e.g. the instance could not be read
        return 'NOREAD' if exitCode == 0 else result['status']
