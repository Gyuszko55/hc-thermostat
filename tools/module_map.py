"""M0 (2026-12-09): the module map of HC Thermostat (modules.toml) and the imports that cross it.

    python tools/module_map.py             # summary: files per module, rule-breaking imports
    python tools/module_map.py --list      # every rule-breaking import, one per line ("importer -> imported")
    python tools/module_map.py --write     # write today's rule-breaking imports into [exceptions] of modules.toml

The test tests/test_module_boundaries.py uses the same functions. Read only, except --write.
"""

from __future__ import annotations

import ast
import re
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MAP = ROOT / "modules.toml"
PKG = "custom_components/hc_thermostat"
CORE = f"{PKG}/core"
# Where every source file must be mapped.
PY_DIRS = (PKG, "hcd/hcd")
JS_DIRS = (f"{PKG}/www", "frontend", "guard/shelly")
# Outside imports the decision core may not use (it must run without Home Assistant).
CORE_FORBIDDEN = ("homeassistant", "aiohttp", "voluptuous")


def load_map(path: Path = MAP) -> dict:
    with open(path, "rb") as fh:
        return tomllib.load(fh)


def module_of(data: dict) -> dict[str, str]:
    """file path -> module key; a file listed twice raises."""
    out: dict[str, str] = {}
    for key, mod in data["modules"].items():
        for f in mod["files"]:
            if f in out:
                raise ValueError(f"{f} is in both {out[f]} and {key}")
            out[f] = key
    return out


def source_files() -> list[str]:
    files: list[str] = []
    for d in PY_DIRS:
        files += [p.relative_to(ROOT).as_posix() for p in (ROOT / d).rglob("*.py") if "__pycache__" not in p.parts]
    for d in JS_DIRS:
        files += [p.relative_to(ROOT).as_posix() for p in (ROOT / d).glob("*.js")]
    return sorted(files)


def _as_file(base: str, parts: list[str]) -> str | None:
    """A dotted path under directory `base` -> the .py file (or package __init__) it names, if it exists."""
    path = "/".join([base, *parts]) if parts else base
    if (ROOT / f"{path}.py").is_file():
        return f"{path}.py"
    if (ROOT / path / "__init__.py").is_file():
        return f"{path}/__init__.py"
    return None


def imports_of(rel: str) -> tuple[list[str], list[str]]:
    """(repository files this Python file imports, top-level outside package names it imports)."""
    tree = ast.parse((ROOT / rel).read_text(encoding="utf-8"), filename=rel)
    here = Path(rel).parent.as_posix()
    found: set[str] = set()
    outside: set[str] = set()

    def add(base: str, dotted: str, names: list[str]) -> None:
        parts = [p for p in dotted.split(".") if p]
        target = _as_file(base, parts)
        hit = False
        for n in names:  # `from .core import supervisor` names a module
            sub = _as_file(base, [*parts, n])
            if sub:
                found.add(sub)
                hit = True
        if target and (not hit or not target.endswith("__init__.py")):
            found.add(target)

    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            names = [a.name for a in node.names]
            if node.level:
                base = Path(here)
                for _ in range(node.level - 1):
                    base = base.parent
                add(base.as_posix(), node.module or "", names)
            elif node.module and node.module.split(".")[0] == "hc_core":
                add(CORE, node.module.partition(".")[2], names)
            elif node.module:
                outside.add(node.module.split(".")[0])
        elif isinstance(node, ast.Import):
            for a in node.names:
                top, _, rest = a.name.partition(".")
                if top == "hc_core":
                    add(CORE, rest, [])
                else:
                    outside.add(top)
    found.discard(rel)
    return sorted(found), sorted(outside)


def violations(data: dict) -> list[str]:
    """Imports from one module into another it may not use ("importer -> imported")."""
    owner = module_of(data)
    out: list[str] = []
    for rel, mod in sorted(owner.items()):
        if not rel.endswith(".py") or not (ROOT / rel).is_file():
            continue
        allow = set(data["modules"][mod]["allow"])
        for dep in imports_of(rel)[0]:
            dm = owner.get(dep)
            if dm and dm != mod and dm not in allow:
                out.append(f"{rel} -> {dep}")
    return out


def core_outside_imports() -> list[str]:
    """Files of the decision core (core/) that import Home Assistant (or another forbidden package) or reach out of core/."""
    bad: list[str] = []
    for p in sorted((ROOT / CORE).glob("*.py")):
        rel = p.relative_to(ROOT).as_posix()
        deps, outside = imports_of(rel)
        bad += [f"{rel} -> {o}" for o in outside if o in CORE_FORBIDDEN]
        bad += [f"{rel} -> {d}" for d in deps if not d.startswith(f"{CORE}/")]
    return bad


def summary(data: dict) -> str:
    owner = module_of(data)
    viol = violations(data)
    lines = []
    for key, mod in data["modules"].items():
        files = mod["files"]
        py = sum(f.endswith(".py") for f in files)
        n = sum(v.split(" -> ")[0] in files for v in viol)
        lines.append(f"{mod['name_hu']:<40} {py:>3} py  {len(files) - py:>2} js   {n:>3} kivétel")
    lines.append(f"{'összesen':<40} {sum(f.endswith('.py') for f in owner):>3} py  "
                 f"{sum(f.endswith('.js') for f in owner):>2} js   {len(viol):>3} kivétel")
    return "\n".join(lines)


def write_exceptions(viol: list[str], path: Path = MAP) -> None:
    text = path.read_text(encoding="utf-8")
    body = "imports = [\n" + "".join(f'  "{v}",\n' for v in viol) + "]\n"
    new, n = re.subn(r"imports = \[.*?\]\n", lambda _m: body, text, count=1, flags=re.S)
    if n != 1:
        raise SystemExit("modules.toml: no [exceptions] imports list")
    path.write_text(new, encoding="utf-8")


def main(argv: list[str]) -> int:
    data = load_map()
    if "--write" in argv:
        write_exceptions(violations(data))
        data = load_map()
    if "--list" in argv:
        print("\n".join(violations(data)))
        return 0
    print(summary(data))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
