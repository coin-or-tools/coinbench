"""Configurations, instances and jobs."""

import os
import textwrap

import pytest

from coinbench import config, instances, jobs


def writeConfig(tmp_path, body):
    p = tmp_path / 'exp.py'
    p.write_text(textwrap.dedent(body))
    return config.load(str(p))


@pytest.fixture
def testset(tmp_path):
    d = tmp_path / 'set'
    d.mkdir()
    for f in ('b.mps', 'b.aux', 'a.mps.gz', 'a.mps', 'c.lp', 'notes.txt'):
        (d / f).write_text('')
    return d


def test_instances(testset):
    found = instances.find({'S': str(testset)})
    assert [i.name for i in found] == ['a', 'b', 'c']
    assert found[0].path.endswith('a.mps')          # the uncompressed form is preferred
    assert found[1].aux.endswith('b.aux') and found[0].aux is None


def test_instance_list(testset, tmp_path):
    lst = tmp_path / 'list.txt'
    lst.write_text('c  # a comment\n\nb\n')
    assert [i.name for i in instances.find({'S': str(testset)}, {'S': str(lst)})] == ['c', 'b']
    lst.write_text('zz\n')
    with pytest.raises(SystemExit):
        instances.find({'S': str(testset)}, {'S': str(lst)})


CONFIG = '''
    outputDir = %r
    testSets = {'S': %r}
    versions = {
        'sym': {'solver': 'symphony', 'exe': '/x/symphony'},
        'cbc': {'solver': 'cbc', 'exe': '/x/cbc', 'scenarios': ['default']},
        'mibs': {'solver': 'mibs', 'exe': '/x/mibs', 'env': {'LD_LIBRARY_PATH': '/x/lib'}},
    }
    scenarios = {
        'default': {},
        'nocuts': {'symphony': {'generate_cgl_cuts': 0}, 'mibs': {'-MibS_turnOffDefaultCuts': 1}},
    }
    commonParams = {
        'symphony': {'time_limit': 60},
        'cbc': {'-solve': '', '-sec': 60},
        'mibs': {'Alps_timeLimit': 60},
    }
'''


def test_jobs(tmp_path, testset):
    out = tmp_path / 'out'
    cfg = writeConfig(tmp_path, CONFIG % (str(out), str(testset)))
    js = jobs.jobs(cfg)
    # 3 instances x (sym 2 scenarios + cbc 1 + mibs 2)
    assert len(js) == 15
    # interleaved: the versions of one instance and scenario one after another
    assert [(j.instance, j.scenario, j.version) for j in js[:5]] == [
        ('a', 'default', 'sym'), ('a', 'default', 'cbc'), ('a', 'default', 'mibs'),
        ('a', 'nocuts', 'sym'), ('a', 'nocuts', 'mibs')]
    sym, cbc, mibs = js[0], js[1], js[2]
    assert sym.cmd == ['/x/symphony', '-F', str(testset / 'a.mps'), '-f',
                       str(out / 'sym' / 'default' / 'params.txt')]
    assert cbc.cmd == ['/x/cbc', str(testset / 'a.mps'), '-sec', '60', '-solve']
    assert mibs.cmd[:2] == ['LD_LIBRARY_PATH=/x/lib', '/x/mibs']
    assert mibs.outfile == str(out / 'mibs' / 'default' / 'S' / 'a.out')
    b = [j for j in js if j.instance == 'b' and j.version == 'mibs'][0]
    assert b.cmd[-2:] == ['-MibS_auxiliaryInfoFile', str(testset / 'b.aux')]
    c = [j for j in js if j.instance == 'c' and j.version == 'sym'][0]
    assert c.cmd[1] == '-L'
    nocuts = [j for j in js if j.version == 'mibs' and j.scenario == 'nocuts'][0]
    assert nocuts.params == {'MibS_turnOffDefaultCuts': 1, 'Alps_timeLimit': 60}

    jobs.writeParamFiles(js)
    assert (out / 'sym' / 'nocuts' / 'params.txt').read_text() == \
        'generate_cgl_cuts 0\ntime_limit 60\n'
    # a run with output is skipped
    (out / 'sym' / 'default' / 'S' / 'a.out').write_text('x')
    assert len(jobs.jobs(cfg)) == 14


def test_param_file_conflict(tmp_path, testset):
    out = tmp_path / 'out'
    cfg = writeConfig(tmp_path, CONFIG % (str(out), str(testset)))
    jobs.writeParamFiles(jobs.jobs(cfg))
    (out / 'sym' / 'default' / 'params.txt').write_text('time_limit 30\n')
    with pytest.raises(SystemExit):
        jobs.writeParamFiles(jobs.jobs(cfg))


def test_not_interleaved_and_flat_scenarios(tmp_path, testset):
    cfg = writeConfig(tmp_path, '''
        outputDir = %r
        testSets = {'S': %r}
        solver = 'symphony'
        versions = {'v1': '/x/s1', 'v2': '/x/s2'}
        scenarios = {'gap': {'gap_limit': 1}}
        interleave = False
    ''' % (str(tmp_path / 'out'), str(testset)))
    js = jobs.jobs(cfg)
    assert [j.version for j in js] == ['v1'] * 3 + ['v2'] * 3
    assert js[0].params == {'gap_limit': 1}


def test_bad_config(tmp_path, testset):
    with pytest.raises(SystemExit):
        writeConfig(tmp_path, "outputDir = '/tmp/x'\ntestSets = {}\nversions = {'v': '/x'}\n")
    with pytest.raises(SystemExit):
        writeConfig(tmp_path, "outputDir = '/tmp/x'\ntestSets = {}\n"
                              "versions = {'v': {'solver': 'gurobi', 'exe': '/x'}}\n")


def test_default_batch_script():
    assert os.path.exists(config.defaultBatchScript())


def test_cbc_harness_config(tmp_path, testset):
    # a configuration of the Cbc harness, plus solver = 'cbc'
    cfg = writeConfig(tmp_path, '''
        solver = 'cbc'
        slurmfile = '/x/batch.slurm'
        testSets = {'S': %r}
        versions = {'master': '/x/cbc'}
        outputDir = %r
        scenarios = {}
        commonParams = {'-timeMode': 'elapsed', '-sec': '3600', '-solve': ''}
        scenarios['aggregate5'] = {'-aggregate': '5'}
    ''' % (str(testset), str(tmp_path / 'out')))
    j = jobs.jobs(cfg)[0]
    assert j.cmd[2:] == ['-aggregate', '5', '-timeMode', 'elapsed', '-sec', '3600', '-solve']
    assert cfg.batchScript == '/x/batch.slurm'
