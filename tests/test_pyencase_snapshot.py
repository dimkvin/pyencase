"""Проверки паспорта текстового снимка и диагностики Context Diff."""

import re
import subprocess
from pathlib import Path

from pyencase._codeform import pack_code, unpack_code


def _git(cwd: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, check=False)


def _init_repo(path: Path, *, commit: bool = True) -> tuple[Path, str, str | None]:
    path.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(["git", "init", str(path)], capture_output=True, check=False)
    assert result.returncode == 0, result.stderr.decode(errors="replace")
    _git(path, "config", "user.name", "Pyencase Tests")
    _git(path, "config", "user.email", "pyencase-tests@example.invalid")
    (path / "app.py").write_text("value = 1\n", encoding="utf-8")
    if commit:
        assert _git(path, "add", "app.py").returncode == 0
        assert _git(path, "commit", "-m", "initial").returncode == 0
    branch = _git(path, "branch", "--show-current").stdout.decode().strip()
    head_result = _git(path, "rev-parse", "--verify", "HEAD")
    head = head_result.stdout.decode().strip() if head_result.returncode == 0 else None
    return path, branch, head


def _snapshot_value(text: str, key: str) -> str:
    match = re.search(rf"^{re.escape(key)}: (.+)$", text, re.MULTILINE)
    assert match, f"Не найдено поле {key} в снимке"
    return match.group(1)


def test_pack_code_writes_git_passport_and_stable_snapshot_id(tmp_path: Path):
    project, branch, head = _init_repo(tmp_path / "project")
    first = tmp_path / "first.txt"
    second = tmp_path / "second.txt"

    assert pack_code(project, first) == 0
    assert pack_code(project, second) == 0
    first_text = first.read_text(encoding="utf-8")
    second_text = second.read_text(encoding="utf-8")

    assert _snapshot_value(first_text, "GIT_BRANCH") == branch
    assert _snapshot_value(first_text, "GIT_HEAD") == head
    assert _snapshot_value(first_text, "WORKTREE_DIRTY") == "no"
    snapshot_id = _snapshot_value(first_text, "SNAPSHOT_ID")
    assert re.fullmatch(r"sha256:[0-9a-f]{64}", snapshot_id)
    assert _snapshot_value(second_text, "SNAPSHOT_ID") == snapshot_id


def test_pack_code_marks_tracked_and_untracked_changes_dirty(tmp_path: Path):
    project, _branch, _head = _init_repo(tmp_path / "project")
    (project / "app.py").write_text("value = 2\n", encoding="utf-8")
    (project / "new.py").write_text("new_value = True\n", encoding="utf-8")
    dump = tmp_path / "snapshot.txt"

    assert pack_code(project, dump) == 0
    text = dump.read_text(encoding="utf-8")
    assert _snapshot_value(text, "WORKTREE_DIRTY") == "yes"
    assert "value = 2" in text
    assert "FILE: new.py\n" in text


def test_pack_code_excludes_existing_snapshot_output_from_dirty_state(tmp_path: Path):
    project, _branch, _head = _init_repo(tmp_path / "project")
    dump = project / "project_dump.txt"

    assert pack_code(project, dump) == 0
    assert pack_code(project, dump) == 0
    text = dump.read_text(encoding="utf-8")
    assert _snapshot_value(text, "WORKTREE_DIRTY") == "no"
    assert "FILE: project_dump.txt\n" not in text


def test_pack_code_marks_unborn_repository(tmp_path: Path):
    project, branch, head = _init_repo(tmp_path / "project", commit=False)
    assert head is None
    dump = tmp_path / "snapshot.txt"

    assert pack_code(project, dump) == 0
    text = dump.read_text(encoding="utf-8")
    assert _snapshot_value(text, "GIT_BRANCH") == (branch or "UNBORN")
    assert _snapshot_value(text, "GIT_HEAD") == "UNBORN"
    assert _snapshot_value(text, "WORKTREE_DIRTY") == "yes"


def test_snapshot_id_changes_when_included_file_changes(tmp_path: Path):
    project, _branch, _head = _init_repo(tmp_path / "project")
    first = tmp_path / "first.txt"
    second = tmp_path / "second.txt"

    assert pack_code(project, first) == 0
    (project / "app.py").write_text("value = 99\n", encoding="utf-8")
    assert pack_code(project, second) == 0
    assert _snapshot_value(first.read_text(encoding="utf-8"), "SNAPSHOT_ID") != _snapshot_value(
        second.read_text(encoding="utf-8"), "SNAPSHOT_ID"
    )


def _context_patch(tmp_path: Path, body: str) -> Path:
    patch = tmp_path / "changes.patch"
    patch.write_text(
        "diff --git a/app.py b/app.py\n--- a/app.py\n+++ b/app.py\n@@\n" + body,
        encoding="utf-8",
        newline="",
    )
    return patch


def test_context_diff_reports_ambiguous_match_line_numbers(tmp_path: Path, capsys):
    project = tmp_path / "project"
    project.mkdir()
    target = project / "app.py"
    original = "value = 1\nprint(value)\nvalue = 1\n"
    target.write_text(original, encoding="utf-8")
    patch = _context_patch(tmp_path, "-value = 1\n+value = 2\n")

    assert unpack_code(patch, project) == 1
    output = capsys.readouterr().out
    assert "строки начала: 1, 3" in output
    assert target.read_text(encoding="utf-8") == original


def test_context_diff_reports_partial_line_hints_when_context_is_stale(tmp_path: Path, capsys):
    project = tmp_path / "project"
    project.mkdir()
    target = project / "app.py"
    original = "def calculate():\n    marker = 1\n    return 2\n"
    target.write_text(original, encoding="utf-8")
    patch = _context_patch(
        tmp_path,
        " def calculate():\n-    marker = 1\n+    marker = 10\n-    return 1\n+    return 10\n",
    )

    assert unpack_code(patch, project) == 1
    output = capsys.readouterr().out
    assert "Отдельные удаляемые строки встречаются на строках: 2" in output
    assert target.read_text(encoding="utf-8") == original
