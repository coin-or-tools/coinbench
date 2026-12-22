"""The interface of a solver plugin, and what the output parsers share."""

# Outcome codes. Solved: the search finished. Limits: stopped on a limit the run set.
# Failures: everything else (ERROR, ABORT, MEM, WALL, NOREAD, UNK; WRONG after checking).
SOLVED = ('OPT', 'INF', 'UNBD')
LIMITS = ('TIME', 'NODES', 'SOLS', 'GAP')

# Messages in the .err file from the scheduler or the OS, for runs killed before printing a
# result. Checked in order; the first match wins.
ERR_STATUS = [
    ('oom_kill', 'MEM'),                 # SLURM: "Detected 1 oom_kill event"
    ('oom-kill', 'MEM'),                 # older SLURM
    ('job killed: vmem', 'MEM'),         # PBS
    ('job killed: pmem', 'MEM'),
    ('job killed: mem', 'MEM'),
    ('std::bad_alloc', 'MEM'),
    ('No more memory available', 'MEM'),     # CoinUtils allocation failure
    ('DUE TO TIME LIMIT', 'WALL'),       # SLURM "CANCELLED AT ... DUE TO TIME LIMIT", local wallLimit
    ('job killed: walltime', 'WALL'),    # PBS
    ('Aborted', 'ABORT'),
    ('Segmentation fault', 'ABORT'),
    ('core dumped', 'ABORT'),
]


def num(s):
    """s as a float, or None."""
    try:
        return float(s)
    except (TypeError, ValueError):
        return None


def errStatus(err):
    """The status that a message in the .err file implies, or None."""
    for text, status in ERR_STATUS:
        if text in err:
            return status
    return None


def newResult():
    """The fields every parser fills in. A parser may add its own, which become extra columns.

    status      an outcome code (see SOLVED, LIMITS)
    obj         objective value of the best solution (None if there is none)
    bound       final dual bound (None if unknown)
    rootbound   dual bound at the end of root processing (None if unknown)
    nodes       nodes processed (-1 if unknown)
    cpu, wall   the solver's own times
    solver_gap  the gap the solver reports, in percent
    version     the solver's version line(s)
    timelimit   the time limit, if the output states it
    note        details of failures
    """
    return dict(status='UNK', obj=None, bound=None, rootbound=None, nodes=-1, cpu=None,
                wall=None, solver_gap=None, version=None, timelimit=None, note='')


class Solver:
    """A solver plugin: how to run the solver and how to read its output.

    name        the name configurations use ('solver': name) and result tables show
    paramFlag   the option that passes a parameter file (SYMPHONY '-f', MibS '-param'). If set,
                each version and scenario gets one parameter file, written by paramFileText(),
                whose contents the batch script copies into the output. If None, parameters go
                on the command line.
    """
    name = None
    paramFlag = None

    def normalizeParams(self, params):
        """The parameters as they will be passed (e.g. in the order the solver needs)."""
        return dict(params)

    def command(self, exe, instance, params, paramfile):
        """The command line for one run (a list). instance is an instances.Instance."""
        raise NotImplementedError

    def paramFileText(self, params):
        """The contents of the parameter file (if paramFlag is set)."""
        return ''.join('%s %s\n' % (k, v) for k, v in params.items())

    def threads(self, params):
        """Cores to request for a run."""
        return 1

    def timeLimit(self, params, args):
        """The time limit a run used, from its parameter-file lines (dict) and its command-line
        arguments (list), or None if it is not set there."""
        return None

    def detect(self, text):
        """True if text is this solver's output."""
        return False

    def parse(self, text, err):
        """The result of one run from its output (text) and error output (err): a dict with the
        fields of newResult(), plus any extra fields."""
        raise NotImplementedError

    def classifyUnknown(self, result, exitCode):
        """The status of a run whose output has no recognisable result (status UNK)."""
        return result['status']
