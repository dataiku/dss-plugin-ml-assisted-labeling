"""Check DSS plugin archive safeguards."""

import json
import shutil
import subprocess
import sys
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]


def test_packaging_uses_committed_manifest(tmp_path):
    """Build from the committed snapshot and reject uncommitted metadata changes."""
    project = tmp_path
    make = ["make", "PYTHON=" + sys.executable]
    shutil.copyfile(ROOT / "Makefile", project / "Makefile")
    manifest_path = project / "plugin.json"
    manifest = {"id": "plugin-id", "version": "5.0.0", "meta": {"label": "Test plugin"}}
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    (project / "tests").mkdir()
    (project / "tests/sample.txt").write_text("excluded from archive")
    subprocess.run(["git", "init", "-q"], cwd=project, check=True)
    subprocess.run(["git", "add", "Makefile", "plugin.json", "tests"], cwd=project, check=True)
    subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                    "commit", "-qm", "fixture"], cwd=project, check=True)

    dist = project / "dist"
    (project / "release_info.json").write_text("keep")
    package = subprocess.run(make + ["plugin"], cwd=project, text=True, capture_output=True)
    assert package.returncode == 0, package.stdout + package.stderr
    with ZipFile(dist / "dss-plugin-plugin-id-5.0.0.zip") as archive:
        assert json.loads(archive.read("plugin.json")) == manifest
        release_info = json.loads(archive.read("release_info.json"))
        assert release_info["last_commit_id"] == subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=project, text=True).strip()
        assert "tests/sample.txt" not in archive.namelist()
    assert (project / "release_info.json").read_text() == "keep"
    (dist / "sentinel").write_text("keep")
    manifest["version"] = "5.1.0"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    assert subprocess.run(make + ["plugin"], cwd=project, capture_output=True).returncode != 0
    assert (dist / "sentinel").read_text() == "keep"
    assert (project / "release_info.json").read_text() == "keep"
