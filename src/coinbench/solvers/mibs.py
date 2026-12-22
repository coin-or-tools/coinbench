"""MibS. Parameters (Alps_*, Blis_*, MibS_*) go in a file passed with -param; the instance is
passed with -Alps_instance, and its .aux file, if there is one, with -MibS_auxiliaryInfoFile.

MibS minimizes, so objective values and bounds are in minimization form.

Besides the common fields, the parser collects MibS's statistics as extra columns:
  vf_solved, ub_solved, vf_time, ub_time   lower-level (VF) and upper-bound (UB) problems
  feas_check_time                         Blis "Checking feasibility took"
  cuts_NAME, cutcalls_NAME, cuttime_NAME  each cut generator (Blis0053I), e.g. cuts_mibs
  idic_linking_int, idic_linking_int_fail, isic_fractional, ...   IDIC/ISIC counts
  hypercube_intersection_cuts, benders_binary_cuts, ...           other MibS cut counts
  id_int_calls, id_int_success, id_frac_calls, id_frac_success, id_ls_calls, id_ls_success,
  id_milp_calls, id_milp_success, id_ls_time, id_milp_time, id_intersection_found,
  id_intersection_tries                   improving-direction statistics
  ul_vars, ul_int_vars, ll_vars, ll_int_vars, ul_rows, ll_rows, obj_alignment   structure
  searches                                number of tree searches (more than 1 for SAA runs)
  bound_from_gap                          True if bound was computed from the reported gap
"""

import re

from .base import Solver, newResult, num

# Alps termination messages (AlpsMessage.cpp). Search completed (Alps0208I) is OPT or INF,
# depending on whether a solution was found.
ALPS_STATUS = {
    'Alps0198I': 'ABORT',    # Search failed
    'Alps0202I': 'INF',      # Problem is infeasible
    'Alps0204I': 'NODES',    # Reached node limit
    'Alps0206I': 'MEM',      # Out of memory
    'Alps0208I': 'DONE',     # Search completed
    'Alps0210I': 'SOLS',     # Reached solution limit
    'Alps0230I': 'TIME',     # Reached time limit
}

STATS = [
    (re.compile(r'^Number of problems \(VF\) solved = (\S+)'), 'vf_solved'),
    (re.compile(r'^Number of problems \(UB\) solved = (\S+)'), 'ub_solved'),
    (re.compile(r'^Time for solving problem \(VF\) = (\S+)'), 'vf_time'),
    (re.compile(r'^Time for solving problem \(UB\) = (\S+)'), 'ub_time'),
    (re.compile(r'^Blis0040I Checking feasibility took (\S+) seconds'), 'feas_check_time'),
    (re.compile(r'^Local Search CPU time spent: (\S+)'), 'id_ls_time'),
    (re.compile(r'^MILP CPU time spent: (\S+)'), 'id_milp_time'),
    (re.compile(r'^Number of UL Variables \(total\): (\S+)'), 'ul_vars'),
    (re.compile(r'^Number of UL Variables \(integer\): (\S+)'), 'ul_int_vars'),
    (re.compile(r'^Number of LL Variables \(total\): (\S+)'), 'll_vars'),
    (re.compile(r'^Number of LL Variables \(integer\): (\S+)'), 'll_int_vars'),
    (re.compile(r'^Number of UL Rows: (\S+)'), 'ul_rows'),
    (re.compile(r'^Number of LL Rows: (\S+)'), 'll_rows'),
    (re.compile(r'^Degree of objective alignment: (\S+)'), 'obj_alignment'),
]
CUT_COUNT = re.compile(r'^Number of (.+) Cuts Generated: (\d+)')
IC_COUNT = re.compile(r'^\s+(Full Int|Linking Int|Second-level Int|Fractional) (IDIC|ISIC)'
                      r'( \(Fail\))?:\s+(\d+)')
ID_CALLS = re.compile(r'^Improving direction (integer calls|fractional calls|Local Search|MILP) '
                      r'(\d+) successful out of (\d+)')
ID_KEYS = {'integer calls': 'int', 'fractional calls': 'frac', 'Local Search': 'ls',
           'MILP': 'milp'}
CUT_GEN = re.compile(r'^Blis0053I Called (.+) cut generator (\d+) times, generated (\d+) cuts, '
                     r'CPU time (\S+) seconds')
GAP = re.compile(r'^Blis0058I Relative optimality gap is (\S+)%')
QUALITY = re.compile(r'^Alps026[01]I Best solution found had quality (\S+)')
NODE_LOG_HEADER = 'Nodes Done   Upper Bound   Lower Bound'


def slug(s):
    return re.sub(r'[^a-z0-9]+', '_', s.lower()).strip('_')


def boundFromGap(ub, gapPercent):
    """The dual bound lb for which Blis reports this gap: 100 (ub - lb) / (|lb| + 1)
    (BlisModel.cpp). The gap is printed with two decimals, so lb is approximate. If ub > 1 and
    the gap is over 100%, both a negative and a positive lb give the gap; then None."""
    g = gapPercent / 100.0
    found = []
    lb = (ub - g) / (1 + g)              # lb >= 0: ub - lb = g (lb + 1)
    if 0 <= lb <= ub:
        found.append(lb)
    if g != 1:
        lb = (g - ub) / (g - 1)          # lb < 0: ub - lb = g (1 - lb)
        if lb < 0 and lb <= ub:
            found.append(lb)
    elif ub == 1:
        return None                      # every lb < 0 gives a gap of 100%
    return found[0] if len(found) == 1 else None


class Mibs(Solver):
    name = 'mibs'
    paramFlag = '-param'

    def normalizeParams(self, params):
        """Keys without the leading '-' (the parameter-file form)."""
        return {k.lstrip('-'): v for k, v in params.items()}

    def command(self, exe, instance, params, paramfile):
        cmd = [exe, '-param', paramfile, '-Alps_instance', instance.path]
        if instance.aux and 'MibS_auxiliaryInfoFile' not in params:
            cmd += ['-MibS_auxiliaryInfoFile', instance.aux]
        return cmd

    def timeLimit(self, params, args):
        t = num(params.get('Alps_timeLimit'))
        for k, v in zip(args, args[1:]):
            if k == '-Alps_timeLimit':
                t = num(v)
        return t

    def detect(self, text):
        return 'Welcome to MibS' in text

    def parse(self, text, err):
        r = newResult()
        r['searches'] = 0
        r['bound_from_gap'] = False
        version = buildDate = None
        stop = None
        noSolution = False
        cost = None
        nodes = cpu = wall = None
        inNodeLog = False
        for line in text.splitlines():
            s = line.strip()
            if inNodeLog:
                p = s.split()
                if p and all(re.match(r'^[-+]?[\d.]+(e[-+]?\d+)?%?$', x) for x in p):
                    # "Done LB Time Left" before a solution, "Done UB LB Gap Time Left" after
                    if r['rootbound'] is None and p[0] == '0' and len(p) in (4, 6):
                        r['rootbound'] = num(p[1] if len(p) == 4 else p[2])
                    continue
                if s:
                    inNodeLog = False
            if s.startswith(NODE_LOG_HEADER):
                inNodeLog = True
                continue
            if line.startswith('Alps0250I'):
                r['searches'] += 1
                continue
            code = line[:9]
            if code in ALPS_STATUS:
                stop = ALPS_STATUS[code]
                continue
            if line.startswith('Alps0200I'):
                stop = 'UNK'
                r['note'] = 'incomplete search (Alps0200I)'
                continue
            m = QUALITY.match(line)
            if m:
                r['obj'] = num(m.group(1))
                continue
            if line.startswith('Alps0262I No solution found'):
                noSolution = True
                continue
            if line.startswith('Alps0265I') or line.startswith('Alps0264I'):
                nodes = (nodes or 0) + int(line.split()[-1])
                continue
            if line.startswith('Alps0274I Search CPU time:'):
                cpu = (cpu or 0) + num(line.split()[-2])
                continue
            if line.startswith('Alps0278I Search wall-clock time:'):
                wall = (wall or 0) + num(line.split()[-2])
                continue
            m = GAP.match(line)
            if m:
                r['solver_gap'] = num(m.group(1))
                continue
            if line.startswith('Cost = '):
                cost = num(line.split()[-1])
                continue
            if line.startswith('ERROR:'):
                # MibS prints a CoinError and exits with code 0
                r['status'] = 'ERROR'
                r['note'] = line[len('ERROR:'):].strip()
                continue
            if line.startswith('Version:') and version is None:
                version = line.split(':', 1)[1].strip()
                continue
            if line.startswith('Build Date:') and buildDate is None:
                buildDate = line.split(':', 1)[1].strip()
                continue
            m = CUT_GEN.match(line)
            if m:
                g = slug(m.group(1))
                r['cutcalls_' + g] = int(m.group(2))
                r['cuts_' + g] = int(m.group(3))
                r['cuttime_' + g] = num(m.group(4))
                continue
            m = IC_COUNT.match(line)
            if m:
                key = '%s_%s%s' % (m.group(2).lower(), slug(m.group(1)), '_fail' if m.group(3) else '')
                r[key] = int(m.group(4))
                continue
            m = CUT_COUNT.match(line)
            if m:
                r[slug(m.group(1)) + '_cuts'] = int(m.group(2))
                continue
            m = ID_CALLS.match(line)
            if m:
                k = ID_KEYS[m.group(1)]
                r['id_%s_success' % k] = int(m.group(2))
                r['id_%s_calls' % k] = int(m.group(3))
                continue
            if line.startswith('Interesection found') or line.startswith('Intersection found'):
                p = re.findall(r'\d+', line)
                if len(p) >= 2:
                    r['id_intersection_found'], r['id_intersection_tries'] = int(p[0]), int(p[1])
                continue
            for pat, key in STATS:
                m = pat.match(line)
                if m:
                    r[key] = num(m.group(1))
                    break

        if version is not None:
            r['version'] = version + (', built ' + buildDate if buildDate else '')
        if r['obj'] is None and cost is not None:
            r['obj'] = cost
        if noSolution:
            r['obj'] = None
        r['nodes'] = nodes if nodes is not None else -1
        r['cpu'], r['wall'] = cpu, wall
        if r['status'] != 'ERROR' and stop is not None:
            r['status'] = ('OPT' if r['obj'] is not None else 'INF') if stop == 'DONE' else stop
        if r['status'] == 'OPT':
            r['bound'] = r['obj']
        elif r['obj'] is not None and r['solver_gap'] is not None:
            r['bound'] = boundFromGap(r['obj'], r['solver_gap'])
            r['bound_from_gap'] = r['bound'] is not None
        return r
