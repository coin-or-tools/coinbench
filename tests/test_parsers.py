"""The output parsers, on real outputs (paths and host names replaced, long node logs cut)."""

import os

import pytest

from coinbench import results
from coinbench.solvers.mibs import boundFromGap

DATA = os.path.join(os.path.dirname(__file__), 'data')

# file: (solver, status, obj, bound, nodes, timelimit, exit)
EXPECTED = {
    'symphony_opt.out': ('symphony', 'OPT', 12159.492836, 12159.492836, 73, 3600, 0),
    'symphony_time.out': ('symphony', 'TIME', None, 10636787.677376123, 1, 3600, 0),
    'symphony_inf.out': ('symphony', 'INF', None, 0.0, 1, 3600, 0),
    'cbc_master_opt.out': ('cbc', 'OPT', 112.00152, 112.002, 0, 3600, None),
    'cbc_master_time.out': ('cbc', 'TIME', None, 0.0, 0, 3600, None),
    'cbc_210_time.out': ('cbc', 'TIME', None, 33283.842, 218, 3600, None),
    'mibs_opt.out': ('mibs', 'OPT', -388.0, -388.0, 42, 20, 0),
    'mibs_time.out': ('mibs', 'TIME', -339.0, -486.31546509961305, 583, 20, 0),
    'mibs_nosol.out': ('mibs', 'TIME', None, None, 1968, None, None),
    'mibs_inf.out': ('mibs', 'INF', None, None, 5, None, None),
    'mibs_error.out': ('mibs', 'ERROR', None, None, -1, None, None),
}


def approx(x):
    return None if x is None else pytest.approx(x)


@pytest.mark.parametrize('name', sorted(EXPECTED))
def test_common_fields(name):
    solver, status, obj, bound, nodes, tl, exitCode = EXPECTED[name]
    r = results.parseRun(os.path.join(DATA, name))
    assert r['solver'] == solver
    assert r['status'] == status
    assert r['obj'] == approx(obj)
    assert r['bound'] == approx(bound)
    assert r['nodes'] == nodes
    assert r['timelimit'] == approx(tl)
    assert r['exit'] == exitCode


def test_time_conventions():
    # stopped on time: times are the limit; failures: the penalty; solved: the solver's own
    assert results.parseRun(os.path.join(DATA, 'symphony_time.out'))['wall'] == 3600
    assert results.parseRun(os.path.join(DATA, 'mibs_error.out'))['wall'] == results.PENALTY
    r = results.parseRun(os.path.join(DATA, 'symphony_opt.out'))
    assert r['wall'] == pytest.approx(73.795) and r['cpu'] == pytest.approx(72.899)


def test_harness_lines():
    r = results.parseRun(os.path.join(DATA, 'mibs_opt.out'))
    assert r['build'] == '5e04d1c35cb43fce'
    assert r['host'] == 'laptop'
    assert r['elapsed'] == pytest.approx(0.23)
    h = results.readHarness(open(os.path.join(DATA, 'mibs_opt.out')).read())
    assert h['params'] == {'Alps_timeLimit': '20'}
    assert h['env']['LD_LIBRARY_PATH'].startswith('/opt/build/idirs-dist/lib')


def test_symphony_version_without_harness():
    # outputs without harness lines fall back to the version line for the build
    assert results.parseRun(os.path.join(DATA, 'cbc_210_time.out'))['build'] == \
        '2.10, built Oct 30 2026'


def test_mibs_statistics():
    r = results.parseRun(os.path.join(DATA, 'mibs_opt.out'))
    assert r['rootbound'] == pytest.approx(-414.514)
    assert r['vf_solved'] == 10 and r['ub_solved'] == 0
    assert r['vf_time'] == pytest.approx(0.110344)
    assert r['cuts_mibs'] > 0 and 'cuttime_gomory' in r
    assert r['idic_linking_int'] >= 0 and 'isic_fractional_fail' in r
    assert r['hypercube_intersection_cuts'] == 0
    assert r['id_milp_calls'] >= r['id_milp_success'] >= 0
    assert r['ll_vars'] == 10 and r['ul_vars'] == 5
    assert r['searches'] == 1


def test_mibs_error_note():
    r = results.parseRun(os.path.join(DATA, 'mibs_error.out'))
    assert 'invalid intersection cut' in r['note']
    assert r['rootbound'] == pytest.approx(340.265)


def test_mibs_bound_from_gap():
    r = results.parseRun(os.path.join(DATA, 'mibs_time.out'))
    assert r['bound_from_gap'] and r['solver_gap'] == pytest.approx(30.23)
    lb = r['bound']
    assert 100 * (r['obj'] - lb) / (abs(lb) + 1) == pytest.approx(30.23)


@pytest.mark.parametrize('ub,lb', [(-339.0, -486.3), (2379.0, 1435.02), (5.0, 3.0), (0.5, -2.0),
                                   (0.0, -10.0), (0.9, -3.0)])
def test_bound_from_gap_inverts_blis(ub, lb):
    gap = 100 * (ub - lb) / (abs(lb) + 1)
    assert boundFromGap(ub, gap) == pytest.approx(lb)


def test_bound_from_gap_ambiguous():
    # ub 5: lb -2 and lb 0.8 both give a gap of 233.33%
    assert boundFromGap(5.0, 100 * 7 / 3) is None
    assert boundFromGap(1.0, 100.0) is None


def test_err_file_status(tmp_path):
    out = tmp_path / 'x.out'
    out.write_text('harness: exe /bin/symphony sha256 abc\n==  Welcome to the SYMPHONY MILP Solver\n')
    err = tmp_path / 'x.err'
    err.write_text('slurmstepd: error: Detected 1 oom_kill event in StepId=1.batch\n')
    assert results.parseRun(str(out), str(err))['status'] == 'MEM'
    err.write_text('slurmstepd: *** JOB 7 CANCELLED AT 2026-01-01T00:00:00 DUE TO TIME LIMIT ***\n')
    assert results.parseRun(str(out), str(err))['status'] == 'WALL'


def test_signal_exit(tmp_path):
    out = tmp_path / 'x.out'
    out.write_text('==  Welcome to the SYMPHONY MILP Solver\nharness: exit 139 elapsed 1.5\n')
    r = results.parseRun(str(out))
    assert r['status'] == 'ABORT' and 'signal 11' in r['note']
