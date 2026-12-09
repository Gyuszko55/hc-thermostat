"""M0 (2026-12-09): the module boundaries of modules.toml (docs/MODULES.md).

- every source file belongs to exactly one module, and every mapped file exists;
- an import from one module into another it may not use is either a listed exception or a failure;
- a listed exception that no longer happens fails too, so the list only shrinks and stays true;
- the decision core (core/) imports no Home Assistant and nothing outside core/.
Nothing here runs HC; it only reads the source files.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "hc_module_map", Path(__file__).resolve().parent.parent / "tools" / "module_map.py")
mm = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mm)


def test_every_file_mapped_once_and_exists():
    data = mm.load_map()
    owner = mm.module_of(data)  # raises on a file listed twice
    missing = sorted(set(mm.source_files()) - set(owner))
    assert not missing, f"not in modules.toml: {missing}"
    # the dial card (frontend/) has a repository of its own and is not part of the public tree
    gone = sorted(f for f in owner if not (mm.ROOT / f).is_file()
                  and not (f.startswith("frontend/") and not (mm.ROOT / "frontend").is_dir()))
    assert not gone, f"in modules.toml but not on disk: {gone}"


def test_allow_lists_name_real_modules():
    data = mm.load_map()
    keys = set(data["modules"])
    for key, mod in data["modules"].items():
        assert set(mod["allow"]) <= keys, f"{key}: unknown module in allow"
        assert key not in mod["allow"], f"{key}: allows itself"


def test_no_new_boundary_violation():
    data = mm.load_map()
    now = set(mm.violations(data))
    listed = set(data["exceptions"]["imports"])
    new = sorted(now - listed)
    assert not new, ("new import across a module boundary (see docs/MODULES.md – move the code or change the map):\n"
                     + "\n".join(new))


def test_exceptions_still_true():
    data = mm.load_map()
    stale = sorted(set(data["exceptions"]["imports"]) - set(mm.violations(data)))
    assert not stale, ("these exceptions no longer happen – remove them from modules.toml "
                       "(python tools/module_map.py --write):\n" + "\n".join(stale))


def test_core_stays_independent():
    assert mm.core_outside_imports() == []
