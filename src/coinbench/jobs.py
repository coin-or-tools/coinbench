"""The runs of an experiment."""

import dataclasses
import os

from . import instances, solvers


@dataclasses.dataclass
class Job:
    version: str
    scenario: str
    testset: str
    instance: str
    solver: str
    params: dict
    paramfile: str      # None if the parameters are on the command line
    cmd: list           # [VAR=value ...] executable arguments... (as batch.sh takes it)
    outdir: str
    outfile: str
    errfile: str
    threads: int


def jobs(config, rerun=None):
    """A Job for every run that has no output file yet, or for which rerun(outfile) is true,
    by instance (then scenario, then version) if config.interleave is set, else by version."""
    out = []
    for inst in instances.find(config.testSets, config.instanceLists):
        for s in config.scenarios:
            for v, spec in config.versions.items():
                if 'scenarios' in spec and s not in spec['scenarios']:
                    continue
                solver = solvers.get(spec['solver'])
                params = config.scenarioParams(solver.name, s)
                outdir = os.path.join(config.outputDir, v, s, inst.testset)
                outfile = os.path.join(outdir, inst.name + '.out')
                if os.path.exists(outfile) and not (rerun and rerun(outfile)):
                    continue
                paramfile = (os.path.join(config.outputDir, v, s, 'params.txt')
                             if solver.paramFlag else None)
                env = ['%s=%s' % kv for kv in spec.get('env', {}).items()]
                cmd = env + solver.command(os.path.expanduser(spec['exe']), inst, params,
                                           paramfile)
                out.append(Job(v, s, inst.testset, inst.name, solver.name, params, paramfile,
                               cmd, outdir, outfile, os.path.join(outdir, inst.name + '.err'),
                               solver.threads(params)))
    if not config.interleave:
        order = {v: i for i, v in enumerate(config.versions)}
        out.sort(key=lambda j: order[j.version])
    return out


def writeParamFiles(js):
    """Create the output directories and write each version and scenario's parameter file.
    Refuses to change a parameter file that exists with different contents, so a scenario's
    outputs always come from the parameters in its file."""
    done = set()
    for j in js:
        os.makedirs(j.outdir, exist_ok=True)
        if j.paramfile is None or j.paramfile in done:
            continue
        done.add(j.paramfile)
        text = solvers.get(j.solver).paramFileText(j.params)
        if os.path.exists(j.paramfile):
            with open(j.paramfile) as f:
                if f.read() != text:
                    raise SystemExit('%s exists with different parameters; use a new scenario '
                                     'name or output directory' % j.paramfile)
            continue
        with open(j.paramfile, 'w') as f:
            f.write(text)
