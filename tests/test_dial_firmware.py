"""The M5 Dial's display logic (#144): esphome/m5dial/bigair_feed.h, tested in C++.

Builds tests/dial/test_feed.cpp with the host compiler and runs it. Skipped where
there's no C++ compiler; CI's Ubuntu runner has g++.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
HEADER_DIR = ROOT / "esphome" / "m5dial"
TEST_SRC = ROOT / "tests" / "dial" / "test_feed.cpp"


def test_feed_logic(tmp_path: Path) -> None:
    cxx = shutil.which("c++") or shutil.which("g++") or shutil.which("clang++")
    if cxx is None:
        pytest.skip("no C++ compiler")
    exe = tmp_path / "test_feed"
    subprocess.run(
        [cxx, "-std=c++17", "-Wall", "-Wextra", "-Werror", f"-I{HEADER_DIR}", str(TEST_SRC),
         "-o", str(exe)],
        check=True,
    )  # fmt: skip
    result = subprocess.run([str(exe)], capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stdout
    assert result.stdout.strip() == "ok"
