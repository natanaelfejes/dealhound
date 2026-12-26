"""Finds the sites: every file here and every file in the user's own `sites` folder with a tuple SITES.

A user's file is their own code and runs with their rights. It wins over ours of the same name, so a site that changed can be mended at once."""
import importlib
import os
import re
from pathlib import Path
from types import ModuleType

from ..db import home
from .base import BaseProvider


WINDOWS = os.name == "nt"  # there every file says that anybody may write it, and nobody owns it


def foreign(s):
    """May somebody else change the file? On many Linux systems a user's own group has only that user, and the number is the same."""
    return s.st_uid != os.getuid() or s.st_mode & 0o002 or s.st_mode & 0o020 and s.st_gid != s.st_uid


def flaw(p):
    """What a site forgot to say about itself, or None."""
    if not isinstance(p, BaseProvider):
        return "SITES: classes derived from BaseProvider are needed"
    for field, pattern in (("market", "[a-z]{2}"), ("name", "[a-z][a-z0-9_]{1,31}"), ("currency", "[A-Z]{3}")):
        if not re.fullmatch(pattern, str(getattr(p, field))):
            return f"{field}: {getattr(p, field)!r} does not match the pattern {pattern}"
    if not p.hosts or not isinstance(p.hosts, tuple):
        return "hosts: at least one address is needed, in brackets and with a comma"


def load(folder, package=None):
    """({name: maker}, [problems]). One broken file never stops the others."""
    found, problems = {}, []
    for f in sorted(Path(folder).glob("[!_.]*.py")):
        try:
            if not package and (f.is_symlink() or not WINDOWS and any(foreign(p.stat()) for p in (f, f.parent, f.parent.parent))):
                raise PermissionError("not started; it must be a plain file, and only you may be able to change it, its folder and the folder with your hunts (chmod go-w)")
            if package:
                module = importlib.import_module(f"{package}.{f.stem}")
            else:
                module = ModuleType(f"dealhound_sites.{f.stem}")
                module.__file__ = str(f)
                exec(compile(f.read_bytes(), str(f), "exec"), module.__dict__)  # no import: its cache would serve a file edited a moment ago in its old form
            for make in getattr(module, "SITES", ()):
                p = make()
                if why := flaw(p):
                    raise ValueError(why)
                found[p.name] = make
        except Exception as e:  # somebody else's code may raise anything
            problems.append(f"{f.name}: {type(e).__name__}: {str(e)[:200]}")
    return found, problems


def sites_folder():
    return home() / "sites"


REGISTRY, PROBLEMS = load(Path(__file__).parent, __name__)
if PROBLEMS:
    raise ImportError("; ".join(PROBLEMS))
OWN, PROBLEMS = load(sites_folder())
REGISTRY |= OWN
ORIGIN = {n: sites_folder() if n in OWN else None for n in REGISTRY}
# One page of shop prices each: leads to check, never offers to rank and never a list we claim to have read whole
_known = {n: make() for n, make in REGISTRY.items()}
LEADS = frozenset(n for n, p in _known.items() if p.prices)
MARKETS = {"sk": [], "cz": [], "at": [], "dk": [], "de": []}
for _n in sorted(_known, key=lambda n: (n in LEADS, n.startswith("facebook"), n)):
    MARKETS.setdefault(_known[_n].market, []).append(_n)
