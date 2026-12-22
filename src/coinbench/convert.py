"""coinbench convert: the TOML version of a Python configuration.

The TOML file holds the values the Python file computes, with every version written out in
full. Paths in the TOML file's directory are written relative to it, and other paths in the home
directory start with ~. The comments at the top of the Python file are kept, and so are the
comment lines directly above a setting; other comments are reported by line number. The result
is read back and must give the same configuration, or nothing is written.
"""

import ast
import io
import json
import math
import os
import re
import tokenize

from . import config

BARE = re.compile(r'[A-Za-z0-9_-]+$')


def key(k):
    return k if BARE.match(k) else string(k)


def string(s):
    # JSON's escapes are all valid in a TOML basic string; TOML also requires DEL escaped
    return json.dumps(s, ensure_ascii=False).replace('\x7f', '\\u007f')


def value(v):
    if isinstance(v, bool):
        return 'true' if v else 'false'
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):
        if math.isnan(v):
            return 'nan'
        if math.isinf(v):
            return 'inf' if v > 0 else '-inf'
        return repr(v)
    if isinstance(v, str):
        return string(v)
    if isinstance(v, list):
        return '[%s]' % ', '.join(value(x) for x in v)
    if isinstance(v, dict):
        if not v:
            return '{}'
        return '{ %s }' % ', '.join('%s = %s' % (key(k), value(x)) for k, x in v.items())
    raise TypeError('cannot write %r in TOML' % (v,))


def shorten(path, tomlDir):
    """A path as the TOML file gives it: relative to tomlDir if it is in it, else starting with
    ~ if it is in the home directory."""
    home = os.path.normpath(os.path.expanduser('~'))
    if tomlDir and (path == tomlDir or path.startswith(tomlDir + os.sep)):
        return os.path.relpath(path, tomlDir)
    if home != os.sep and (path == home or path.startswith(home + os.sep)):
        return '~' + path[len(home):]
    return path


def pythonComments(path):
    """The comments of a Python configuration: (header lines, {setting: [(line number, comment)]
    for the comment lines directly above it}, line numbers of the other comments)."""
    with open(path) as f:
        src = f.read()
    lines = src.splitlines()
    tree = ast.parse(src)
    comments = set()
    for tok in tokenize.generate_tokens(io.StringIO(src).readline):
        if tok.type == tokenize.COMMENT:
            comments.add(tok.start[0])
    fullLine = {n for n in comments if lines[n - 1].lstrip().startswith('#')}

    body = tree.body
    doc = None
    if (body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant)
            and isinstance(body[0].value.value, str)):
        doc, body = body[0], body[1:]

    attached, used = {}, set()
    for stmt in body:
        name = settingName(stmt)
        if name is None:
            continue
        above = []
        n = stmt.lineno - 1
        while n in fullLine and n not in used:
            above.insert(0, n)
            n -= 1
        used.update(above)
        if above:
            attached.setdefault(name, []).extend((n, lines[n - 1].strip()) for n in above)

    header = []
    first = body[0].lineno if body else len(lines) + 1
    for n in range(1, first):
        if doc and doc.lineno <= n <= doc.end_lineno:
            if n == doc.lineno:
                header.extend(('# ' + x).rstrip() for x in doc.value.value.strip().splitlines())
        elif n in fullLine and n not in used:
            if not (n == 1 and lines[0].startswith('#!')):
                header.append(lines[n - 1].strip())
            used.add(n)
        elif not lines[n - 1].strip() and header and header[-1]:
            header.append('')
    while header and not header[-1]:
        header.pop()
    if doc:
        used.update(range(doc.lineno, doc.end_lineno + 1))
    return header, attached, sorted(comments - used)


def settingName(stmt):
    """The setting a top-level statement assigns (x = ..., x[k] = ..., x += ...), or None."""
    if isinstance(stmt, ast.Assign):
        targets = stmt.targets
    elif isinstance(stmt, (ast.AugAssign, ast.AnnAssign)):
        targets = [stmt.target]
    else:
        return None
    for t in targets:
        if isinstance(t, ast.Subscript):
            t = t.value
        if isinstance(t, ast.Name):
            if t.id in config.SETTINGS:
                return t.id
            if t.id in config.LEGACY:
                return config.LEGACY[t.id] or t.id      # slurmfile is batchScript
    return None


def toToml(cfg, outPath, header=(), comments=None):
    """The TOML text of a Config. outPath is where the file will be written (None if not known,
    e.g. standard output). comments: {setting: comment lines}; the ones used are removed."""
    d = cfg.asDict()
    tomlDir = os.path.dirname(outPath) if outPath else None
    comments = comments if comments is not None else {}
    out = list(header)

    def note(name):
        if name in comments:
            if out and out[-1]:
                out.append('')
            out.extend(comments.pop(name))

    def put(name, v):
        note(name)
        out.append('%s = %s' % (name, value(v)))

    def section(header):
        if out and out[-1]:
            out.append('')
        out.append(header)

    if out:
        out.append('')
    put('outputDir', shorten(d['outputDir'], tomlDir))
    put('scheduler', d['scheduler'])
    if outPath is None or d['testname'] != os.path.splitext(os.path.basename(outPath))[0]:
        put('testname', d['testname'])
    put('interleave', d['interleave'])
    if d['batchScript'] != config.defaultBatchScript():
        put('batchScript', shorten(d['batchScript'], tomlDir))
    for name in ('sbatchOptions', 'qsubOptions'):
        if d[name]:
            put(name, d[name])
    if d['wallLimit'] is not None:
        put('wallLimit', d['wallLimit'])

    note('testSets')
    section('[testSets]')
    for t, dirs in d['testSets'].items():
        dirs = (shorten(dirs, tomlDir) if isinstance(dirs, str)
                else [shorten(x, tomlDir) for x in dirs])
        out.append('%s = %s' % (key(t), value(dirs)))
    if d['instanceLists']:
        note('instanceLists')
        section('[instanceLists]')
        for t, f in d['instanceLists'].items():
            out.append('%s = %s' % (key(t), value(shorten(f, tomlDir))))

    note('versions')
    note('solver')
    for v, spec in d['versions'].items():
        section('[versions.%s]' % key(v))
        for k, x in spec.items():
            out.append('%s = %s' % (k, value(shorten(x, tomlDir) if k == 'exe' else x)))

    note('scenarios')
    for name, params in d['scenarios'].items():
        tables = paramTables('scenarios.' + key(name), params)
        for header, p in tables:
            section(header)
            out.extend('%s = %s' % (key(k), value(x)) for k, x in p.items())

    if d['commonParams']:
        note('commonParams')
        for header, p in paramTables('commonParams', d['commonParams']):
            section(header)
            out.extend('%s = %s' % (key(k), value(x)) for k, x in p.items())
    return '\n'.join(out) + '\n'


def paramTables(prefix, params):
    """[(table header, {param: value})] for flat or per-solver parameters."""
    from . import solvers
    if any(k in solvers.SOLVERS for k in params):
        return [('[%s.%s]' % (prefix, s), p) for s, p in params.items()]
    return [('[%s]' % prefix, params)]


def convert(pyPath, outPath):
    """(TOML text, line numbers of comments not carried over) for the Python configuration at
    pyPath, to be written to outPath (None: standard output)."""
    pyPath = os.path.abspath(pyPath)
    cfg = config.load(pyPath)
    header, attached, dropped = pythonComments(pyPath)
    header.append('# Converted from %s by coinbench convert.' % os.path.basename(pyPath))
    comments = {name: [c for _, c in cs] for name, cs in attached.items()}
    text = toToml(cfg, outPath, header, comments)
    # The comments of settings the TOML file leaves out (pbsfile, an empty instanceLists, ...)
    dropped = sorted(dropped + [n for name in comments for n, _ in attached[name]])

    # The TOML file must give the same configuration
    target = outPath or os.path.splitext(pyPath)[0] + '.toml'
    again = config.Config(config.tomllib.loads(text), target, base=os.path.dirname(target),
                          strict=True)
    a, b = cfg.asDict(), again.asDict()
    differ = [k for k in a if repr(a[k]) != repr(b[k])]
    if differ:
        raise SystemExit('%s: the TOML version would differ in %s; nothing written (please report '
                         'this as a coinbench bug)' % (pyPath, ', '.join(differ)))
    return text, dropped
