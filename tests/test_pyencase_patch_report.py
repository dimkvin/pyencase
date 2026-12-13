"""Проверки JSON-отчёта для обратной связи агенту."""

import hashlib
import json
import subprocess
from codecs import BOM_UTF8
from pathlib import Path

import pytest

from pyencase import _codeform
from pyencase._cli import _build_arg_parser
from pyencase._codeform import patch_feedback, unpack_code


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


@pytest.mark.parametrize("verbose", [False, True])
def test_unified_report_names_the_failed_file_and_hunk(tmp_path: Path, capsys, verbose):
    project = tmp_path / "project"
    project.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=project, check=True)
    first = project / "app.py"
    first.write_bytes(b"value = 1\n")
    target = project / "пример.py"
    middle = b"".join(f"# line {number}\r\n".encode() for number in range(12))
    initial = b"first = 1\r\n" + middle + b"marker = 1\r\nlast = 1"
    target.write_bytes(initial)
    git = ["git", "-c", "core.autocrlf=false"]
    subprocess.run([*git, "add", "."], cwd=project, check=True)
    first.write_bytes(b"value = 2\n")
    target.write_bytes(initial.replace(b" = 1", b" = 2"))
    patch = tmp_path / "changes.patch"
    patch.write_bytes(subprocess.check_output([*git, "diff", "--unified=3"], cwd=project))
    first.write_bytes(b"value = 1\n")
    stale = initial.replace(b"last = 1", b"last = 9")
    target.write_bytes(stale)
    report_path = tmp_path / "report.json"

    assert unpack_code(patch, project, report_path=report_path, verbose=verbose) == 1

    report = json.loads(report_path.read_text(encoding="utf-8"))
    hunk, summary = report["diagnostics"]
    assert report["status"] == "rejected"
    assert hunk["code"] == "hunk_not_applicable"
    assert hunk["reason"] == "context_not_found"
    assert hunk["path"] == target.name
    assert hunk["hunk"] == 2
    assert hunk["expected_line"] > 1
    assert hunk["matching_lines"] == []
    assert hunk["line_hints"] == [14]
    assert summary["code"] == "patch_not_applicable"
    assert "Hunk #2 FAILED" in summary["message"]
    assert target.read_bytes() == stale
    assert first.read_bytes() == b"value = 1\n"

    capsys.readouterr()
    assert patch_feedback(patch, report_path) == 0
    feedback = capsys.readouterr().out
    assert "-last = 1" in feedback
    assert '"line_hints":[14]' in feedback
    assert "-first = 1" not in feedback
    assert "-value = 1" not in feedback
    assert "Hunk #2 FAILED" not in feedback
    assert "checking file" not in feedback
    assert "The text leading up" not in feedback


@pytest.mark.parametrize(("operation", "verb"), [("rename", "renamed"), ("copy", "copied")])
def test_unified_report_uses_original_source_for_failed_moves(tmp_path: Path, capsys, operation, verb):
    project = tmp_path / "project"
    project.mkdir()
    git = ["git", "-C", str(project), "-c", "core.autocrlf=false"]
    subprocess.run([*git, "init", "-q"], check=True)
    source = project / "old file.txt"
    destination = project / "new file.txt"
    original = b"old = True\n" + b"stable line\n" * 20
    source.write_bytes(original)
    subprocess.run([*git, "add", "."], check=True)
    subprocess.run(
        [*git, "-c", "user.name=Tests", "-c", "user.email=tests@example.invalid",
         "-c", "commit.gpgSign=false", "commit", "-qm", "Initial"],
        check=True,
    )
    if operation == "rename":
        source.unlink()
    destination.write_bytes(original.replace(b"old = True", b"old = False"))
    subprocess.run([*git, "add", "-A"], check=True)
    patch_data = subprocess.check_output([*git, "diff", "--cached", "--find-copies-harder"])
    assert f"{operation} from old file.txt\n".encode() in patch_data
    patch = tmp_path / "changes.patch"
    patch.write_bytes(patch_data)
    destination.unlink()
    stale = original.replace(b"old = True", b"old = None")
    source.write_bytes(stale)
    report_path = tmp_path / "report.json"

    assert unpack_code(patch, project, report_path=report_path) == 1

    hunk, summary = json.loads(report_path.read_text(encoding="utf-8"))["diagnostics"]
    assert hunk["code"] == "hunk_not_applicable"
    assert hunk["reason"] == "context_not_found"
    assert hunk["path"] == "old file.txt"
    assert hunk["hunk"] == 1
    assert f"({verb} from old file.txt)" in summary["message"]
    assert source.read_bytes() == stale
    assert not destination.exists()
    capsys.readouterr()

    assert patch_feedback(patch, report_path) == 0

    feedback = capsys.readouterr().out
    assert "-old = True" in feedback
    assert "old = None" not in feedback


@pytest.mark.parametrize(
    ("source", "expected_reason", "matches", "hints"),
    [
        (b"marker\r\nlast", "exact_match_rejected", [1], [1, 2]),
        (b"marker\r\nlast\r\n", "context_not_found", [], [1]),
        (b"marker\nlast", "context_not_found", [], [2]),
    ],
)
def test_unified_report_compares_line_endings(
    tmp_path: Path, monkeypatch, source, expected_reason, matches, hints,
):
    patch = tmp_path / "changes.patch"
    patch.write_bytes(
        b"diff --git a/app.py b/app.py\n--- a/app.py\n+++ b/app.py\n@@ -1,2 +1 @@\n"
        b"-marker\r\n-last\n\\ No newline at end of file\n+replacement\r\n"
    )
    (tmp_path / "app.py").write_bytes(source)
    report_path = tmp_path / "report.json"
    failed = subprocess.CompletedProcess([], 1, b"checking file app.py\nHunk #1 FAILED at 1.\n", b"")
    monkeypatch.setattr(_codeform, "_run_gnu_patch", lambda *args, **kwargs: failed)

    assert unpack_code(patch, tmp_path, dry_run=True, report_path=report_path) == 1

    diagnostic = json.loads(report_path.read_text(encoding="utf-8"))["diagnostics"][0]
    assert diagnostic["reason"] == expected_reason
    assert diagnostic["matching_lines"] == matches
    assert diagnostic["line_hints"] == hints


@pytest.mark.parametrize(
    "stdout",
    [
        b"checking file app.py\nHunk #1 FAILED at 7.\nUnexpected output\n",
        b"Unexpected output\n",
        b"can't find file to patch at input line 4\nUnexpected output\n",
    ],
)
def test_unified_report_distinguishes_ambiguity_and_falls_back(tmp_path: Path, monkeypatch, capsys, stdout):
    patch = tmp_path / "changes.patch"
    patch.write_bytes(
        b"diff --git a/app.py b/app.py\n--- a/app.py\n+++ b/app.py\n@@ -1 +1 @@\n-old\n+new\n"
    )
    (tmp_path / "app.py").write_bytes(b"old\nother\nold\n")
    report_path = tmp_path / "report.json"
    failed = subprocess.CompletedProcess([], 1, stdout, b"")
    monkeypatch.setattr(_codeform, "_run_gnu_patch", lambda *args, **kwargs: failed)

    assert unpack_code(patch, tmp_path, dry_run=True, report_path=report_path) == 1

    diagnostics = json.loads(report_path.read_text(encoding="utf-8"))["diagnostics"]
    assert diagnostics[-1] == {"code": "patch_not_applicable", "message": stdout.decode().strip()}
    if stdout.startswith(b"checking file"):
        assert diagnostics[0]["reason"] == "ambiguous_match"
        assert diagnostics[0]["expected_line"] == 7
        assert diagnostics[0]["matching_lines"] == [1, 3]
    else:
        assert len(diagnostics) == 1
    capsys.readouterr()

    assert patch_feedback(patch, report_path) == 0
    assert "Unexpected output" in capsys.readouterr().out


def test_unified_report_identifies_path_conflicts_without_writing(tmp_path: Path, capsys):
    project = tmp_path / "project"
    project.mkdir()
    git = ["git", "-C", str(project), "-c", "core.autocrlf=false"]
    subprocess.run([*git, "init", "-q"], check=True)
    unchanged = project / "a.txt"
    missing = project / "missing file.txt"
    occupied = project / "new file.txt"
    before = b"before\n"
    unchanged.write_bytes(before)
    missing.write_bytes(before)
    subprocess.run([*git, "add", "."], check=True)
    for path in (unchanged, missing, occupied):
        path.write_bytes(b"after\n")
    subprocess.run([*git, "add", "-N", occupied.name], check=True)
    patch = tmp_path / "changes.patch"
    patch.write_bytes(subprocess.check_output([*git, "diff", "--unified=3"]))
    unchanged.write_bytes(before)
    missing.unlink()
    occupied.write_bytes(b"local contents\n")
    report_path = tmp_path / "report.json"

    assert unpack_code(patch, project, report_path=report_path) == 1

    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["status"] == "rejected"
    assert [(item["code"], item.get("path")) for item in report["diagnostics"]] == [
        ("source_file_missing", missing.name),
        ("destination_file_exists", occupied.name),
        ("patch_not_applicable", None),
    ]
    assert unchanged.read_bytes() == before
    assert not missing.exists()
    assert occupied.read_bytes() == b"local contents\n"
    capsys.readouterr()

    assert patch_feedback(patch, report_path) == 0

    feedback = capsys.readouterr().out
    assert "source_file_missing" in feedback
    assert "destination_file_exists" in feedback
    assert "local contents" not in feedback


@pytest.mark.parametrize(
    ("headers", "body", "existing", "code"),
    [
        ("--- a/app.py\n+++ b/app.py\n", "-old\n+new\n", False, "source_file_missing"),
        ("new file mode 100644\n--- /dev/null\n+++ b/app.py\n", "+new\n", True, "destination_file_exists"),
    ],
)
def test_context_report_identifies_path_conflicts(tmp_path: Path, capsys, headers, body, existing, code):
    target = tmp_path / "app.py"
    if existing:
        target.write_bytes(b"local contents\n")
    patch = tmp_path / "changes.patch"
    patch.write_text("diff --git a/app.py b/app.py\n" + headers + "@@\n" + body, encoding="utf-8")
    report_path = tmp_path / "report.json"

    assert unpack_code(patch, tmp_path, report_path=report_path) == 1

    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["status"] == "rejected"
    assert report["format"] == "context_diff"
    (diagnostic,) = report["diagnostics"]
    assert diagnostic["code"] == code
    assert diagnostic["path"] == "app.py"
    assert target.exists() == existing
    if existing:
        assert target.read_bytes() == b"local contents\n"
    capsys.readouterr()

    assert patch_feedback(patch, report_path) == 0

    feedback = capsys.readouterr().out
    assert code in feedback
    assert "local contents" not in feedback


def test_context_feedback_selects_the_failed_hunk(tmp_path: Path, capsys):
    (tmp_path / "app.py").write_text("first = 1\nlast = 9\n", encoding="utf-8")
    patch = _context_patch(tmp_path, "-first = 1\n+first = 2\n@@\n-last = 1\n+last = 2\n")
    report_path = tmp_path / "report.json"
    assert unpack_code(patch, tmp_path, dry_run=True, report_path=report_path) == 1
    capsys.readouterr()

    assert patch_feedback(patch, report_path) == 0

    feedback = capsys.readouterr().out
    assert '"hunks":[2]' in feedback
    assert "@@\n-last = 1\n+last = 2\n" in feedback
    assert "-first = 1" not in feedback


@pytest.mark.parametrize(
    ("opening", "closing", "hunk", "patch_format"),
    [
        (b"```diff\n", b"```\n", b"@@\n", "context_diff"),
        (b"~~~patch\r\n", b"~~~\r\n", b"@@ -1,2 +1,2 @@\n", "git_diff"),
        (BOM_UTF8, b"", b"@@ -1,2 +1,2 @@\n", "git_diff"),
        (BOM_UTF8 + b"```diff\n", b"```\n", b"@@\n", "context_diff"),
    ],
)
def test_chat_patch_hash_and_feedback_preserve_copied_text(
    tmp_path: Path, capsys, opening, closing, hunk, patch_format,
):
    target = tmp_path / "app.py"
    target.write_bytes(b"```\nstale\n")
    body = b"diff --git a/app.py b/app.py\n--- a/app.py\n+++ b/app.py\n" + hunk + b" ```\n-old\n+new\n"
    patch_data = opening + body + closing
    patch = tmp_path / "from-chat.patch"
    patch.write_bytes(patch_data)
    report_path = tmp_path / "report.json"

    assert unpack_code(patch, tmp_path, dry_run=True, report_path=report_path) == 1

    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["status"] == "rejected"
    assert report["format"] == patch_format
    assert report["patch_sha256"] == hashlib.sha256(patch_data).hexdigest()
    assert target.read_bytes() == b"```\nstale\n"
    capsys.readouterr()
    assert patch_feedback(patch, report_path) == 0
    assert " ```\n-old\n+new\n````\n" in capsys.readouterr().out

    target.write_bytes(b"```\nold\n")
    assert unpack_code(patch, tmp_path, dry_run=True) == 0
    assert target.read_bytes() == b"```\nold\n"
    assert unpack_code(patch, tmp_path) == 0
    assert target.read_bytes() == b"```\nnew\n"


@pytest.mark.parametrize(
    ("suffix", "message"),
    [(b"", "не закрыт"), (b"```\n```diff\nmore content\n```\n", "ещё один блок")],
)
def test_unpack_code_does_not_apply_partial_markdown_block(tmp_path: Path, suffix, message):
    target = tmp_path / "app.py"
    target.write_bytes(b"old\n")
    patch = tmp_path / "from-chat.patch"
    patch.write_bytes(
        b"```diff\ndiff --git a/app.py b/app.py\n--- a/app.py\n+++ b/app.py\n"
        b"@@ -1 +1 @@\n-old\n+new\n" + suffix
    )

    assert unpack_code(patch, tmp_path) == 1

    assert target.read_bytes() == b"old\n"
    report = json.loads((tmp_path / "from-chat.patch.report.json").read_text(encoding="utf-8"))
    assert report["diagnostics"][0]["code"] == "invalid_patch"
    assert message in report["diagnostics"][0]["message"]


@pytest.mark.parametrize(
    ("status", "correct_hash", "exit_code", "message"),
    [
        ("rejected", False, 1, "SHA-256 патча не совпадает"),
        ("apply_failed", True, 1, "сначала проверь рабочее дерево"),
        ("rejected", True, 0, "не указывает однозначный фрагмент"),
    ],
)
def test_feedback_does_not_guess_a_fragment(tmp_path: Path, capsys, status, correct_hash, exit_code, message):
    patch = _context_patch(tmp_path, "-old\n+new\n")
    report_path = tmp_path / "report.json"
    report_path.write_text(json.dumps({
        "schema": "pyencase.patch-report.v1",
        "status": status,
        "patch_sha256": hashlib.sha256(patch.read_bytes()).hexdigest() if correct_hash else "incorrect",
        "diagnostics": [{"code": "invalid_patch", "message": "Broken patch"}],
    }), encoding="utf-8")

    assert patch_feedback(patch, report_path) == exit_code

    feedback = capsys.readouterr().out
    assert message in feedback
    assert "-old" not in feedback


@pytest.mark.parametrize(
    ("selection", "message"),
    [
        (("app.py", "0", "1"), "должны быть положительными"),
        (("app.py", "1", "3"), "выходит за конец файла"),
        (("../app.py", "1", "1"), "недопустимый компонент пути"),
    ],
)
def test_feedback_rejects_invalid_context(tmp_path: Path, monkeypatch, capsys, selection, message):
    (tmp_path / "app.py").write_text("stale\n", encoding="utf-8")
    patch = _context_patch(tmp_path, "-old\n+new\n")
    report_path = tmp_path / "report.json"
    assert unpack_code(patch, tmp_path, dry_run=True, report_path=report_path) == 1
    capsys.readouterr()
    monkeypatch.chdir(tmp_path)
    output = tmp_path / "feedback.md"

    assert patch_feedback(
        patch, report_path, output_path=output, context=("app.py", "1", "1"), contexts=(selection,),
    ) == 1

    assert message in capsys.readouterr().out
    assert not output.exists()


def test_default_report_is_not_created_on_success(tmp_path: Path):
    target = tmp_path / "app.py"
    target.write_text("old\n", encoding="utf-8")
    patch = _context_patch(tmp_path, "-old\n+new\n")
    report = tmp_path / "changes.patch.report.json"

    assert unpack_code(patch, tmp_path, dry_run=True) == 0
    assert not report.exists()
    assert unpack_code(patch, tmp_path) == 0
    assert not report.exists()
    assert target.read_text(encoding="utf-8") == "new\n"


def test_default_report_does_not_overwrite_existing_file(tmp_path: Path):
    (tmp_path / "app.py").write_text("stale\n", encoding="utf-8")
    patch = _context_patch(tmp_path, "-old\n+new\n")
    first_report = tmp_path / "changes.patch.report.json"
    first_report.write_text("previous contents", encoding="utf-8")

    assert unpack_code(patch, tmp_path) == 1

    assert first_report.read_text(encoding="utf-8") == "previous contents"
    second_report = tmp_path / "changes.patch.report.2.json"
    assert json.loads(second_report.read_text(encoding="utf-8"))["status"] == "rejected"


def test_default_report_does_not_create_a_file_reserved_by_patch(tmp_path: Path):
    (tmp_path / "app.py").write_text("stale\n", encoding="utf-8")
    patch = _context_patch(
        tmp_path,
        "-old\n+new\n"
        "diff --git a/changes.patch.report.json b/changes.patch.report.json\n"
        "new file mode 100644\n--- /dev/null\n+++ b/changes.patch.report.json\n@@\n+new file\n",
    )

    assert unpack_code(patch, tmp_path, dry_run=True) == 1

    assert not (tmp_path / "changes.patch.report.json").exists()
    report = tmp_path / "changes.patch.report.2.json"
    assert json.loads(report.read_text(encoding="utf-8"))["status"] == "rejected"


def test_default_report_is_written_after_apply_failure(tmp_path: Path, monkeypatch):
    (tmp_path / "app.py").write_text("old\n", encoding="utf-8")
    patch = _context_patch(tmp_path, "-old\n+new\n")
    results = iter([
        subprocess.CompletedProcess([], 0, b"", b""),
        subprocess.CompletedProcess([], 1, b"", b"write failed"),
    ])
    monkeypatch.setattr(_codeform, "_run_gnu_patch", lambda *args, **kwargs: next(results))

    assert unpack_code(patch, tmp_path) == 1

    report = tmp_path / "changes.patch.report.json"
    data = json.loads(report.read_text(encoding="utf-8"))
    assert data["status"] == "apply_failed"
    assert data["diagnostics"] == [{"code": "patch_apply_failed", "message": "write failed"}]
