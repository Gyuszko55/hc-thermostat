"""M2a (2026-12-09): the golden master – the decision core replayed through simulated days (every control, every
emitter) and, where present, recorded real days, compared step by step with what the code gave when the recordings
were made (tools/replay.py). A change of the core that changes a decision fails here; re-record only on purpose:

    python tools/replay.py synth          # tests/data/replay/
    python tools/replay.py real           # /share/hc-replay/golden/ (private, not in the repository)
"""

from __future__ import annotations

import importlib.util
import os
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location("hc_replay", Path(__file__).resolve().parents[1] / "tools" / "replay.py")
rp = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rp)

REAL = Path(os.environ.get("HC_REPLAY_DIR", str(rp.REAL_DIR)))
REAL_DAYS = sorted((REAL / "real").glob("*.json.gz")) if (REAL / "real").is_dir() else []


@pytest.mark.parametrize("name", sorted(rp.SCENARIOS))
def test_synthetic_day_decides_as_recorded(name):
    golden = rp.read(rp.SYNTH_DIR / f"{name}.jsonl.gz")
    assert rp.first_difference(golden, rp.run_scenario(name)) is None


def test_every_scenario_has_a_golden_file():
    assert sorted(p.name.split(".")[0] for p in rp.SYNTH_DIR.glob("*.jsonl.gz")) == sorted(rp.SCENARIOS)


@pytest.mark.skipif(not REAL_DAYS, reason="no recorded real days here (they stay out of the repository)")
@pytest.mark.parametrize("day", REAL_DAYS, ids=lambda p: p.name.split(".")[0])
def test_real_day_decides_as_recorded(day):
    golden = REAL / "golden" / day.name.replace(".json.gz", ".jsonl.gz")
    assert golden.exists(), f"no golden file for {day.name}"
    assert rp.first_difference(rp.read(golden), rp.run_real(day)) is None


def test_difference_is_reported():
    a = [{"_t": "x", "reason": "regulating", "output": True}]
    assert rp.first_difference(a, a) is None
    assert rp.first_difference(a, [{"_t": "x", "reason": "regulating", "output": False}]) == "step 0 (x): output"
    assert rp.first_difference(a, a + a) == "length 1 != 2"
    assert rp.plain(0.1 + 0.2) == 0.3
