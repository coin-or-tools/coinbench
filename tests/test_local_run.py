"""Local runs through the batch script, with a stand-in solver that prints a saved output."""

import os
import stat
import textwrap

from coinbench import backends, config, jobs, results

DATA = os.path.join(os.path.dirname(__file__), 'data')


def fakeSolver(tmp_path, body):
    exe = tmp_path / 'fake-symphony'
    exe.write_text('#!/bin/bash\n' + body)
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    return str(exe)


def setup(tmp_path, body, extra=''):
    d = tmp_path / 'set'
    d.mkdir()
    (d / 'p1.mps').write_text('')
    exe = fakeSolver(tmp_path, body)
    p = tmp_path / 'exp.py'
    p.write_text(textwrap.dedent('''
        outputDir = %r
        testSets = {'S': %r}
        versions = {'v': {'solver': 'symphony', 'exe': %r, 'env': {'FAKE_VAR': '1'}}}
        commonParams = {'symphony': {'time_limit': 3600}}
    ''' % (str(tmp_path / 'out'), str(d), exe)) + extra)
    cfg = config.load(str(p))
    js = jobs.jobs(cfg)
    jobs.writeParamFiles(js)
    return cfg, js


def test_local_run(tmp_path):
    saved = os.path.join(DATA, 'symphony_opt.out')
    # the saved output has harness lines of its own; print only the solver's part
    cfg, js = setup(tmp_path, 'grep -v "^harness:" %s\n[ "$FAKE_VAR" = 1 ] || exit 3\n' % saved)
    backends.run(cfg, js, njobs=2, quiet=True)
    r = results.parseRun(js[0].outfile, js[0].errfile)
    assert r['status'] == 'OPT' and r['exit'] == 0
    text = open(js[0].outfile).read()
    assert 'harness: param time_limit 3600' in text
    assert 'harness: env FAKE_VAR=1' in text
    assert r['build'] != 'None' and r['timelimit'] == 3600


def test_local_wall_limit(tmp_path):
    cfg, js = setup(tmp_path, 'echo "==  Welcome to the SYMPHONY MILP Solver"\nsleep 30\n',
                    'wallLimit = 1\n')
    backends.run(cfg, js, quiet=True)
    r = results.parseRun(js[0].outfile, js[0].errfile)
    assert r['status'] == 'WALL'
