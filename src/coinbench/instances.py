"""Finding the instances of a test set."""

import dataclasses
import os

# Instance files, in order of preference when a directory has the same instance in more than
# one form (e.g. both x.mps and x.mps.gz)
EXTENSIONS = ('.mps', '.mps.gz', '.mps.bz2', '.lp', '.lp.gz')


@dataclasses.dataclass
class Instance:
    testset: str
    name: str
    path: str
    aux: str = None     # a companion .aux file (MibS), if there is one


def instanceName(filename):
    """The name of an instance file without its extension; None if it is not an instance."""
    for ext in sorted(EXTENSIONS, key=len, reverse=True):
        if filename.endswith(ext):
            return filename[:-len(ext)]
    return None


def scan(directory):
    """{name: path} for the instance files in directory, preferring the forms in EXTENSIONS
    order."""
    found = {}
    rank = {}
    for f in os.listdir(directory):
        name = instanceName(f)
        if name is None:
            continue
        r = next(i for i, e in enumerate(EXTENSIONS) if f.endswith(e))
        if name not in found or r < rank[name]:
            found[name], rank[name] = os.path.join(directory, f), r
    return found


def auxFile(path):
    name = instanceName(os.path.basename(path))
    aux = os.path.join(os.path.dirname(path), name + '.aux')
    return aux if os.path.exists(aux) else None


def readList(path):
    """Instance names from a list file: one per line, '#' starts a comment."""
    with open(path) as f:
        names = [line.split('#')[0].strip() for line in f]
    return [n for n in names if n]


def find(testSets, instanceLists=None):
    """Every instance of every test set, sorted by name within a test set, or in the order of
    the test set's instance list if it has one.

    testSets       test set name -> a directory, or a list of directories
    instanceLists  test set name -> a file listing the instances to run (optional)
    """
    instanceLists = instanceLists or {}
    out = []
    for t, dirs in testSets.items():
        if isinstance(dirs, str):
            dirs = [dirs]
        found = {}
        for d in dirs:
            if not os.path.isdir(d):
                raise SystemExit('test set %s: no such directory %s' % (t, d))
            for name, path in scan(d).items():
                if name in found:
                    raise SystemExit('test set %s: instance %s is in both %s and %s'
                                     % (t, name, os.path.dirname(found[name]), d))
                found[name] = path
        names = sorted(found)
        if t in instanceLists:
            wanted = readList(instanceLists[t])
            missing = [w for w in wanted if w not in found]
            if missing:
                raise SystemExit('%s: not in test set %s: %s'
                                 % (instanceLists[t], t, ', '.join(missing)))
            names = wanted
        out += [Instance(t, n, found[n], auxFile(found[n])) for n in names]
    return out
