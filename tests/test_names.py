"""Names that would only fail when their line runs, found by reading the code (nothing is run).

Two pull requests can merge without a conflict and still leave a crash behind: one takes out an import or a helper, the
other calls it, on a line that only one kind of part reaches. Named here, for every module of ecadlib:
  - a name that is read and that neither the module, a function around it nor Python defines
  - an import at the top of a module that the module never reads
  - librarian.x, or `from .librarian import x`, where librarian.py has no x (also in the scripts and the installer)"""
import ast, builtins, symtable
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GIVEN = set(dir(builtins)) | {"__file__", "__path__", "__class__"}          # what Python itself puts there
# unread imports that stay for now: an open pull request reads them (math: #457) or changes the lines beside them
KEEP = {("ecadlib/stdparts.py", "math"), ("ecadlib/altium_project.py", "csv"), ("ecadlib/llm/rails.py", "PR")}


def _scopes(table):
    yield table
    for c in table.get_children():
        yield from _scopes(c)


def _module_names(text, path):
    """-> (the names a module defines, the names read from it: no function around the reader defines them)."""
    top = symtable.symtable(text, path, "exec")
    has, read = set(), set()
    for t in _scopes(top):
        for s in t.get_symbols():
            if (t is top or s.is_declared_global()) and (s.is_assigned() or s.is_imported()):
                has.add(s.get_name())
            if s.is_referenced() and (t is top or not (s.is_local() or s.is_free())):
                read.add(s.get_name())
    return has, read


def _top_imports(tree):
    """(name, line) of each import that runs when the module loads, those under a top-level if / try / with too."""
    todo = list(tree.body)
    while todo:
        n = todo.pop()
        if isinstance(n, ast.Import) or isinstance(n, ast.ImportFrom) and n.module != "__future__":
            yield from ((a.asname or a.name.split(".")[0], n.lineno) for a in n.names)
        elif not isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            todo += [c for c in ast.iter_child_nodes(n) if isinstance(c, (ast.stmt, ast.excepthandler))]


def _look(tree, folder):
    """-> ({name: all it stands for in this file: the dotted name imported under it, None for anything else},
    the dotted names imported [(line, name)], every name.attribute [(line, name, attribute, it is read)])."""
    stands, imported, attrs = {}, [], []
    for n in ast.walk(tree):
        if isinstance(n, ast.Attribute):
            if isinstance(n.value, ast.Name):
                attrs.append((n.lineno, n.value.id, n.attr, isinstance(n.ctx, ast.Load)))
        elif isinstance(n, (ast.Import, ast.ImportFrom)):
            up = folder[:len(folder) + 1 - n.level] if getattr(n, "level", 0) else []
            for a in n.names:
                full = ".".join(up + [x for x in (getattr(n, "module", ""), a.name) if x])
                if isinstance(n, ast.ImportFrom):
                    imported.append((n.lineno, full))
                stands.setdefault(a.asname or a.name, set()).add(full)
        elif isinstance(n, ast.Name):
            if not isinstance(n.ctx, ast.Load):
                stands.setdefault(n.id, set()).add(None)
        elif isinstance(n, ast.arg):
            stands.setdefault(n.arg, set()).add(None)
        elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.ExceptHandler)) and n.name:
            stands.setdefault(n.name, set()).add(None)
    return stands, imported, attrs


def problems(files):
    """files: {"ecadlib/x.py": its text} -> one line for each name that is wrong."""
    mod = {p: p[:-3].replace("/", ".").removesuffix(".__init__") for p in files}
    has, out, looked = {}, [], []
    for p, text in files.items():
        tree, (own, read) = ast.parse(text), _module_names(text, p)
        folder, _, leaf = mod[p].rpartition(".")
        has.setdefault(mod[p], set()).update(own)
        if folder:                                            # a folder's modules are names of the folder
            has.setdefault(folder, set()).add(leaf)
        looked.append((p, *_look(tree, (mod[p] if p.endswith("__init__.py") else folder).split("."))))
        if p.startswith("ecadlib/"):
            for name in sorted(read - own - GIVEN):
                line = min((n.lineno for n in ast.walk(tree) if isinstance(n, ast.Name) and n.id == name), default=1)
                out.append(f"{p}:{line}: reads {name}, which nothing defines")
            out += [f"{p}:{line}: imports {name} and never reads it" for name, line in _top_imports(tree)
                    if name not in read and (p, name) not in KEEP]
    asked = []
    for p, stands, imported, attrs in looked:
        asked += [(p, line, *full.rpartition(".")[::2]) for line, full in imported if full not in has]
        for line, name, attr, is_read in attrs:
            m = next(iter(stands[name])) if len(stands.get(name, ())) == 1 else None    # it stands for one module only
            if m in has and is_read:
                asked.append((p, line, m, attr))
            elif m in has:                                    # librarian.x = ... from outside gives it one
                has[m].add(attr)
    return out + [f"{p}:{line}: {m} has no {x}" for p, line, m, x in asked
                  if m in has and x not in has[m] and not x.startswith("__")]


def _shipped():
    return {p.relative_to(ROOT).as_posix(): p.read_text(encoding="utf-8")
            for d in ("ecadlib", "scripts", "installer", "mcpb", "examples") for p in sorted((ROOT / d).rglob("*.py"))}


def test_every_name_is_defined_and_every_import_is_read():
    files = _shipped()
    assert len(files) > 100, len(files)
    bad = problems(files)
    assert not bad, "\n" + "\n".join(bad)


def test_planted_names_are_found():
    a = '''import csv, json, math as M
from pathlib import Path
try:
    import zlib, bz2 as B
except ImportError:
    zlib = None
def top(items, csv=0):
    def inner(n):
        n += csv
        return n if n else gone_in_a_function
    return [json.dumps(inner(x)) for x in items if x != gone_in_a_loop]
class Part:
    size: float = M.pi
    def path(self, d=gone_in_a_default):
        global LAST
        LAST = lambda q: (q, zlib, __class__, __file__)
        return Path(self.size)
def last():
    return LAST
'''
    b = '''from . import a as A, sub
from .a import top, removed
from .sub.c import kept
def use(x, A2=None):
    from . import a as LATE
    A.set_from_outside = 1
    return A.top(x), A.last, A.set_from_outside, A.removed_too, LATE.gone, sub.c.kept, top, removed, kept
def shadowed(sub):
    return sub.anything
'''
    got = problems({"ecadlib/__init__.py": "", "ecadlib/a.py": a, "ecadlib/b.py": b, "ecadlib/sub/__init__.py": "",
                    "ecadlib/sub/c.py": "kept = 1\n", "scripts/s.py": "from ecadlib import a\nimport os\na.old()\n"})
    want = ["ecadlib/a.py:10: reads gone_in_a_function, which nothing defines",
            "ecadlib/a.py:11: reads gone_in_a_loop, which nothing defines",
            "ecadlib/a.py:14: reads gone_in_a_default, which nothing defines",
            "ecadlib/a.py:1: imports csv and never reads it", "ecadlib/a.py:4: imports B and never reads it",
            "ecadlib/b.py:2: ecadlib.a has no removed", "ecadlib/b.py:7: ecadlib.a has no gone",
            "ecadlib/b.py:7: ecadlib.a has no removed_too", "scripts/s.py:3: ecadlib.a has no old"]
    assert sorted(got) == sorted(want), "\n" + "\n".join(got)
