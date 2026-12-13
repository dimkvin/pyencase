"""Полный цикл передачи рабочего дерева через CLI, Git и GNU patch."""

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ENTRYPOINT = Path(__file__).resolve().parents[1] / "__main__.py"


def _git(project: Path, *args: str) -> bytes:
    return subprocess.check_output(["git", "-c", "core.autocrlf=false", *args], cwd=project)


def _pyencase(project: Path, *args: str, expected_code: int = 0) -> str:
    result = subprocess.run(
        [sys.executable, str(ENTRYPOINT), *args],
        cwd=project,
        capture_output=True,
        check=False,
        env={**os.environ, "PYTHONIOENCODING": "utf-8"},
    )
    assert result.returncode == expected_code, (result.stdout, result.stderr)
    return result.stdout.decode("utf-8")


@pytest.mark.parametrize("patch_format", ["git_diff", "context_diff"])
def test_snapshot_to_patch_report(tmp_path: Path, patch_format: str):
    project = tmp_path / "project"
    project.mkdir()
    _git(project, "init", "-q")
    target = project / "app.py"
    target.write_bytes(b"def value():\r\n    return 0")
    _git(project, "add", "app.py")
    _git(project, "-c", "user.name=Tests", "-c", "user.email=tests@example.invalid",
         "-c", "commit.gpgSign=false", "commit", "-qm", "Initial")
    before = b"def value():\r\n    return 1"
    after = b"def value():\r\n    return 2"
    target.write_bytes(before)

    snapshot = tmp_path / "project_dump.txt"
    _pyencase(project, "pack_code", ".", str(snapshot))
    dump = snapshot.read_bytes()
    assert b"WORKTREE_DIRTY: yes\n" in dump
    metadata = b"FILE: app.py\nLINE_ENDING: CRLF\nEOF_NEWLINE: no\n"
    assert metadata in dump
    _separator, snapshot_source = dump.split(metadata, 1)[1].split(b"\n", 1)
    assert snapshot_source == before

    patch = tmp_path / "changes.patch"
    if patch_format == "git_diff":
        agent = tmp_path / "agent"
        agent.mkdir()
        _git(agent, "init", "-q")
        (agent / "app.py").write_bytes(snapshot_source)
        _git(agent, "add", "app.py")
        (agent / "app.py").write_bytes(snapshot_source.replace(b"return 1", b"return 2"))
        patch.write_bytes(_git(agent, "diff", "--unified=3"))
    else:
        context, old = snapshot_source.split(b"\r\n")
        patch.write_bytes(
            b"diff --git a/app.py b/app.py\n--- a/app.py\n+++ b/app.py\n@@\n"
            + b" " + context + b"\n-" + old + b"\n+    return 2\n"
        )

    report = tmp_path / "report.json"
    default_report = patch.with_name("changes.patch.report.json")
    args = ("unpack_code", str(patch), ".")
    expected_hash = hashlib.sha256(patch.read_bytes()).hexdigest()
    stale = before.replace(b"return 1", b"return 9")
    for mode, status, original, expected, code in (
        (("--dry-run",), "rejected", stale, stale, 1),
        (("--dry-run",), "dry_run_passed", before, before, 0),
        ((), "applied", before, after, 0),
    ):
        target.write_bytes(original)
        if status == "rejected":
            output = _pyencase(project, *args, *mode, expected_code=code)
            assert str(default_report) in output
            data = json.loads(default_report.read_text(encoding="utf-8"))
        else:
            _pyencase(project, *args, *mode, "--report", str(report))
            data = json.loads(report.read_text(encoding="utf-8"))
        assert data["schema"] == "pyencase.patch-report.v1"
        assert data["status"] == status
        assert data["format"] == patch_format
        assert data["patch_sha256"] == expected_hash
        assert data["files"] == [{"operation": "UPDATE", "old_path": "app.py", "new_path": "app.py"}]
        assert bool(data["diagnostics"]) == (status == "rejected")
        assert target.read_bytes() == expected
        if status == "rejected":
            feedback_path = tmp_path / "feedback.md"
            feedback_args = ("patch_feedback", str(patch), str(default_report), "--output", str(feedback_path))
            output = _pyencase(project, *feedback_args)
            assert str(feedback_path) in output
            feedback = feedback_path.read_text(encoding="utf-8")
            assert expected_hash in feedback
            assert "-    return 1" in feedback
            assert "Текущий исходник:" not in feedback
            _pyencase(project, *feedback_args, expected_code=1)
            assert feedback_path.read_text(encoding="utf-8") == feedback
            (project / "config.py").write_text("private = 1\nshown = 2\n", encoding="utf-8")
            output = _pyencase(
                project, *feedback_args[:-2], "--context", "app.py", "2", "2", "--context", "config.py", "2", "2",
            )
            _, app_context, config_context = output.split("Текущий исходник:")
            assert "app.py, строки 2–2" in app_context
            assert "без перевода строки" in app_context
            assert "\n    return 9\n" in app_context
            assert "def value" not in app_context
            assert "config.py, строки 2–2" in config_context
            assert "\nshown = 2\n" in config_context
            assert "private" not in config_context

    assert not list(project.glob("*.rej"))


@pytest.mark.parametrize("patch_format", ["git_diff", "context_diff"])
def test_unicode_separator_stays_inside_patch_line(tmp_path: Path, patch_format: str):
    project = tmp_path / "project"
    project.mkdir()
    target = project / "app.py"
    before = 'value = "before\u2028@@literal"\n'.encode()
    after = before.replace(b"before", b"after")
    target.write_bytes(before)
    patch = tmp_path / "changes.patch"
    if patch_format == "git_diff":
        _git(project, "init", "-q")
        _git(project, "add", "app.py")
        target.write_bytes(after)
        patch.write_bytes(_git(project, "diff", "--unified=3"))
        target.write_bytes(before)
    else:
        patch.write_bytes(
            b"diff --git a/app.py b/app.py\n--- a/app.py\n+++ b/app.py\n@@\n"
            + b"-" + before + b"+" + after
        )
    report_path = tmp_path / "report.json"

    _pyencase(project, "unpack_code", str(patch), "--dry-run", "--report", str(report_path))
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["status"] == "dry_run_passed"
    assert report["format"] == patch_format
    assert target.read_bytes() == before

    _pyencase(project, "unpack_code", str(patch))
    assert target.read_bytes() == after
