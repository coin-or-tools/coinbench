"""TOML configurations, and coinbench convert."""

import math
import os
import textwrap

import pytest

from coinbench import cli, config, convert, jobs

from test_jobs import CONFIG, testset  # noqa: F401  (testset is a fixture)

EXAMPLES = os.path.join(os.path.dirname(__file__), '..', 'examples')

TOML = '''
    outputDir = %r
    [testSets]
    S = %r
    [versions.sym]
    solver = "symphony"
    exe = "/x/symphony"
    [versions.cbc]
    solver = "cbc"
    exe = "/x/cbc"
    scenarios = ["default"]
    [versions.mibs]
    solver = "mibs"
    exe = "/x/mibs"
    env = { LD_LIBRARY_PATH = "/x/lib" }
    [scenarios.default]
    [scenarios.nocuts]
    symphony = { generate_cgl_cuts = 0 }
    mibs = { -MibS_turnOffDefaultCuts = 1 }
    [commonParams.symphony]
    time_limit = 60
    [commonParams.cbc]
    -solve = ""
    -sec = 60
    [commonParams.mibs]
    Alps_timeLimit = 60
'''


def write(path, body):
    path.write_text(textwrap.dedent(body))
    return str(path)


def jobList(cfg):
    return [(j.version, j.scenario, j.instance, j.params, j.cmd, j.outfile)
            for j in jobs.jobs(cfg)]


def test_toml_same_as_python(tmp_path, testset):  # noqa: F811
    out = str(tmp_path / 'out')
    py = config.load(write(tmp_path / 'exp.py', CONFIG % (out, str(testset))))
    toml = config.load(write(tmp_path / 'exp.toml', TOML.replace('%r', '"%s"')
                             % (out, str(testset))))
    assert jobList(toml) == jobList(py)
    assert len(jobList(toml)) == 15
    assert toml.asDict() == py.asDict()


def test_toml_paths(tmp_path, monkeypatch):
    # Relative paths are relative to the configuration's directory; ~ is the home directory
    monkeypatch.setenv('HOME', str(tmp_path / 'home'))
    (tmp_path / 'exp').mkdir()
    cfg = config.load(write(tmp_path / 'exp' / 'exp.toml', '''
        outputDir = "out"
        batchScript = "../batch.sh"
        [testSets]
        S = "~/set"
        T = ["a", "~/b"]
        [instanceLists]
        S = "lists/s.txt"
        [versions.v]
        solver = "cbc"
        exe = "~/cbc/bin/cbc"
    '''))
    assert cfg.outputDir == str(tmp_path / 'exp' / 'out')
    assert cfg.batchScript == str(tmp_path / 'batch.sh')
    assert cfg.testSets == {'S': str(tmp_path / 'home' / 'set'),
                            'T': [str(tmp_path / 'exp' / 'a'), str(tmp_path / 'home' / 'b')]}
    assert cfg.instanceLists == {'S': str(tmp_path / 'exp' / 'lists' / 's.txt')}
    assert cfg.versions['v']['exe'] == str(tmp_path / 'home' / 'cbc' / 'bin' / 'cbc')
    assert cfg.testname == 'exp' and cfg.scenarios == {'default': {}}


BASE = '''
    outputDir = "/out"
    [testSets]
    S = "/set"
'''
VERSION = '''
    [versions.v]
    solver = "symphony"
    exe = "/x/symphony"
'''


@pytest.mark.parametrize('body, message', [
    ('commonParam = { time_limit = 60 }\n' + BASE + VERSION, 'did you mean commonParams'),
    ('slurmfile = "/x/batch.slurm"\n' + BASE + VERSION, 'use batchScript'),
    ('pbsfile = "/x/batch.pbs"\n' + BASE + VERSION, 'pbsfile is not a coinbench setting'),
    (BASE + '[versions.stable-1.3]\nsolver = "symphony"\nexe = "/x"\n', 'must be quoted'),
    (BASE + VERSION + '[scenarios.gap-1.5]\ngap_limit = 1.5\n', 'must be quoted'),
    (BASE + VERSION + '[scenarios.s]\nfp_enabled = true\n', 'write fp_enabled as 1 or 0'),
    (BASE + VERSION + '[scenarios.s]\nsymphony = { fp_enabled = 1 }\ngap_limit = 1\n',
     'mixes solver tables'),
    (BASE + '[versions.v]\nsolver = "symphony"\nexec = "/x"\n', 'did you mean exe'),
    (BASE + '[versions.v]\nsolver = "gurobi"\nexe = "/x"\n', "unknown solver 'gurobi'"),
    (BASE + VERSION + 'scenarios = ["fast"]\n', 'unknown scenarios fast'),
    (BASE + '[instanceLists]\nT = "t.txt"\n' + VERSION, 'T is not a test set'),
    ('wallLimit = -1\n' + BASE + VERSION, 'wallLimit must be a positive number'),
    ('scheduler = "lsf"\n' + BASE + VERSION, 'scheduler must be'),
    (BASE, 'versions is not set'),
    (BASE + VERSION + '[scenarios.s\n', 'exp.toml'),          # a syntax error
])
def test_toml_errors(tmp_path, body, message):
    with pytest.raises(SystemExit) as e:
        config.load(write(tmp_path / 'exp.toml', body))
    assert message in str(e.value)


def test_not_a_configuration(tmp_path):
    with pytest.raises(SystemExit, match='a .toml or a .py file'):
        config.load(write(tmp_path / 'exp.yaml', 'x: 1\n'))


def test_python_near_miss_warning(tmp_path, testset, capsys):  # noqa: F811
    config.load(write(tmp_path / 'exp.py', '''
        outputDir = '/out'
        testSets = {'S': %r}
        versions = {'v': {'solver': 'cbc', 'exe': '/x/cbc'}}
        commonParam = {'-sec': 60}
        home = '/home/user'
    ''' % str(testset)))
    err = capsys.readouterr().err
    assert 'commonParam is not a setting (did you mean commonParams?)' in err
    assert 'home' not in err


def test_values_round_trip():
    values = {'s': 'a "quoted" back\\slash\ttab\nnewline \x7f é', 'i': -3, 'f': 1e-06,
              'big': 1e+20, 'inf': math.inf, 'b': True, 'l': ['x', 1, 2.5], 'e': {},
              't': {'-sec': 60, 'with space': 'x', 'stable-1.3': 'y'}}
    text = '\n'.join('%s = %s' % (convert.key(k), convert.value(v)) for k, v in values.items())
    assert config.tomllib.loads(text) == values


PYCONFIG = '''\
"""Batch 12: a test of the converter.

Second paragraph."""
# A comment after the docstring.

import os

here = os.path.dirname(os.path.abspath(__file__))
home = os.path.expanduser('~')


def build(name):
    return {'solver': 'symphony', 'exe': os.path.join(home, 'builds', name, 'bin', 'symphony')}


# Where the results go
outputDir = os.path.join(here, 'output')
slurmfile = os.path.join(here, 'batch.slurm')
pbsfile = '/x/batch.pbs'
testSets = {'S': %r}
# an empty list, so this comment has nowhere to go
instanceLists = {}
versions = {'a': build('a'), 'b.1': dict(build('b'), scenarios=['default'])}
scenarios = {'default': {}}
for gap in (1, 2.5):
    scenarios['gap%%s' %% gap] = {'gap_limit': gap}   # a computed scenario

# One hour,
# one thread
commonParams = {'symphony': {'time_limit': 3600, 'max_active_nodes': 1}}
scheduler = 'slurm'
'''


def test_convert(tmp_path, testset, monkeypatch, capsys):  # noqa: F811
    monkeypatch.setenv('HOME', str(tmp_path))
    d = tmp_path / 'exp'
    d.mkdir()
    py = write(d / 'b12.py', PYCONFIG % str(testset))
    cli.main(['convert', py])
    text = (d / 'b12.toml').read_text()
    assert text.startswith('# Batch 12: a test of the converter.\n#\n# Second paragraph.\n'
                           '# A comment after the docstring.\n'
                           '# Converted from b12.py by coinbench convert.\n')
    assert 'outputDir = "output"' in text                   # in the TOML file's directory
    assert 'batchScript = "batch.slurm"' in text
    assert 'exe = "~/builds/a/bin/symphony"' in text        # in the home directory
    assert 'S = "~/set"' in text
    assert '[versions."b.1"]' in text
    assert '[scenarios.gap2.5]' not in text and '[scenarios."gap2.5"]\ngap_limit = 2.5' in text
    assert '# One hour,\n# one thread\n\n[commonParams.symphony]' in text
    assert '# Where the results go\noutputDir' in text
    assert 'testname' not in text and 'pbsfile' not in text
    out = capsys.readouterr()
    assert 'wrote' in out.out
    # the comment above the empty instanceLists, and the one in the loop
    assert 'comments not carried over, on lines 21, 26' in out.err

    toml = config.load(str(d / 'b12.toml'))
    assert toml.asDict() == config.load(py).asDict()
    assert jobList(toml) == jobList(config.load(py))

    with pytest.raises(SystemExit, match='exists; use --force'):
        cli.main(['convert', py])
    cli.main(['convert', py, '--force'])
    cli.main(['convert', py, '-o', '-'])
    out = capsys.readouterr().out
    assert 'testname = "b12"' in out                        # standard output: no file name
    assert 'outputDir = "~/exp/output"' in out


def test_convert_cbc_harness(tmp_path, testset, capsys):  # noqa: F811
    py = write(tmp_path / 'cbc.py', '''
        solver = 'cbc'
        # the batch script
        pbsfile = '/x/batch.pbs'
        testSets = {'S': %r}
        versions = {'2.10': '/x/cbc-2.10', 'master': '/x/cbc'}
        outputDir = %r
        scenarios = {}
        commonParams = {'-timeMode': 'elapsed', '-sec': '3600', '-solve': ''}
        scenarios['default'] = {}
        scenarios['aggregate5'] = {'-aggregate': '5'}
    ''' % (str(testset), str(tmp_path / 'out')))
    cli.main(['convert', py])
    text = (tmp_path / 'cbc.toml').read_text()
    assert '[versions."2.10"]\nsolver = "cbc"' in text
    assert '[commonParams]\n-timeMode = "elapsed"\n-sec = "3600"\n-solve = ""' in text
    assert 'comments not carried over, on line 3' in capsys.readouterr().err
    assert jobList(config.load(str(tmp_path / 'cbc.toml'))) == jobList(config.load(py))


def test_convert_needs_python(tmp_path):
    with pytest.raises(SystemExit, match='Python configuration'):
        cli.main(['convert', write(tmp_path / 'exp.toml', BASE + VERSION)])


def test_examples():
    toml = config.load(os.path.join(EXAMPLES, 'mibs.toml')).asDict()
    py = config.load(os.path.join(EXAMPLES, 'mibs.py')).asDict()
    assert toml.pop('testname') == py.pop('testname') == 'mibs'
    assert toml == py
    cfg = config.load(os.path.join(EXAMPLES, 'symphony_cbc.toml'))
    assert cfg.scenarioParams('cbc', 'nocuts') == {'-cuts': 'off', '-timeMode': 'elapsed',
                                                   '-sec': 3600, '-solve': ''}
    assert cfg.scenarioParams('symphony', 'nocuts') == {'generate_cgl_cuts': 0,
                                                        'time_limit': 3600, 'max_active_nodes': 1}
