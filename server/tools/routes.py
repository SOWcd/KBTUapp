"""Where a route lives, without reading the routes: one line per route, `METHOD path  routes/<area>.py:line  handler →
the rule modules it calls`, in the order the app matches them (routes/__init__.py's AREAS). Reads the source (ast),
imports nothing, so it runs without the venv:
python3 tools/routes.py [text]   # only the routes whose path or handler contains `text`, e.g. `tools/routes.py tickets`"""
import ast
import sys
from pathlib import Path

KBTU = Path(__file__).resolve().parent.parent / "kbtu"
METHODS = {"get", "post", "put", "patch", "delete"}


def _modules(tree: ast.Module) -> set[str]:
    """The kbtu modules an area imports (`from .. import x`, `from ..logic import y`): the calls worth listing."""
    out = set()
    for node in tree.body:
        if isinstance(node, ast.ImportFrom) and node.level == 2 and node.module != "app":
            out |= {a.asname or a.name for a in node.names if a.name[0].islower()}
    return out


def _calls(fn: ast.AST, mods: set[str]) -> list[str]:
    """`logic.seats.take`, `qr.scan`, ...: the dotted calls into kbtu modules, in order, each once."""
    seen: dict[str, None] = {}
    for node in ast.walk(fn):
        if isinstance(node, ast.Call):
            parts, f = [], node.func
            while isinstance(f, ast.Attribute):
                parts.append(f.attr)
                f = f.value
            if isinstance(f, ast.Name) and f.id in mods and parts:
                seen[".".join([f.id, *reversed(parts)])] = None
    return list(seen)


def _area(tree: ast.Module, file: str, consts: dict[str, str]) -> list[tuple[str, str, str, str, list[str]]]:
    mods = _modules(tree)
    out = []
    for fn in ast.walk(tree):
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for d in fn.decorator_list:
            if not (isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute) and d.args
                    and (d.func.attr in METHODS or d.func.attr == "api_route")):
                continue
            a = d.args[0]
            path = a.value if isinstance(a, ast.Constant) else consts.get(a.id) if isinstance(a, ast.Name) else None
            methods = [d.func.attr.upper()] if d.func.attr in METHODS else [  # api_route(path, methods=["GET", "HEAD"])
                m.value for k in d.keywords if k.arg == "methods" for m in getattr(k.value, "elts", []) if m.value != "HEAD"]
            if isinstance(path, str):
                out += [(fn.lineno, m, path, f"{file}:{fn.lineno}", fn.name, _calls(fn, mods)) for m in methods]
    return [r[1:] for r in sorted(out)]


def routes() -> list[tuple[str, str, str, str, list[str]]]:
    """(method, path, "routes/<area>.py:line", handler, calls), area by area as the app adds them."""
    deps = ast.parse((KBTU / "deps.py").read_text(encoding="utf-8"))
    consts = {t.id: n.value.value for n in deps.body if isinstance(n, ast.Assign) and isinstance(n.value, ast.Constant)
              for t in n.targets if isinstance(t, ast.Name)}   # MATCH_SCORE_ROUTE = "/api/..."
    init = ast.parse((KBTU / "routes" / "__init__.py").read_text(encoding="utf-8"))
    areas = next(n.value.elts for n in init.body if isinstance(n, ast.Assign) and n.targets[0].id == "AREAS")
    out = []
    for a in areas:
        tree = ast.parse((KBTU / "routes" / f"{a.id}.py").read_text(encoding="utf-8"))
        out += _area(tree, f"routes/{a.id}.py", consts)
    return out


if __name__ == "__main__":
    want = sys.argv[1] if len(sys.argv) > 1 else ""
    for method, path, where, name, calls in routes():
        if want in path or want in name:
            print(f"{method:6} {path}  {where}  {name}" + (f" → {', '.join(calls)}" if calls else ""))
