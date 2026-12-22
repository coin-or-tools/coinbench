# coinbench

One harness for computational experiments with COIN-OR solvers: Cbc, SYMPHONY and MibS, and
any other solver with a plugin. It runs an experiment locally or on a SLURM or PBS cluster,
parses the output into one table, checks the answers, and compares runs.

It replaces the separate script sets in MibS (`scripts/analyze`), Cbc (`scripts`,
`scripts-slurm`) and SYMPHONY (`scripts-slurm`), which all descend from the MibS scripts. The
runner, the batch script and the analysis come from SYMPHONY's harness; the Cbc and SYMPHONY
output parsers are ported from those harnesses and give the same results on their existing
outputs.

## Install

Python 3.10 or later, with numpy, pandas and matplotlib (and tomli on Python 3.10):

    git clone https://github.com/coin-or-tools/coinbench.git
    cd coinbench
    pip install -e .            # or: pip install -e '.[test]' to run the tests with pytest

This installs the `coinbench` command.

## Running an experiment

An experiment is a TOML file. For example, two MibS builds on two test sets:

```toml
outputDir = "~/Projects/MibS/output-dec21"
scheduler = "slurm"

[testSets]
iblpDen = "~/DataSets/MIBLPLib/iblpDen"
interdDen = "~/DataSets/MIBLPLib/interdDen"

[versions."stable-1.3"]
solver = "mibs"
exe = "/opt/mibs-1.3/bin/mibs"

[versions.idirs]
solver = "mibs"
exe = "/opt/mibs-idirs/bin/mibs"
env = { LD_LIBRARY_PATH = "/opt/mibs-idirs/lib:/opt/coin/lib" }

[scenarios.default]

[scenarios.IDIC-LS]
MibS_turnOffDefaultCuts = 1
MibS_useImprovingDirectionIC = 1
MibS_improvingDirectionType = 1

[commonParams.mibs]
Alps_timeLimit = 3600
```

    coinbench run experiment.toml --dry-run     # list the jobs
    coinbench run experiment.toml               # submit them (or run them, if scheduler is "local")
    coinbench run experiment.toml --jobs 8      # local: 8 at a time

Results go to `outputDir/version/scenario/testset/instance.out` (and `.err`). Runs that already
have output are skipped, so running the same experiment again runs only what is missing;
`--rerun-failed` also reruns crashed, killed and out-of-memory runs.

The full list of settings is in [config.py](src/coinbench/config.py), and there are more
examples in [examples](examples). The main settings:

| Setting | Meaning |
|---|---|
| `outputDir` | output root |
| `testSets` | test set name → directory (or list of directories) of `.mps`, `.mps.gz`, `.lp` files |
| `instanceLists` | test set name → file listing the instances to run |
| `versions` | label → `solver`, `exe`, and optionally `env` and the `scenarios` to run it in |
| `scenarios` | name → parameters, for every solver or per solver (`[scenarios.nocuts.cbc]`) |
| `commonParams` | parameters added to every scenario, for every solver or per solver |
| `interleave` | run the versions of an instance one after another, so they run under the same load (default) |
| `scheduler` | `"local"`, `"slurm"` or `"pbs"` |
| `sbatchOptions`, `qsubOptions` | extra scheduler options |
| `wallLimit` | local runs: kill a run after this many seconds |

In a TOML configuration:

- relative paths are relative to the configuration file's directory, and a leading `~` is the
  home directory;
- a label with a dot in it must be quoted, as in `[versions."stable-1.3"]`; unquoted, the dot
  splits it into nested tables, which coinbench reports as an error;
- a setting coinbench does not know is an error, with a suggestion for a misspelled one.

Parameters are written as the solver takes them:

- **Cbc:** on the command line, with their leading `-` (`-sec = 3600`; `-solve = ""` is a flag,
  and is always moved to the end).
- **SYMPHONY:** in a parameter file passed with `-f` (`time_limit = 3600`).
- **MibS:** in a parameter file passed with `-param` (`Alps_timeLimit = 3600`,
  `MibS_useImprovingDirectionIC = 1`). The instance's `.aux` file is passed automatically.

Values are strings or numbers. Write a switch as `1` or `0`, since `true` and `false` mean
nothing to the solvers; coinbench rejects them as parameter values.

Each version and scenario gets one parameter file, `outputDir/version/scenario/params.txt`.
coinbench refuses to change a parameter file that already exists, so a scenario's outputs always
come from the parameters in its file.

### Python configurations

A configuration can also be a Python file that sets the same names (`outputDir = ...`,
`versions = {...}`). coinbench runs it and reads them. Use one when a configuration computes its
settings: a helper function that builds each version, a loop over parameter values, or a shared
base configuration it imports from its own directory. [examples/mibs.py](examples/mibs.py) is
the TOML example above with a helper. Relative paths in a Python configuration are relative to
the current directory.

Configurations of the SYMPHONY harness work unchanged. Those of the Cbc harness need one more
line, `solver = 'cbc'`.

`coinbench convert` writes the TOML version of a Python configuration:

    coinbench convert experiments-dec15a.py         # writes experiments-dec15a.toml
    coinbench convert experiments-dec15a.py -o -    # prints it

The TOML file holds the values the Python file computes, with every version written out in
full. Paths in the TOML file's directory become relative to it, and other paths in the home
directory start with `~`. The comments at the top of the Python file are kept, and so are the
comment lines directly above a setting; coinbench lists the line numbers of any other comments.
It reads the TOML file back before writing it, and writes nothing unless it gives the same
configuration as the Python file.

### What each output records

Every run goes through [batch.sh](src/coinbench/batch.sh), locally too. Before and after the
solver's own output it prints `harness:` lines:

- the environment set for the run;
- the host;
- checksums of the executable and of the COIN-OR libraries it loads;
- the arguments, and the contents of the parameter file;
- the exit code, and the elapsed time of the whole job.

The checksums tell builds apart when the version banners only say `devel`. coinbench warns if a
label's outputs come from more than one build.

## Analysing results

Runs are named `LABEL=DIR`. DIR is one test set's directory (`.../version/scenario/testset`) or
any directory above it.

    coinbench parse  old=out/v1/default new=out/v2/default --csv runs.csv
    coinbench check  old=out/v1/default new=out/v2/default [--solu miplib2017-v31.solu]
    coinbench diff   old=out/v1/default new=out/v2/default
    coinbench compare old=out/v1/default new=out/v2/default other=out/v3/default
    coinbench profile old=out/v1/default new=out/v2/default --out profiles.png

- **parse:** the table of runs.
- **check:** lists three kinds of problem, and exits with code 1 if it finds wrong answers or
  contradictions:
  - wrong answers against a `.solu` file;
  - contradictions between runs of the same instance, e.g. two builds that prove different
    optima, or a bound that cuts off another run's solution;
  - failed runs.
- **diff:** a run-by-run regression check of a new build against a base. It sorts each instance
  into a category: same answer and same node count, same answer with different nodes, different
  answer, new failure, newly slower, or newly faster.
- **compare:** a head-to-head report: outcome counts, solved counts, shifted geometric means of
  time and nodes, and the instances only one run solves.
- **profile:** a three-panel figure: performance profile, instances solved over time, and the
  final gap distribution.

Labels can also come from a registry, a Python file that defines
`RUNS = {label: directory or [candidate directories]}`. The first candidate that exists is
used, so one registry works on a laptop and on a cluster. Pass it with `--registry FILE` or
`$COINBENCH_REGISTRY`. SYMPHONY's `runs.py` is such a file.

In Python, `coinbench.results.load({'old': dir1, 'new': dir2})` returns the same table as a
pandas DataFrame, for analyses the commands don't cover.

### The table

| Column | Meaning |
|---|---|
| `status` | `OPT`, `INF`, `UNBD` (solved); `TIME`, `NODES`, `SOLS`, `GAP` (stopped on a limit); `ERROR`, `ABORT`, `MEM`, `WALL` (killed at the scheduler's limit), `NOREAD`, `UNK`; `WRONG` (contradicts a reference) |
| `obj`, `bound`, `rootbound` | best solution, final dual bound, dual bound after the root |
| `pdgap` | \|obj − bound\| / max(\|obj\|, \|bound\|): 0 when solved, 1 with no solution or no bound |
| `nodes`, `cpu`, `wall` | the solver's own counts and times. Runs stopped on time get the time limit; failures get 100000 s |
| `elapsed`, `exit`, `host`, `build` | from the harness lines |
| solver-specific | e.g. Cbc `fathom_nodes`; SYMPHONY `created`, `warnings`; MibS `vf_solved`, `ub_solved`, `vf_time`, cut counts per generator, IDIC/ISIC counts, improving-direction statistics, problem structure (see [mibs.py](src/coinbench/solvers/mibs.py)) |

MibS does not print its final dual bound. coinbench computes it from the incumbent and the
relative gap that Blis prints, 100 (ub − lb) / (|lb| + 1), and sets `bound_from_gap`. When that
is ambiguous (incumbent above 1 and gap over 100%), the bound is left empty.

All answer checks assume minimization, as in MIPLIB and in MibS's output.

## Adding a solver

Subclass `coinbench.solvers.base.Solver` and add it to `SOLVERS` in
[solvers/\_\_init\_\_.py](src/coinbench/solvers/__init__.py). A plugin defines four things:

- how to build the command line (`command`);
- where the parameters go: a file passed with `paramFlag`, or the command line;
- how to find the time limit;
- how to parse the output (`detect` and `parse`), returning the common fields of
  `newResult()` plus any of its own.

## Not done yet

- MibS stochastic runs (SAA, progressive hedging): the summary lines of the estimates are not
  parsed. Node counts and times are summed over the searches.
- The PBS backend has not been tried on a cluster.
- The MibS scripts' LaTeX tables and baseline profiles (`performance_plots.py`) are not ported.
- TOML configurations have no way to include a shared base configuration or to define a
  value once and reuse it (for example a build prefix); for now that needs a Python
  configuration.
