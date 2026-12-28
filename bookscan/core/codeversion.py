"""Which code a result depends on: a version of only the code that can change it.

A cache that is keyed by "all of the image code" throws every result away at every edit, also an edit that cannot touch it (a change to the
paper clean-up must not straighten the pages of every book again; straightening takes about a second a page). The version here is made from
what a result really uses: from the entry points, the top-level functions they name (in the same module) and, for everything they take from
another module of the program, that whole module with what it imports in turn. Changes elsewhere in the same file do not count.

The cost of a mistake is a stale result, so it errs towards counting too much: a module that is named at all counts completely.
"""
from __future__ import annotations

import ast
import hashlib
from pathlib import Path

_PKG = Path(__file__).resolve().parent.parent          # the folder `bookscan`
_cache: dict[Path, tuple] = {}


def _parse(path: Path):
    path = path.resolve()
    st = path.stat()
    key = (st.st_mtime_ns, st.st_size)
    hit = _cache.get(path)
    if hit and hit[0] == key:
        return hit[1]
    src = path.read_text(encoding="utf-8")
    tree = ast.parse(src)
    top: dict[str, ast.AST] = {}
    always: list[ast.AST] = []                           # statements that run on import and are not definitions: always counted
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            top[node.name] = node
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            names = [t.id for t in targets if isinstance(t, ast.Name)]
            for n in names:
                top[n] = node
            if not names:
                always.append(node)
        elif not isinstance(node, (ast.Import, ast.ImportFrom)):
            always.append(node)
    out = (src, tree, top, always)
    _cache[path] = (key, out)
    return out


_imp_cache: dict[Path, tuple[tuple, dict]] = {}


def _imports(path: Path) -> dict[str, list[tuple[Path, str | None]]]:
    st = path.stat()
    hit = _imp_cache.get(path)
    if hit and hit[0] == (st.st_mtime_ns, st.st_size):
        return hit[1]
    out = _imports_of(path)
    _imp_cache[path] = ((st.st_mtime_ns, st.st_size), out)
    return out


def _imports_of(path: Path) -> dict[str, list[tuple[Path, str | None]]]:
    """{name as used in the module: [(file of the module it comes from, symbol in it or None for the module itself)]}; every import of the file, also those inside
    functions, inside the program only. A name that stands for two things in one file (`O` for objects above and for ocr inside a function) keeps both: with only the
    last one, changes to the other were not noticed."""
    _, tree, _, _ = _parse(path)
    found: dict[str, list[tuple[Path, str | None]]] = {}

    def add(name: str, what: tuple[Path, str | None]):
        if what not in found.setdefault(name, []):
            found[name].append(what)
    for n in ast.walk(tree):
        if isinstance(n, ast.ImportFrom) and n.level:
            base = path.parent
            for _ in range(n.level - 1):
                base = base.parent
            target = base.joinpath(*(n.module.split(".") if n.module else []))
            for a in n.names:
                sub = target / f"{a.name}.py"
                if sub.is_file():
                    add(a.asname or a.name, (sub.resolve(), None))                 # from . import geometry as G
                else:
                    mod = target.with_suffix(".py") if target.with_suffix(".py").is_file() else target / "__init__.py"
                    if mod.is_file() and _PKG in mod.resolve().parents:
                        add(a.asname or a.name, (mod.resolve(), a.name))           # from .closed import mark_covers
    return found


def _uses(node: ast.AST) -> tuple[set[str], set[tuple[str, str]]]:
    """(names used, (name, attribute) pairs used as `name.attribute`)."""
    names, attrs = set(), set()
    for n in ast.walk(node):
        if isinstance(n, ast.Name):
            names.add(n.id)
        elif isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name):
            attrs.add((n.value.id, n.attr))
    return names, attrs


def version(entry: Path, roots: list[str] | None = None, skip: tuple[str, ...] = ()) -> str:
    """Version of what `roots` (top-level names of the module `entry`; None: all of it) can use, followed through the program symbol by symbol.
    `skip`: names of modules (file stems) that do not count (code whose changes are handled by a version of their own)."""
    entry = Path(entry).resolve()
    pieces: dict[tuple[str, str], str] = {}
    seen: set[tuple[Path, str]] = set()
    started: set[Path] = set()
    todo: list[tuple[Path, str | None]] = [(entry, r) for r in (roots if roots is not None else [None])]
    while todo:
        path, name = todo.pop()
        if path.stem in skip:
            continue
        src, tree, top, always = _parse(path)
        if path not in started:                                   # what runs when the module is loaded counts as soon as the module is touched
            started.add(path)
            for k, node in enumerate(always):
                pieces[(str(path.relative_to(_PKG)), f"always{k}")] = ast.get_source_segment(src, node) or ""
                todo.append((path, f"\0always{k}"))
            always_nodes = {f"\0always{k}": node for k, node in enumerate(always)}
            _ALWAYS[path] = always_nodes
        if name is None:                                          # the whole module
            todo.extend((path, n) for n in top)
            continue
        if (path, name) in seen:
            continue
        seen.add((path, name))
        node = top.get(name) or _ALWAYS.get(path, {}).get(name)
        if node is None:
            continue
        if name in top:
            pieces[(str(path.relative_to(_PKG)), name)] = ast.get_source_segment(src, node) or ""
        names, attrs = _uses(node)
        imports = _imports(path)
        for used in names:
            if used in top:
                todo.append((path, used))
                continue
            for mod, sym in imports.get(used, ()):
                if sym is None:
                    if not any(a == used for a, _ in attrs):         # the module itself is passed around: all of it
                        todo.append((mod, None))
                elif sym in _parse(mod)[2]:
                    todo.append((mod, sym))
                else:
                    todo.append((mod, None))
        for base, attr in attrs:
            whole = [mod for mod, sym in imports.get(base, ()) if sym is None]
            here = [mod for mod in whole if attr in _parse(mod)[2]]
            todo.extend((mod, attr) for mod in here)
            if not here:                                             # nobody has it by that name: all of them count completely
                todo.extend((mod, None) for mod in whole)
    return hashlib.sha1("".join(f"{k[0]}\0{k[1]}\0{v}\0" for k, v in sorted(pieces.items())).encode()).hexdigest()[:10]


_ALWAYS: dict[Path, dict[str, ast.AST]] = {}
