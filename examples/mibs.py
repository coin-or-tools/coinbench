# MibS: stable/1.3 against the improving-directions branch on two MIBLPLib test sets.
# The same experiment as mibs.toml, as a Python configuration: a helper function builds each
# version. A Python configuration is for one that computes its settings like this.
#   coinbench run examples/mibs.py --dry-run
import os

home = os.path.expanduser('~')
outputDir = os.path.join(home, 'Projects', 'MibS', 'output-example')
testSets = {
    'iblpDen': os.path.join(home, 'DataSets', 'MIBLPLib', 'iblpDen'),
    'interdDen': os.path.join(home, 'DataSets', 'MIBLPLib', 'interdDen'),
}


def mibs(prefix, coin):
    """A MibS build in prefix, run against the COIN-OR libraries in coin."""
    return {'solver': 'mibs', 'exe': os.path.join(prefix, 'bin', 'mibs'),
            'env': {'LD_LIBRARY_PATH': '%s/lib:%s/lib' % (prefix, coin)}}


versions = {
    'stable-1.3': dict(mibs('/opt/mibs-1.3', '/opt/coin-stable'), scenarios=['default']),
    'idirs': mibs('/opt/mibs-idirs', '/opt/coin-stable'),
}
scenarios = {
    'default': {},
    'IDIC-LS': {'MibS_turnOffDefaultCuts': 1, 'MibS_useImprovingDirectionIC': 1,
                'MibS_improvingDirectionType': 1},
    'IDIC-oracle': {'MibS_turnOffDefaultCuts': 1, 'MibS_useImprovingDirectionIC': 1,
                    'MibS_useImprovingDirectionOracle': 1},
}
commonParams = {'mibs': {'Alps_timeLimit': 3600}}
scheduler = 'local'
