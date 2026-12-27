"""Import saved Burp XML from the disposable loopback theme exercises."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree.ElementTree import ParseError

from . import theme_checkpoint, theme_lab, theme_release, theme_report


def _json(data):
    return (json.dumps(data, indent=2) + "\n").encode("utf-8")


def _build(paths, stage):
    release = theme_release.release()
    pairs = []
    entries = []
    seen = set()
    for path in paths:
        grouped = theme_lab.grouped_review(path, include_evidence=True)
        evidence = grouped["evidence"]
        digest = evidence["sha256"]
        if digest in seen:
            raise ValueError(f"Duplicate XML capture at {path.name}")
        seen.add(digest)
        archive = stage / f"capture-{digest}.json"
        archive.write_bytes(_json(grouped))
        pairs.append((path, archive))
        entries.append({
            "source": path.name, "sha256": digest, "archive": archive.name,
            "items": len(evidence["items"]), "posts": len(grouped["post_assessments"]),
            "skipped": [i["position"] for i in evidence["items"] if i["state"] == "skipped"],
        })
    if not pairs:
        raise ValueError("Provide at least one local lab XML export")
    # Replay the saved JSON through the same checks used by the journal CLI.
    sessions = theme_checkpoint.preview(pairs)
    if any(session["bundle"] != release["sha256"] for session in sessions):
        raise ValueError("Lab definitions changed during import")
    report = theme_report.report(sessions)
    (stage / "queue.json").write_bytes(_json(theme_checkpoint.queue(sessions)))
    (stage / "report.json").write_bytes(_json(report))
    (stage / "report.md").write_bytes((theme_report.markdown(report) + "\n").encode("utf-8"))
    manifest = {
        "format": "theme-import-v1", "bundle": release["sha256"],
        "captures": entries, "summary": report["summary"],
        "files": {p.name: sha256(p.read_bytes()).hexdigest() for p in sorted(stage.iterdir())},
    }
    (stage / "manifest.json").write_bytes(_json(manifest))
    return manifest


def import_xml(paths, output, *, verify=False):
    """Publish a complete new directory or verify the exact earlier output."""
    if output.is_symlink() or (output.exists() and not output.is_dir()):
        raise ValueError("Expected a regular output directory")
    if verify and not output.is_dir():
        raise ValueError("No saved import to verify")
    with TemporaryDirectory(dir=output.parent) as scratch:
        stage = Path(scratch) / "import"
        stage.mkdir()
        manifest = _build(paths, stage)
        if output.exists() or verify:
            for file in stage.iterdir():
                prior = output / file.name
                if (prior.is_symlink() or not prior.is_file()
                        or prior.stat().st_size != file.stat().st_size
                        or prior.read_bytes() != file.read_bytes()):
                    raise ValueError(f"Missing or different {file.name}. Use a new output directory.")
            return {"status": "verified", **manifest}
        stage.rename(output)
    return {"status": "created", **manifest}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--xml", type=Path, action="append", required=True, help="One export per session")
    parser.add_argument("--out", type=Path, required=True, help="New private directory or an earlier import")
    parser.add_argument("--verify", action="store_true", help="Require an existing matching import")
    args = parser.parse_args()
    try:
        result = import_xml(args.xml, args.out, verify=args.verify)
    except (ValueError, OSError, ParseError, RecursionError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
