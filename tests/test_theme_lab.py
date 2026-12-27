from pathlib import Path

import pytest

from bountyboy.theme_lab import CASES, grouped_review, matrix, transition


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
    explained = matrix(path, explain=True)
    for route, row in explained.items():
        assert route not in row["XML-MATCHES"]
        for other in row["XML-MATCHES"]:
            assert route in explained[other]["XML-MATCHES"]
        assert row["REVIEW-CANDIDATE"] == rows[route]["REVIEW-CANDIDATE"]
        assert "token validation" in row["XML-LIMITS"]
        reason = row["XML-REVIEW-REASON"]
        if row["REVIEW-CANDIDATE"] == "TRUE":
            assert "only the theme field" in reason
        elif row["TOKEN-FIELD"] == "TRUE":
            assert "lab_token" in reason
        else:
            assert "X-CSRF-Token" in reason
    assert rows.keys() == CASES.keys()
    assert all(row["CSRF-002"] == "UNKNOWN" for row in rows.values())
    assert rows["/lab/protected/theme"] == rows["/lab/ignored/theme"]
    assert rows["/lab/context/theme"] == rows["/lab/unprotected/theme"]
    assert {path for path, row in rows.items() if row["REVIEW-CANDIDATE"] == "TRUE"} == {
        "/lab/unprotected/theme", "/lab/context/theme",
    }


def test_theme_review_requires_all_demo_evidence():
    from bountyboy.csrf_lab import ROOT, _observations
    from bountyboy.playbooks import load_playbook

    book = load_playbook(ROOT / "playbooks/csrf/theme.yaml")
    labels = ["lab.theme.dark-returned", "lab.theme.no-token", "lab.request.session", "lab.response.session"]
    assert _observations(book, labels, {})["REVIEW-CANDIDATE"] == "TRUE"
    for missing in labels:
        partial = [label for label in labels if label != missing]
        assert _observations(book, partial, {})["REVIEW-CANDIDATE"] == "FALSE"

@pytest.mark.parametrize("encoded", [True, False])
def test_without_form_declaration(tmp_path, encoded):
    from base64 import b64decode, b64encode
    from xml.etree import ElementTree as ET

    original = Path(__file__).resolve().parents[1] / "release-check-20261226/dashboard/theme-capture-only-39182.xml"
    if not original.is_file():
        pytest.skip("Local Burp capture unavailable")
    root = ET.parse(original)
    for item in root.findall("item"):
        if item.findtext("path") not in CASES:
            continue
        for kind in ("request", "response"):
            node = item.find(kind)
            raw = b64decode(node.text)
            if kind == "response" and item.findtext("method") == "GET":
                head = raw.partition(b"\r\n\r\n")[0]
                lines = [line for line in head.split(b"\r\n") if not line.lower().startswith(b"content-length:")]
                raw = b"\r\n".join(lines) + b"\r\nContent-Length: 2\r\n\r\n{}"
            node.set("base64", str(encoded).lower())
            node.text = b64encode(raw).decode() if encoded else raw.decode().replace("\r\n", "\n")
    copy = tmp_path / "ordinary.xml"
    root.write(copy)
    rows = matrix(copy)
    baseline = matrix(original)
    for path, row in rows.items():
        assert row["REVIEW-CANDIDATE"] == baseline[path]["REVIEW-CANDIDATE"]
        assert row["CSRF-002"] == "UNKNOWN"


def test_matching_evidence_uses_whole_messages(tmp_path):
    from base64 import b64decode, b64encode
    from xml.etree import ElementTree as ET

    original = Path(__file__).resolve().parents[1] / "release-check-20261226/dashboard/theme-browser-092337.xml"
    if not original.is_file():
        pytest.skip("Local Burp capture unavailable")
    rows = matrix(original, explain=True)
    for a, b in (("protected", "ignored"), ("unprotected", "context")):
        first, second = f"/lab/{a}/theme", f"/lab/{b}/theme"
        assert rows[first]["XML-MATCHES"] == [second]
        assert rows[second]["XML-MATCHES"] == [first]
    assert rows["/lab/header/theme"]["XML-MATCHES"] == []
    report = grouped_review(original)
    assert [g["endpoints"] for g in report["shortlist"]] == [
        ["/lab/unprotected/theme", "/lab/context/theme"]
    ]
    groups = report["shortlist"] + report["other_groups"]
    assert len(groups) == 3
    assert sorted(route for g in groups for route in g["endpoints"]) == sorted(CASES)
    assert all(g["why"] and g["enforcement"] == "UNKNOWN" for g in groups)

    root = ET.parse(original)
    item = next(i for i in root.findall("item") if i.findtext("path") == "/lab/ignored/theme"
                and i.findtext("method") == "POST")
    node = item.find("request")
    raw = b64decode(node.text)
    node.text = b64encode(raw.replace(b"\r\n\r\n", b"\r\nX-Demo: changed\r\n\r\n", 1)).decode()
    copy = tmp_path / "different.xml"
    root.write(copy)
    changed = matrix(copy, explain=True)
    assert changed["/lab/ignored/theme"]["XML-MATCHES"] == []
    assert changed["/lab/protected/theme"]["XML-MATCHES"] == []
    assert changed["/lab/ignored/theme"]["REVIEW-CANDIDATE"] == rows["/lab/ignored/theme"]["REVIEW-CANDIDATE"]
    assert len(grouped_review(copy)["other_groups"]) == 3


def test_checklist_follows_messages_without_policy_or_route_names(tmp_path):
    from base64 import b64decode, b64encode
    from xml.etree import ElementTree as ET

    original = Path(__file__).resolve().parents[1] / "release-check-20261226/dashboard/theme-browser-092337.xml"
    if not original.is_file():
        pytest.skip("Local Burp capture unavailable")
    report = grouped_review(original)
    groups = report["shortlist"] + report["other_groups"]
    assert all(group["checklist"] for group in groups)
    aliases = {route: f"/lab/route-{index}/theme" for index, route in enumerate(CASES)}
    root = ET.parse(original)
    for item in root.findall("item"):
        route = item.findtext("path")
        alias = aliases[route]
        for key in ("path", "url"):
            node = item.find(key)
            node.text = node.text.replace(route, alias)
        for key in ("request", "response"):
            node = item.find(key)
            raw = b64decode(node.text).replace(route.encode(), alias.encode())
            node.text = b64encode(raw).decode()
    copy = tmp_path / "aliases.xml"
    root.write(copy)
    for group in groups:
        group["endpoints"] = [aliases[route] for route in group["endpoints"]]
    assert grouped_review(copy) == report


def test_xml_discovery_stays_on_loopback(tmp_path):
    from xml.etree import ElementTree as ET

    root = ET.Element("items")
    for url, route in (("http://127.0.0.1:39182/", "/"), ("http://127.0.0.1:39183/demo", "/demo")):
        item = ET.SubElement(root, "item")
        ET.SubElement(item, "path").text = route
        ET.SubElement(item, "url").text = url
    xml = tmp_path / "scope.xml"
    ET.ElementTree(root).write(xml)
    with pytest.raises(ValueError, match="No loopback"):
        grouped_review(xml)
    item.find("url").text = "http://127.0.0.1:39182/demo"
    ET.SubElement(item, "method").text = "GET"
    ET.SubElement(item, "status").text = "200"
    ET.ElementTree(root).write(xml)
    report = grouped_review(xml, include_evidence=True)
    assert report["evidence"]["items"][-1]["state"] == "missing"
    assert report["unresolved"]["/demo"]["REVIEW-CANDIDATE"] == "UNKNOWN"


@pytest.mark.parametrize("capture,baseline", [
    ("theme-browser-092337", "theme-browser-092337-checklists"),
    ("palette-browser-100018", "palette-browser-100018"),
])
def test_xml_only_replay_preserves_checklists(capture, baseline):
    import json

    folder = Path(__file__).resolve().parents[1] / "release-check-20261226/dashboard"
    xml = folder / f"{capture}.xml"
    report = folder / f"{baseline}.json"
    if not xml.is_file() or not report.is_file():
        pytest.skip("Local capture or reference report unavailable")

    def by_route(data):
        return {
            route: (group["review"], group["checklist"], sorted(group["endpoints"]))
            for section in ("shortlist", "other_groups")
            for group in data[section]
            for route in group["endpoints"]
        }

    assert by_route(grouped_review(xml)) == by_route(json.loads(report.read_text()))


def test_mixed_capture_preserves_repeated_positions():
    xml = Path(__file__).resolve().parents[1] / "release-check-20261226/dashboard/theme-mixed-105641.xml"
    if not xml.is_file():
        pytest.skip("Local mixed capture unavailable")
    report = grouped_review(xml)
    assert report["repeated_exchanges"] == {
        "/lab/context/theme": {"GET": [10], "POST": [11, 12]},
        "/lab/unprotected/theme": {"GET": [4], "POST": [5, 14]},
    }
    groups = report["shortlist"] + report["other_groups"]
    assert len(groups) == 3
    assert sorted(route for group in groups for route in group["endpoints"]) == sorted(CASES)
    assert [group["endpoints"] for group in report["shortlist"]] == [
        ["/lab/unprotected/theme", "/lab/context/theme"]
    ]


def test_conflicting_repeat_preserved(tmp_path):
    from xml.etree import ElementTree as ET

    root = ET.Element("items")
    for value in ("first", "second"):
        item = ET.SubElement(root, "item")
        for name, text in (("url", "http://127.0.0.1:39182/demo"), ("path", "/demo"),
                           ("method", "POST"), ("status", "200")):
            ET.SubElement(item, name).text = text
        ET.SubElement(item, "request", base64="false").text = f"POST /demo HTTP/1.1\nX-Demo: {value}\n\n{{}}"
        ET.SubElement(item, "response", base64="false").text = "HTTP/1.1 200 OK\n\n{}"
    path = tmp_path / "conflict.xml"
    ET.ElementTree(root).write(path)
    result = grouped_review(path, include_evidence=True)
    row = result["unresolved"]["/demo"]
    assert "Conflicting POST exchanges" in row["XML-ISSUES"]
    assert row["XML-POSITIONS"] == {"POST": [1, 2]}
    assert result["evidence"]["items"][1]["changed"] == ["request_headers"]
    assert result["shortlist"] == []


def test_real_conflict_capture():
    from hashlib import sha256

    xml = Path(__file__).resolve().parents[1] / "release-check-20261226/dashboard/theme-phase1-125244.xml"
    if not xml.is_file():
        pytest.skip("Local mixed conflict export unavailable")
    report = grouped_review(xml, include_evidence=True)
    assert report["evidence"]["sha256"] == sha256(xml.read_bytes()).hexdigest()
    items = report["evidence"]["items"]
    assert [i["position"] for i in items] == list(range(1, 16))
    assert items[11]["repeat_of"] == 11
    assert items[12]["state"] == "skipped"
    assert items[13]["differs_from"] == 5
    assert "request_body" in items[13]["changed"]
    assert items[14]["status"] == "400"
    assert "unresolved" not in report
    assert [g["posts"] for g in report["shortlist"]] == [[5, 11, 12]]
    assert [a["post"] for a in report["unknown_posts"]] == [15]
    assert [(a["get"], a["post"], a["review"]) for a in report["post_assessments"]] == [
        (2, 3, "FALSE"), (4, 5, "TRUE"), (6, 7, "FALSE"), (8, 9, "FALSE"),
        (10, 11, "TRUE"), (10, 12, "TRUE"), (4, 14, "FALSE"), (8, 15, "UNKNOWN"),
    ]
    assert "beyond" in report["post_assessments"][-2]["why"]
    assert "400" in report["unknown_posts"][0]["why"]


def test_malformed_item_isolated_from_valid_route(tmp_path):
    from xml.etree import ElementTree as ET

    root = ET.Element("items")
    for route, method, body in (("/good", "GET", "{}"), ("/good", "POST", '{"theme":"dark"}'),
                                ("/bad", "POST", "{}")):
        item = ET.SubElement(root, "item")
        for key, text in (("path", route), ("method", method), ("status", "200"),
                          ("url", "http://127.0.0.1:39182" + route)):
            ET.SubElement(item, key).text = text
        ET.SubElement(item, "request", base64="false").text = f"{method} {route} HTTP/1.1\n\n{body}"
        ET.SubElement(item, "response", base64="false").text = "HTTP/1.1 200 OK\n\n" + body
    item.find("response").text = "broken"
    path = tmp_path / "mixed.xml"
    ET.ElementTree(root).write(path)
    report = grouped_review(path, include_evidence=True)
    assert report["evidence"]["items"][2]["state"] == "unreadable"
    assert report["unresolved"]["/bad"]["REVIEW-CANDIDATE"] == "UNKNOWN"
    assert report["other_groups"][0]["endpoints"] == ["/good"]
    assert matrix(path)["/good"]["REQUEST-TOKEN"] == "FALSE"

def test_post_order(tmp_path):
    from xml.etree import ElementTree as ET

    root = ET.Element("items")
    for method, status in [("POST", "200"), ("GET", "200"), ("POST", "200"),
                           ("GET", "500"), ("POST", "200"), ("GET", "200"), ("POST", "200")]:
        item = ET.SubElement(root, "item")
        for key, value in dict(url="http://127.0.0.1:39182/paint", path="/paint", method=method, status=status).items():
            ET.SubElement(item, key).text = value
        body = '{"theme":"dark"}' if method == "POST" else "{}"
        ET.SubElement(item, "request", base64="false").text = (
            f"{method} /paint HTTP/1.1\nCookie: bb_theme=example\n\n{body}")
        ET.SubElement(item, "response", base64="false").text = (
            f"HTTP/1.1 {status} Demo\nSet-Cookie: bb_theme=example\n\n{body}")
    path = tmp_path / "order.xml"
    ET.ElementTree(root).write(path)
    report = grouped_review(path, include_evidence=True)
    assert [(a["get"], a["review"]) for a in report["post_assessments"]] == [
        (None, "UNKNOWN"), (2, "TRUE"), (4, "UNKNOWN"), (6, "TRUE")]
    assert report["shortlist"][0]["posts"] == [3, 7]
    assert matrix(path)["/paint"]["POST-ASSESSMENTS"][5]["REVIEW-CANDIDATE"] == "UNKNOWN"
    assert report["profile"]["books"]["csrf-theme"] == 3


@pytest.mark.parametrize("key,value", [
    ("books", {}), ("history", ["1 stale"]), ("questions", ["BAD"]),
    ("observations", ["BAD"]), ("limitations", []),
])
def test_profile_rejects_drift(key, value):
    from bountyboy import theme_lab as lab

    books = [lab.load_playbook(lab.ROOT / "playbooks/csrf" / name)
             for name in ("lab.yaml", "theme.yaml", "theme-checklist.yaml")]
    profile = lab._profile(*books)
    for ref in profile["references"] + profile["fixtures"]:
        assert (lab.ROOT / ref.split("::")[0]).is_file()
    with pytest.raises(ValueError):
        lab._validate_profile({**profile, key: value}, *books)


def test_studio_profile_reuse():
    import json
    from hashlib import sha256
    from xml.etree import ElementTree as ET

    folder = Path(__file__).resolve().parents[1] / "release-check-20261226/dashboard"
    studio = folder / "studio-140411.xml"
    first = folder / "theme-phase1-125244.xml"
    if not studio.exists() or not first.exists():
        pytest.skip("Private Burp exports unavailable")
    before = studio.read_bytes()
    baseline = grouped_review(first, include_evidence=True)
    report = grouped_review(studio, include_evidence=True)
    assert report["profile"] == baseline["profile"]
    assert report["evidence"]["sha256"] == sha256(before).hexdigest()
    assert studio.read_bytes() == before
    assert len(report["evidence"]["items"]) == 8
    assert not report["unknown_posts"]
    assert [g["posts"] for g in report["shortlist"]] == [[4, 8]]
    assert report["shortlist"][0]["checklist"] == baseline["shortlist"][0]["checklist"]
    items = ET.fromstring(before).findall("item")
    original = {a["route"] for a in baseline["post_assessments"]}
    assert len(report["post_assessments"]) == 4
    for a in report["post_assessments"]:
        assert a["route"] not in original
        assert a["enforcement"] == "UNKNOWN"
        assert a["get"] == a["post"] - 1
        for index in (a["get"], a["post"]):
            item = items[index - 1]
            assert item.findtext("path") == a["route"]
            assert b"x-lab-request-id" not in _studio_response(item).lower()
        assert json.loads(_studio_response(items[a["post"] - 1]).split(b"\r\n\r\n", 1)[1]) == {"theme": "dark"}


def _studio_response(item):
    from base64 import b64decode

    return b64decode(item.findtext("response"), validate=True)
