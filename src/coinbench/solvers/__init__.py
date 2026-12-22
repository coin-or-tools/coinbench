"""Solver plugins. To add a solver, subclass base.Solver and add an instance to SOLVERS."""

from .base import LIMITS, SOLVED, Solver
from .cbc import Cbc
from .mibs import Mibs
from .symphony import Symphony

# In detection order: MibS output can contain other solvers' messages, so it is checked first.
SOLVERS = {s.name: s for s in (Mibs(), Symphony(), Cbc())}


def get(name):
    """The plugin for a solver name."""
    try:
        return SOLVERS[name]
    except KeyError:
        raise SystemExit("unknown solver '%s' (known: %s)" % (name, ', '.join(SOLVERS)))


def detect(text):
    """The plugin whose output text is, or None."""
    for s in SOLVERS.values():
        if s.detect(text):
            return s
    return None


__all__ = ['SOLVERS', 'SOLVED', 'LIMITS', 'Solver', 'get', 'detect']
