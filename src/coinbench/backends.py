"""Running jobs: locally, or by submitting them to SLURM or PBS. Every job runs through the
batch script, so the output has the same "harness:" lines wherever it ran."""

import concurrent.futures
import datetime
import os
import re
import shlex
import signal
import subprocess
import sys

from . import results


def run(config, js, njobs=1, quiet=False):
    """Run or submit the jobs (their directories and parameter files must exist)."""
    if config.scheduler == 'local':
        runLocal(config, js, njobs, quiet)
    elif config.scheduler == 'slurm':
        submit(config, js, submitSlurm)
    else:
        submit(config, js, submitPbs)


def runOne(config, job):
    """Run one job on this machine; kill it after config.wallLimit seconds, if set."""
    with open(job.outfile, 'w') as out, open(job.errfile, 'w') as err:
        p = subprocess.Popen(['bash', config.batchScript] + job.cmd, stdout=out, stderr=err,
                             cwd=job.outdir, start_new_session=True)
        try:
            p.wait(timeout=config.wallLimit)
        except subprocess.TimeoutExpired:
            os.killpg(p.pid, signal.SIGKILL)
            p.wait()
            err.write('coinbench: CANCELLED AT %s DUE TO TIME LIMIT (wallLimit %s s)\n'
                      % (datetime.datetime.now().strftime('%Y-%m-%dT%H:%M:%S'), config.wallLimit))
    return job


def runLocal(config, js, njobs, quiet):
    n = len(js)
    with concurrent.futures.ThreadPoolExecutor(max_workers=njobs) as ex:
        futures = [ex.submit(runOne, config, j) for j in js]
        for k, f in enumerate(concurrent.futures.as_completed(futures), 1):
            j = f.result()
            if quiet:
                continue
            r = results.parseRun(j.outfile, j.errfile)
            print('[%d/%d] %s %s %s/%s: %s, wall %s'
                  % (k, n, j.version, j.scenario, j.testset, j.instance, r['status'],
                     '%.1f' % r['wall'] if r['wall'] is not None else '?'), flush=True)


def submit(config, js, submitter):
    with open(os.path.join(config.outputDir, 'submit.log'), 'a') as log:
        ids = []
        for j in js:
            jobid = submitter(config, j)
            ids.append(jobid)
            log.write('%s %s %s %s %s\n' % (jobid or 'FAILED', j.version, j.scenario, j.testset,
                                             j.instance))
            log.flush()
    ok = [i for i in ids if i]
    print('submitted %d jobs%s' % (len(ok), ' (%s-%s)' % (ok[0], ok[-1]) if ok else ''))
    if len(ok) < len(ids):
        print('%d submissions FAILED; see above' % (len(ids) - len(ok)))


def submitSlurm(config, job):
    cmd = ['sbatch', '--job-name=' + config.testname, '--output=' + job.outfile,
           '--error=' + job.errfile, '--chdir=' + job.outdir] + config.sbatchOptions
    if job.threads > 1:
        cmd.append('--cpus-per-task=%d' % job.threads)
    r = subprocess.run(cmd + [config.batchScript] + job.cmd, capture_output=True, text=True)
    m = re.search(r'Submitted batch job (\d+)', r.stdout)
    if not m:
        sys.stderr.write('sbatch failed for %s: %s%s' % (job.outfile, r.stdout, r.stderr))
        return None
    return m.group(1)


def submitPbs(config, job):
    """Writes a job script next to the output, since PBS flavours differ in how they pass
    arguments to a script, and submits it with qsub."""
    script = os.path.join(job.outdir, job.instance + '.pbs')
    lines = ['#!/bin/bash', '#PBS -N ' + config.testname, '#PBS -o ' + job.outfile,
             '#PBS -e ' + job.errfile]
    if job.threads > 1:
        lines.append('#PBS -l nodes=1:ppn=%d' % job.threads)
    lines += [o for o in config.qsubOptions if o.startswith('#PBS')]
    lines += ['cd ' + shlex.quote(job.outdir),
              'bash %s %s' % (shlex.quote(config.batchScript), ' '.join(map(shlex.quote, job.cmd)))]
    with open(script, 'w') as f:
        f.write('\n'.join(lines) + '\n')
    opts = [o for o in config.qsubOptions if not o.startswith('#PBS')]
    r = subprocess.run(['qsub'] + opts + [script], capture_output=True, text=True)
    if r.returncode != 0 or not r.stdout.strip():
        sys.stderr.write('qsub failed for %s: %s%s' % (job.outfile, r.stdout, r.stderr))
        return None
    return r.stdout.strip().split()[0]
