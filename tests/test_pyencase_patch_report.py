"""Проверки JSON-отчёта для обратной связи агенту."""

import hashlib
import json
from pathlib import Path

from pyencase._cli import _build_arg_parser
from pyencase._codeform import unpack_code


def _context_patch(path: Path, body: str) -> Path:
    patch = path / "changes.patch"
    patch.write_text(
        "diff --git a/app.py b/app.py\n"
        "--- a/app.py\n+++ b/app.py\n@@\n" + body,
        encoding="utf-8",
        newline="",
    )
    return patch


def test_unpack_code_writes_structured_ambiguity_report(tmp_path: Path):
    project = tmp_path / "project"
    project.mkdir()
    original = "value = 1\nprint(value)\nvalue = 1\n"
    (project / "app.py").write_text(original, encoding="utf-8")
    patch = _context_patch(tmp_path, "-value = 1\n+value = 2\n")
    report_path = tmp_path / "patch-report.json"

    assert unpack_code(patch, project, report_path=report_path) == 1

    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["schema"] == "pyencase.patch-report.v1"
    assert report["status"] == "rejected"
    assert report["format"] == "context_diff"
    assert report["patch_sha256"] == hashlib.sha256(patch.read_bytes()).hexdigest()
    assert report["diagnostics"][0]["code"] == "ambiguous_match"
    assert report["diagnostics"][0]["path"] == "app.py"
    assert report["diagnostics"][0]["matching_lines"] == [1, 3]
    assert (project / "app.py").read_text(encoding="utf-8") == original


def test_unpack_code_writes_successful_dry_run_report(tmp_path: Path):
    project = tmp_path / "project"
    project.mkdir()
    target = project / "app.py"
    target.write_text("value = 1\n", encoding="utf-8")
    patch = _context_patch(tmp_path, "-value = 1\n+value = 2\n")
    report_path = tmp_path / "patch-report.json"

    assert unpack_code(patch, project, dry_run=True, report_path=report_path) == 0

    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["status"] == "dry_run_passed"
    assert report["format"] == "context_diff"
    assert report["patch_sha256"] == hashlib.sha256(patch.read_bytes()).hexdigest()
    assert report["files"] == [
        {"operation": "UPDATE", "old_path": "app.py", "new_path": "app.py"}
    ]
    assert report["diagnostics"] == []
    assert target.read_text(encoding="utf-8") == "value = 1\n"


def test_unpack_code_writes_partial_line_hints(tmp_path: Path):
    project = tmp_path / "project"
    project.mkdir()
    original = "def calculate():\n    marker = 1\n    return 2\n"
    (project / "app.py").write_text(original, encoding="utf-8")
    patch = _context_patch(
        tmp_path,
        " def calculate():\n-    marker = 1\n+    marker = 10\n-    return 1\n+    return 10\n",
    )
    report_path = tmp_path / "patch-report.json"

    assert unpack_code(patch, project, report_path=report_path) == 1

    report = json.loads(report_path.read_text(encoding="utf-8"))
    diagnostic = report["diagnostics"][0]
    assert diagnostic["code"] == "context_not_found"
    assert diagnostic["path"] == "app.py"
    assert diagnostic["line_hints"] == [2]
    assert (project / "app.py").read_text(encoding="utf-8") == original


def test_unpack_code_parser_accepts_report_path():
    parser = _build_arg_parser()
    args = parser.parse_args(["unpack_code", "changes.patch", "project", "--report", "report.json"])
    assert args.report == Path("report.json")
