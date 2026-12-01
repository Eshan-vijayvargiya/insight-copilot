"""Runs the JavaScript chart unit tests (tests/js) with Node, when Node is installed."""
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.skipif(not shutil.which("node"), reason="Node.js not installed")
def test_svg_chart_unit_tests_pass():
    r = subprocess.run(["node", "--test", str(ROOT / "tests" / "js" / "chart.test.mjs")], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-2000:]
