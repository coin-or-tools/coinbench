"""Experiment configurations.

A configuration is a Python file that sets these names (only outputDir, testSets and versions
are required):

  outputDir      output root: results go to outputDir/version/scenario/testset/instance.out
                 (and .err); parameter files to outputDir/version/scenario/params.txt
  testSets       test set name -> directory of instances (.mps, .mps.gz, .lp, ...), or a list
                 of directories
  instanceLists  test set name -> file listing the instances to run, one per line ('#'
                 comments); default: every instance in the directory
  versions       label -> {'solver': 'cbc' | 'symphony' | 'mibs',
                           'exe': path to the binary,
                           'env': {VAR: value} set for the run (e.g. LD_LIBRARY_PATH),
                           'scenarios': [the scenarios to run this version in; default all]}
                 or label -> path, with the solver given by solver (below)
  solver         default solver for versions given only as a path
  scenarios      scenario name -> {solver: {param: value}}, or {param: value} for every
                 solver; default {'default': {}}
  commonParams   solver -> {param: value}, or {param: value} for every solver, added to every
                 scenario after its own parameters
  interleave     run the versions of each instance one after another, so that they run under
                 the same load (default True); False runs all of one version first
  scheduler      'local' (default), 'slurm' or 'pbs'
  testname       the job name for the scheduler (default: the configuration file's name)
  batchScript    the batch script (default: the batch.sh that comes with coinbench)
  sbatchOptions  extra sbatch options for every job (SLURM)
  qsubOptions    extra qsub options, or '#PBS ...' lines, for every job (PBS)
  wallLimit      local runs only: kill a run after this many seconds (default: none)

Parameters are given as the solver takes them: Cbc's with their leading '-' ('-sec': 3600;
'-solve': '' is a flag, and is always moved to the end), SYMPHONY's and MibS's as in a
parameter file ('time_limit': 3600, 'Alps_timeLimit': 3600).

Configurations of the SYMPHONY harness (SYMPHONY/scripts-slurm) work unchanged; those of the
Cbc harness (Cbc/scripts-slurm) need solver = 'cbc'. slurmfile is accepted for batchScript, and
pbsfile is ignored.
"""

import importlib.resources
import importlib.util
import os
import sys

from . import solvers


class Config:
    def __init__(self, module, path):
        self.path = path
        g = lambda name, default=None: getattr(module, name, default)  # noqa: E731
        for name in ('outputDir', 'testSets', 'versions'):
            if g(name) is None:
                raise SystemExit('%s: %s is not set' % (path, name))
        self.outputDir = os.path.abspath(os.path.expanduser(g('outputDir')))
        self.testSets = dict(g('testSets'))
        self.instanceLists = dict(g('instanceLists', {}))
        self.scenarios = dict(g('scenarios', None) or {'default': {}})
        self.commonParams = dict(g('commonParams', {}))
        self.interleave = bool(g('interleave', True))
        self.scheduler = g('scheduler', 'local')
        self.testname = g('testname', os.path.splitext(os.path.basename(path))[0])
        self.batchScript = g('batchScript') or g('slurmfile') or defaultBatchScript()
        self.sbatchOptions = list(g('sbatchOptions', []))
        self.qsubOptions = list(g('qsubOptions', []))
        self.wallLimit = g('wallLimit')
        self.versions = {}
        for v, spec in g('versions').items():
            if isinstance(spec, str):
                if g('solver') is None:
                    raise SystemExit("%s: version %s is a path, but solver is not set" % (path, v))
                spec = {'solver': g('solver'), 'exe': spec}
            spec = dict(spec)
            spec.setdefault('solver', g('solver'))
            solvers.get(spec.get('solver'))
            if 'exe' not in spec:
                raise SystemExit("%s: version %s has no 'exe'" % (path, v))
            unknown = [s for s in spec.get('scenarios', []) if s not in self.scenarios]
            if unknown:
                raise SystemExit('%s: version %s: unknown scenarios %s'
                                 % (path, v, ', '.join(unknown)))
            self.versions[v] = spec
        if self.scheduler not in ('local', 'slurm', 'pbs'):
            raise SystemExit("%s: scheduler must be 'local', 'slurm' or 'pbs'" % path)

    def scenarioParams(self, solver, scenario):
        """A scenario's parameters for one solver, followed by the common ones."""
        s = self.scenarios[scenario]
        if any(k in solvers.SOLVERS for k in s):
            params = dict(s.get(solver, {}))
        else:
            params = dict(s)
        common = self.commonParams
        if any(k in solvers.SOLVERS for k in common):
            common = common.get(solver, {})
        for k, v in common.items():
            params.pop(k, None)
            params[k] = v
        return solvers.get(solver).normalizeParams(params)


def defaultBatchScript():
    return str(importlib.resources.files('coinbench').joinpath('batch.sh'))


def load(path):
    """The configuration in the Python file at path."""
    path = os.path.abspath(path)
    if not os.path.exists(path):
        raise SystemExit('no such configuration file: %s' % path)
    # A configuration may import a shared base configuration from its own directory
    sys.path.insert(0, os.path.dirname(path))
    spec = importlib.util.spec_from_file_location('coinbenchConfig', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return Config(module, path)
