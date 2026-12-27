from base64 import b64encode
import json
from xml.etree import ElementTree as ET

import pytest

from bountyboy.theme_lab import CASES, ORIGIN, matrix, transition


def test_control_cases():
    for token in (None, "incorrect", "sample"):
        assert transition("off", False, token, True) == "light"
        assert transition("off", True, token, False) == "dark"
        assert transition("context", True, token, False) == "light"
        assert transition("token", True, token, True) == ("dark" if token == "sample" else "light")


def test_matrix_uses_receipts(tmp_path):
    xml = ET.Element("items")
    path = tmp_path / "exercise.xml"
    for route in CASES:
        for method in ("GET", "POST"):
            item = ET.SubElement(xml, "item")
            for key, value in (("method", method), ("path", route), ("url", ORIGIN + route)):
                ET.SubElement(item, key).text = value
            data = {"token": None}
            if method == "POST":
                data = dict(fixture="bb-theme-v1", path=route, theme="dark", anonymous="light",
                            missing="light", incorrect="light", session=True, field=False, header=False,
                            origin=True, referer=True, fetch="same-origin", same_site="Lax")
            raw = b"HTTP/1.0 200 OK\r\nSet-Cookie: bb_theme=example\r\n\r\n" + json.dumps(data).encode()
            ET.SubElement(item, "response", base64="true").text = b64encode(raw).decode()
    path.write_bytes(ET.tostring(xml))
    assert all(row["CSRF-002"] == "TRUE" for row in matrix(path).values())
    xml.remove(xml[-1])
    path.write_bytes(ET.tostring(xml))
    with pytest.raises(ValueError, match="five"):
        matrix(path)
