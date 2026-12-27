from pathlib import Path

import pytest

from bountyboy.theme_lab import CASES, matrix, transition


def test_control_cases():
    for token in (None, "incorrect", "sample"):
        assert transition("off", False, token, True) == "light"
        assert transition("off", True, token, False) == "dark"
        assert transition("context", True, token, False) == "light"
        assert transition("token", True, token, True) == ("dark" if token == "sample" else "light")


def test_actual_capture():
    path = Path(__file__).resolve().parents[1] / "release-check-20261226/dashboard/theme-capture-only-39182.xml"
    if not path.is_file():
        pytest.skip("Local Burp capture unavailable")
    rows = matrix(path)
    assert rows.keys() == CASES.keys()
    assert all(row["CSRF-002"] == "UNKNOWN" for row in rows.values())
    assert rows["/lab/protected/theme"] == rows["/lab/ignored/theme"]
    assert rows["/lab/context/theme"] == rows["/lab/unprotected/theme"]
