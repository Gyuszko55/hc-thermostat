"""0.90.2 (outside review of 0.90.1): HC Lite takes another thermometer by itself only when the relay holds exactly
one – with several (an outdoor one too) a wrong pick would heat on, so it has no reading then."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = (ROOT / "guard" / "shelly" / "hc_lite.js").read_text("ascii")


def _tid(temps: list[int], set_id: int) -> int:
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    fn = re.search(r"function tempId\(\) \{.*?\n\}\n", SRC, re.S).group(0)
    script = f"""
let C = {{ sensor_id: {set_id} }}, st = {{}}, T = {json.dumps(temps)};
function up() {{ return 1000; }}
function isObj(id, obj, idx) {{ return T.indexOf(id) >= 0; }}
{fn}
console.log(tempId());
"""
    res = subprocess.run([node, "-e", script], capture_output=True, text=True, timeout=30)
    assert res.returncode == 0, res.stderr
    return int(res.stdout.strip())


def test_one_thermometer_is_taken_several_are_not():
    assert _tid([202], 202) == 202  # the set one is a thermometer
    assert _tid([202], 200) == 202  # a fresh pairing renumbered: the only one is taken
    assert _tid([202, 205], 200) == -1  # two (an outdoor one too): no reading rather than a wrong one
    assert _tid([], 200) == -1


def test_the_minified_script_carries_it():
    assert "if (n === 1) st.tid = one;" in (ROOT / "guard" / "shelly" / "hc_lite.min.js").read_text("ascii")
