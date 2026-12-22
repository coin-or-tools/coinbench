# SYMPHONY and Cbc on MIPLIB 2017 under SLURM, interleaved so both run under the same load.
#   coinbench run examples/symphony_cbc.py --dry-run
import os

home = os.path.expanduser('~')
outputDir = os.path.join(home, 'Projects', 'SYMPHONY', 'output-example')
testSets = {'MIPLIB2017': os.path.join(home, 'DataSets', 'miplib2017')}
# instanceLists = {'MIPLIB2017': 'benchmark.txt'}
versions = {
    'symphony-master': {'solver': 'symphony',
                        'exe': os.path.join(home, 'Projects', 'symphony-master', 'bin', 'symphony')},
    'cbc-master': {'solver': 'cbc',
                   'exe': os.path.join(home, 'Projects', 'cbc-master', 'bin', 'cbc')},
}
scenarios = {
    'default': {},
    'nocuts': {'symphony': {'generate_cgl_cuts': 0}, 'cbc': {'-cuts': 'off'}},
}
# SYMPHONY: time_limit is wall-clock time from the start of the solve; max_active_nodes 1 runs
# one thread. Cbc: '-solve' is moved to the end automatically.
commonParams = {
    'symphony': {'time_limit': 3600, 'max_active_nodes': 1},
    'cbc': {'-timeMode': 'elapsed', '-sec': 3600, '-solve': ''},
}
scheduler = 'slurm'
testname = 'sym-cbc'
sbatchOptions = ['--time=01:15:00', '--mem=11G']
