"""Experiment configurations.

A configuration is a TOML file (exp.toml) or a Python file (exp.py) that sets these names; only
outputDir, testSets and versions are required:

  outputDir      output root: results go to outputDir/version/scenario/testset/instance.out
                 (and .err); parameter files to outputDir/version/scenario/params.txt
  testSets       test set name -> directory of instances (.mps, .mps.gz, .lp, ...), or a list
                 of directories
  instanceLists  test set name -> file listing the instances to run, one per line ('#'
                 comments); default: every instance in the directory
  versions       label -> {solver: 'cbc' | 'symphony' | 'mibs',
                           exe: path to the binary,
                           env: {VAR: value} set for the run (e.g. LD_LIBRARY_PATH),
                           scenarios: [the scenarios to run this version in; default all]}
                 or label -> path, with the solver given by solver (below)
  solver         default solver for versions that do not give one
  scenarios      scenario name -> {solver: {param: value}}, or {param: value} for every
                 solver; default {default: {}}
  commonParams   solver -> {param: value}, or {param: value} for every solver, added to every
                 scenario after its own parameters
  interleave     run the versions of each instance one after another, so that they run under
                 the same load (default true); false runs all of one version first
  scheduler      'local' (default), 'slurm' or 'pbs'
  testname       the job name for the scheduler (default: the configuration file's name)
  batchScript    the batch script (default: the batch.sh that comes with coinbench)
  sbatchOptions  extra sbatch options for every job (SLURM)
  qsubOptions    extra qsub options, or '#PBS ...' lines, for every job (PBS)
  wallLimit      local runs only: kill a run after this many seconds (default: none)

Parameters are given as the solver takes them: Cbc's with their leading '-' ('-sec': 3600;
'-solve': '' is a flag, and is always moved to the end), SYMPHONY's and MibS's as in a
parameter file ('time_limit': 3600, 'Alps_timeLimit': 3600). Values are strings or numbers;
write a switch as 1 or 0, since true and false mean nothing to the solvers.

TOML: relative paths are relative to the configuration file's directory, and a leading ~ is
expanded. A name with a dot in it must be quoted ([versions."stable-1.3"]). An unknown setting
is an error.

Python: coinbench runs the file and reads the names above from it, so a configuration can
compute its settings (a helper function, a loop over parameter values, a shared base
configuration it imports from its own directory). Relative paths are relative to the current
directory. coinbench convert writes the TOML version of a Python configuration.

Configurations of the SYMPHONY harness (SYMPHONY/scripts-slurm) work unchanged; those of the
Cbc harness (Cbc/scripts-slurm) need solver = 'cbc'. In Python configurations slurmfile is
accepted for batchScript, and pbsfile is ignored.
"""

import difflib
import importlib.resources
import importlib.util
import os
import sys
import types

try:
    import tomllib
except ModuleNotFoundError:     # Python 3.10
    import tomli as tomllib

from . import solvers

SETTINGS = ('outputDir', 'testSets', 'instanceLists', 'versions', 'solver', 'scenarios',
            'commonParams', 'interleave', 'scheduler', 'testname', 'batchScript',
            'sbatchOptions', 'qsubOptions', 'wallLimit')
# Settings of the old harnesses, accepted in Python configurations only
LEGACY = {'slurmfile': 'batchScript', 'pbsfile': None}
VERSION_KEYS = ('solver', 'exe', 'env', 'scenarios')
SCHEDULERS = ('local', 'slurm', 'pbs')
QUOTE = 'a name with a dot in it must be quoted, as in [versions."stable-1.3"]'


def suggest(name, choices):
    close = difflib.get_close_matches(name, choices, n=1)
    return ' (did you mean %s?)' % close[0] if close else ''


class Config:
    def __init__(self, settings, path, base=None, strict=False):
        """settings: name -> value, as read from the file at path. Relative paths are relative
        to base (default: the current directory). strict: an unknown setting is an error."""
        self.path = path
        self.base = base or os.getcwd()
        s = dict(settings)
        if strict:
            for name in s:
                if name in LEGACY:
                    self.fail('%s is not a coinbench setting%s' % (
                        name, '; use %s' % LEGACY[name] if LEGACY[name] else ''))
                if name not in SETTINGS:
                    self.fail('unknown setting %s%s' % (name, suggest(name, SETTINGS)))
        for name in ('outputDir', 'testSets', 'versions'):
            if s.get(name) is None:
                self.fail('%s is not set' % name)

        self.outputDir = self.resolve(s['outputDir'], 'outputDir')
        self.testSets = {}
        for t, d in self.table(s['testSets'], 'testSets').items():
            if isinstance(d, str):
                self.testSets[t] = self.resolve(d, 'test set %s' % t)
            elif (isinstance(d, (list, tuple)) and d
                  and all(isinstance(x, str) for x in d)):
                self.testSets[t] = [self.resolve(x, 'test set %s' % t) for x in d]
            else:
                self.fail('test set %s must be a directory or a list of directories%s'
                          % (t, '; ' + QUOTE if isinstance(d, dict) else ''))
        self.instanceLists = {}
        for t, f in self.table(s.get('instanceLists') or {}, 'instanceLists').items():
            if t not in self.testSets:
                self.fail('instanceLists: %s is not a test set%s' % (t, suggest(t, self.testSets)))
            self.instanceLists[t] = self.resolve(f, 'instanceLists: %s' % t)

        self.scenarios = {n: self.params(p, 'scenario %s' % n) for n, p in
                          self.table(s.get('scenarios') or {'default': {}}, 'scenarios').items()}
        self.commonParams = self.params(s.get('commonParams') or {}, 'commonParams')

        default = s.get('solver')
        if default is not None:
            solvers.get(default)
        versions = self.table(s['versions'], 'versions')
        if not versions:
            self.fail('versions is empty')
        self.versions = {}
        for v, spec in versions.items():
            self.versions[v] = self.version(v, spec, default)

        interleave = s.get('interleave', True)
        if not isinstance(interleave, (bool, int)):
            self.fail('interleave must be true or false')
        self.interleave = bool(interleave)
        self.scheduler = s.get('scheduler', 'local')
        if self.scheduler not in SCHEDULERS:
            self.fail("scheduler must be 'local', 'slurm' or 'pbs'")
        self.testname = s.get('testname', os.path.splitext(os.path.basename(path))[0])
        if not isinstance(self.testname, str):
            self.fail('testname must be a string')
        batch = s.get('batchScript') or s.get('slurmfile')
        self.batchScript = self.resolve(batch, 'batchScript') if batch else defaultBatchScript()
        self.sbatchOptions = self.strings(s.get('sbatchOptions', []), 'sbatchOptions')
        self.qsubOptions = self.strings(s.get('qsubOptions', []), 'qsubOptions')
        self.wallLimit = s.get('wallLimit')
        if self.wallLimit is not None and (isinstance(self.wallLimit, bool) or not
                                           isinstance(self.wallLimit, (int, float))
                                           or self.wallLimit <= 0):
            self.fail('wallLimit must be a positive number of seconds')

    def fail(self, msg):
        raise SystemExit('%s: %s' % (self.path, msg))

    def resolve(self, p, what):
        if not isinstance(p, str) or not p:
            self.fail('%s must be a path' % what)
        return os.path.normpath(os.path.join(self.base, os.path.expanduser(p)))

    def table(self, value, what):
        if not isinstance(value, dict):
            self.fail('%s must be a table' % what)
        return dict(value)

    def strings(self, value, what):
        if not isinstance(value, (list, tuple)) or not all(isinstance(x, str) for x in value):
            self.fail('%s must be a list of strings' % what)
        return list(value)

    def params(self, value, what):
        """{param: value}, or {solver: {param: value}}."""
        value = self.table(value, what)
        bySolver = [k for k in value if k in solvers.SOLVERS]
        if not bySolver:
            return self.flatParams(value, what)
        other = [k for k in value if k not in solvers.SOLVERS]
        if other:
            self.fail('%s mixes solver tables (%s) with other names (%s)'
                      % (what, ', '.join(bySolver), ', '.join(other)))
        return {k: self.flatParams(v, '%s, %s' % (what, k)) for k, v in value.items()}

    def flatParams(self, value, what):
        value = self.table(value, what)
        for k, v in value.items():
            if isinstance(v, bool):
                self.fail('%s: write %s as 1 or 0, not %s' % (what, k, v))
            if isinstance(v, dict):
                self.fail('%s: %s is a table, not a parameter value (solvers: %s; or %s)'
                          % (what, k, ', '.join(solvers.SOLVERS), QUOTE))
            if not isinstance(v, (str, int, float)):
                self.fail('%s: %s must be a string or a number' % (what, k))
        return value

    def version(self, v, spec, default):
        what = 'version %s' % v
        if isinstance(spec, str):
            if default is None:
                self.fail('%s is a path, but solver is not set' % what)
            spec = {'exe': spec}
        spec = self.table(spec, what)
        for k in spec:
            if k not in VERSION_KEYS:
                self.fail('%s: unknown key %s%s' % (
                    what, k, '; ' + QUOTE if isinstance(spec[k], dict)
                    else suggest(k, VERSION_KEYS)))
        spec.setdefault('solver', default)
        if spec['solver'] is None:
            self.fail('%s has no solver' % what)
        solvers.get(spec['solver'])
        if 'exe' not in spec:
            self.fail("%s has no exe" % what)
        spec['exe'] = self.resolve(spec['exe'], '%s: exe' % what)
        if 'env' in spec:
            env = self.table(spec['env'], '%s: env' % what)
            for k, val in env.items():
                if isinstance(val, bool) or not isinstance(val, (str, int, float)):
                    self.fail('%s: env %s must be a string' % (what, k))
            spec['env'] = {k: str(val) for k, val in env.items()}
        if 'scenarios' in spec:
            spec['scenarios'] = self.strings(spec['scenarios'], '%s: scenarios' % what)
            unknown = [x for x in spec['scenarios'] if x not in self.scenarios]
            if unknown:
                self.fail('%s: unknown scenarios %s' % (what, ', '.join(unknown)))
        return {k: spec[k] for k in VERSION_KEYS if k in spec}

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

    def asDict(self):
        """The settings, with every version complete and every path absolute."""
        return {'outputDir': self.outputDir, 'scheduler': self.scheduler,
                'testname': self.testname, 'interleave': self.interleave,
                'batchScript': self.batchScript, 'sbatchOptions': self.sbatchOptions,
                'qsubOptions': self.qsubOptions, 'wallLimit': self.wallLimit,
                'testSets': self.testSets, 'instanceLists': self.instanceLists,
                'versions': self.versions, 'scenarios': self.scenarios,
                'commonParams': self.commonParams}


def defaultBatchScript():
    return str(importlib.resources.files('coinbench').joinpath('batch.sh'))


def load(path):
    """The configuration in the TOML or Python file at path."""
    path = os.path.abspath(path)
    if not os.path.exists(path):
        raise SystemExit('no such configuration file: %s' % path)
    if path.endswith('.toml'):
        return loadToml(path)
    if path.endswith('.py'):
        return loadPython(path)
    raise SystemExit('%s: a configuration is a .toml or a .py file' % path)


def loadToml(path):
    with open(path, 'rb') as f:
        try:
            settings = tomllib.load(f)
        except tomllib.TOMLDecodeError as e:
            raise SystemExit('%s: %s' % (path, e))
    return Config(settings, path, base=os.path.dirname(path), strict=True)


def loadPython(path):
    # A configuration may import a shared base configuration from its own directory
    sys.path.insert(0, os.path.dirname(path))
    spec = importlib.util.spec_from_file_location('coinbenchConfig', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    names = vars(module)
    # Any other name may be a helper, so only names close to a setting are reported
    for n, v in names.items():
        if (n.startswith('_') or n in SETTINGS or n in LEGACY
                or isinstance(v, (types.ModuleType, types.FunctionType, type))):
            continue
        close = difflib.get_close_matches(n, SETTINGS, n=1, cutoff=0.8)
        if close:
            print('%s: warning: %s is not a setting (did you mean %s?)' % (path, n, close[0]),
                  file=sys.stderr)
    settings = {n: names[n] for n in SETTINGS + ('slurmfile',) if n in names}
    return Config(settings, path)
