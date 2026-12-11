"""Проверки Git-снимка проекта и применения стандартных unified diff-патчей."""

import json
import subprocess
from pathlib import Path

import pytest

from pyencase._cli import _build_arg_parser
from pyencase._codeform import pack_code, unpack_code


def _git(cwd: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, check=False)


def _init_repo(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(["git", "init", str(path)], capture_output=True, check=False)
    assert result.returncode == 0, result.stderr.decode(errors="replace")
    _git(path, "config", "user.name", "Pyencase Tests")
    _git(path, "config", "user.email", "pyencase-tests@example.invalid")
    return path


def test_pack_code_uses_git_files_and_gitignore(tmp_path: Path):
    project = _init_repo(tmp_path / "project")
    (project / ".gitignore").write_text("ignored.txt\ncache/\n", encoding="utf-8")
    (project / "tracked.py").write_text("version = 1\n", encoding="utf-8")
    (project / "no-final-newline.txt").write_text("last line", encoding="utf-8")
    (project / "crlf.txt").write_bytes(b"first\r\nsecond\r\n")
    (project / "ignored.txt").write_text("secret\n", encoding="utf-8")
    (project / "cache").mkdir()
    (project / "cache" / "ignored.py").write_text("ignored = True\n", encoding="utf-8")
    assert _git(project, "add", ".gitignore", "tracked.py").returncode == 0

    # Снимок читает рабочее дерево, а не содержимое index/staging area.
    (project / "tracked.py").write_text("version = 2\n", encoding="utf-8")
    (project / "new.py").write_text("created = True\n", encoding="utf-8")
    dump = tmp_path / "project_dump.txt"

    assert pack_code(project, dump) == 0
    text = dump.read_text(encoding="utf-8")
    assert text.startswith("PYENCASE SNAPSHOT: 1\n")
    assert "FILE: tracked.py\n" in text
    assert "version = 2" in text
    assert "last line\n" in text  # только разделитель, не содержимое файла
    assert "FILE: new.py\n" in text
    assert "FILE: no-final-newline.txt\nLINE_ENDING: NONE\nEOF_NEWLINE: no\n" in text
    assert "FILE: crlf.txt\nLINE_ENDING: CRLF\nEOF_NEWLINE: yes\n" in text
    assert "FILE: ignored.txt\n" not in text
    assert "FILE: cache/ignored.py\n" not in text
    assert "FILES: 5\n" in text  # .gitignore, tracked.py, two extra text files, new.py


def test_pack_code_excludes_existing_output_file(tmp_path: Path):
    project = _init_repo(tmp_path / "project")
    (project / "app.py").write_text("app = True\n", encoding="utf-8")
    dump = project / "snapshot.txt"
    dump.write_text("old snapshot\n", encoding="utf-8")

    assert pack_code(project, dump) == 0
    text = dump.read_text(encoding="utf-8")
    assert "FILE: app.py\n" in text
    assert "FILE: snapshot.txt\n" not in text


def test_pack_code_uses_paths_relative_to_requested_subdirectory(tmp_path: Path):
    repo = _init_repo(tmp_path / "repo")
    (repo / "outside.py").write_text("outside = True\n", encoding="utf-8")
    sub = repo / "subproject"
    sub.mkdir()
    (sub / "inside.py").write_text("inside = True\n", encoding="utf-8")
    assert _git(repo, "add", ".").returncode == 0
    dump = tmp_path / "snapshot.txt"

    assert pack_code(sub, dump) == 0
    text = dump.read_text(encoding="utf-8")
    assert "FILE: inside.py\n" in text
    assert "FILE: outside.py\n" not in text


def test_pack_code_does_not_initialize_git_implicitly(tmp_path: Path):
    project = tmp_path / "not-a-repo"
    project.mkdir()
    (project / "app.py").write_text("app = True\n", encoding="utf-8")

    assert pack_code(project, tmp_path / "snapshot.txt") == 1
    assert not (project / ".git").exists()


def test_pack_code_rejects_non_utf8_text_file(tmp_path: Path):
    project = _init_repo(tmp_path / "project")
    (project / "legacy.txt").write_bytes(b"\xff\xfe")
    assert pack_code(project, tmp_path / "snapshot.txt") == 1


def test_unpack_code_applies_modification_addition_and_deletion(tmp_path: Path):
    project = tmp_path / "project"
    project.mkdir()
    (project / "app.py").write_text("old = True\n", encoding="utf-8")
    (project / "remove.txt").write_text("remove me\n", encoding="utf-8")
    patch = tmp_path / "changes.patch"
    patch.write_text(
        "diff --git a/app.py b/app.py\n"
        "--- a/app.py\n"
        "+++ b/app.py\n"
        "@@ -1 +1 @@\n"
        "-old = True\n"
        "+new = True\n"
        "diff --git a/added.txt b/added.txt\n"
        "new file mode 100644\n"
        "--- /dev/null\n"
        "+++ b/added.txt\n"
        "@@ -0,0 +1 @@\n"
        "+added\n"
        "diff --git a/remove.txt b/remove.txt\n"
        "deleted file mode 100644\n"
        "--- a/remove.txt\n"
        "+++ /dev/null\n"
        "@@ -1 +0,0 @@\n"
        "-remove me\n",
        encoding="utf-8",
    )

    assert unpack_code(patch, project) == 0
    assert (project / "app.py").read_text(encoding="utf-8") == "new = True\n"
    assert (project / "added.txt").read_text(encoding="utf-8") == "added\n"
    assert not (project / "remove.txt").exists()


def test_unpack_code_dry_run_checks_without_writing(tmp_path: Path):
    project = tmp_path / "project"
    project.mkdir()
    (project / "app.py").write_text("old = True\n", encoding="utf-8")
    patch = tmp_path / "changes.patch"
    patch.write_text(
        "diff --git a/app.py b/app.py\n"
        "--- a/app.py\n+++ b/app.py\n"
        "@@ -1 +1 @@\n-old = True\n+new = True\n",
        encoding="utf-8",
    )

    assert unpack_code(patch, project, dry_run=True) == 0
    assert (project / "app.py").read_text(encoding="utf-8") == "old = True\n"


def test_unpack_code_reports_touched_files_in_verbose_mode(tmp_path: Path, capsys):
    project = tmp_path / "project"
    project.mkdir()
    (project / "app.py").write_text("old = True\n", encoding="utf-8")
    patch = tmp_path / "changes.patch"
    patch.write_text(
        "diff --git a/app.py b/app.py\n"
        "--- a/app.py\n+++ b/app.py\n"
        "@@ -1 +1 @@\n-old = True\n+new = True\n",
        encoding="utf-8",
    )

    assert unpack_code(patch, project, dry_run=True, verbose=True) == 0
    assert "UPDATE app.py" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("a/old.txt", "a/new.txt"),
        ("a/old name.txt", "a/new name.txt"),
        ("a/old name.txt", "a/новое имя.txt"),
        ("a/старое имя.txt", "a/new name.txt"),
        ("folder b/old file.txt", "folder b/new file.txt"),
    ],
)
def test_unpack_code_applies_git_rename(tmp_path: Path, old: str, new: str):
    source = _init_repo(tmp_path / "source")
    (source / old).parent.mkdir(parents=True)
    (source / old).write_text("same content\n", encoding="utf-8")
    assert _git(source, "add", old).returncode == 0
    assert _git(source, "commit", "-m", "initial").returncode == 0
    assert _git(source, "mv", old, new).returncode == 0
    diff = subprocess.run(
        ["git", "-C", str(source), "diff", "--cached", "--find-renames"],
        capture_output=True,
        check=False,
    )
    assert diff.returncode == 0
    patch = tmp_path / "rename.patch"
    patch.write_bytes(diff.stdout)

    target = tmp_path / "target"
    (target / old).parent.mkdir(parents=True)
    (target / old).write_text("same content\n", encoding="utf-8")
    assert unpack_code(patch, target) == 0
    assert not (target / old).exists()
    assert (target / new).read_text(encoding="utf-8") == "same content\n"


@pytest.mark.parametrize("filename", ["app config.py", "folder b/app config.py"])
def test_unpack_code_accepts_git_generated_paths_with_spaces(tmp_path: Path, filename: str):
    project = _init_repo(tmp_path / "project")
    target = project / filename
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("old\n", encoding="utf-8")
    assert _git(project, "add", filename).returncode == 0
    target.write_text("new\n", encoding="utf-8")
    patch_data = _git(project, "diff", "--unified=3")
    assert patch_data.returncode == 0
    assert patch_data.stdout.startswith(f"diff --git a/{filename} b/{filename}\n".encode())
    patch = tmp_path / "changes.patch"
    patch.write_bytes(patch_data.stdout)
    target.write_text("old\n", encoding="utf-8")

    assert unpack_code(patch, project, dry_run=True) == 0
    assert target.read_text(encoding="utf-8") == "old\n"
    assert unpack_code(patch, project) == 0
    assert target.read_text(encoding="utf-8") == "new\n"


def test_unpack_code_reports_git_copy_without_changing_its_source(tmp_path: Path, capsys):
    project = _init_repo(tmp_path / "project")
    original = project / "folder b" / "old file.txt"
    original.parent.mkdir()
    original.write_bytes(b"same contents\n")
    copied = original.with_name("new file.txt")
    updated = project / "z.txt"
    updated.write_bytes(b"before\n")
    assert _git(project, "add", ".").returncode == 0
    assert _git(project, "commit", "-m", "initial").returncode == 0
    copied.write_bytes(original.read_bytes())
    updated.write_bytes(b"after\n")
    assert _git(project, "add", ".").returncode == 0
    diff = _git(project, "diff", "--cached", "--find-copies-harder")
    assert diff.returncode == 0
    assert b"copy from folder b/old file.txt\n" in diff.stdout
    patch = tmp_path / "changes.patch"
    patch.write_bytes(diff.stdout)
    copied.unlink()
    updated.write_bytes(b"before\n")
    report_path = tmp_path / "report.json"

    assert unpack_code(patch, project, verbose=True, report_path=report_path) == 0

    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["files"] == [
        {"operation": "COPY", "old_path": "folder b/old file.txt", "new_path": "folder b/new file.txt"},
        {"operation": "UPDATE", "old_path": "z.txt", "new_path": "z.txt"},
    ]
    assert "COPY folder b/old file.txt -> folder b/new file.txt" in capsys.readouterr().out
    assert original.read_bytes() == copied.read_bytes() == b"same contents\n"
    assert updated.read_bytes() == b"after\n"


@pytest.mark.parametrize(
    ("prefix", "message"),
    [
        ("", "rename to не совпадает с diff --git"),
        ("folder b/", "пути переименования или копирования не совпадают с diff --git"),
    ],
)
def test_unpack_code_rejects_mismatched_rename_paths_with_spaces(tmp_path: Path, capsys, prefix: str, message: str):
    source = tmp_path / f"{prefix}old name.txt"
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_text("same content\n", encoding="utf-8")
    patch = tmp_path / "rename.patch"
    patch.write_text(
        f"diff --git a/{prefix}old name.txt b/{prefix}new name.txt\n"
        f"similarity index 100%\nrename from {prefix}old name.txt\nrename to {prefix}other name.txt\n",
        encoding="utf-8",
    )

    assert unpack_code(patch, tmp_path) == 1
    assert message in capsys.readouterr().out
    assert source.read_text(encoding="utf-8") == "same content\n"
    assert not (tmp_path / f"{prefix}new name.txt").exists()
    assert not (tmp_path / f"{prefix}other name.txt").exists()


def test_unpack_code_accepts_quoted_paths_with_spaces(tmp_path: Path):
    project = tmp_path / "project"
    project.mkdir()
    target = project / "name with spaces.txt"
    target.write_text("old\n", encoding="utf-8")
    patch = tmp_path / "changes.patch"
    patch.write_text(
        'diff --git "a/name with spaces.txt" "b/name with spaces.txt"\n'
        '--- "a/name with spaces.txt"\n'
        '+++ "b/name with spaces.txt"\n'
        "@@ -1 +1 @@\n-old\n+new\n",
        encoding="utf-8",
    )

    assert unpack_code(patch, project) == 0
    assert target.read_text(encoding="utf-8") == "new\n"


def test_unpack_code_rejects_path_traversal_and_git_metadata(tmp_path: Path):
    project = tmp_path / "project"
    project.mkdir()
    outside = tmp_path / "outside.txt"
    traversal_patch = tmp_path / "traversal.patch"
    traversal_patch.write_text(
        "diff --git a/../outside.txt b/../outside.txt\n"
        "--- a/../outside.txt\n+++ b/../outside.txt\n@@ -0,0 +1 @@\n+bad\n",
        encoding="utf-8",
    )
    assert unpack_code(traversal_patch, project) == 1
    assert not outside.exists()

    git_patch = tmp_path / "git.patch"
    git_patch.write_text(
        "diff --git a/.git/config b/.git/config\n"
        "--- a/.git/config\n+++ b/.git/config\n@@ -0,0 +1 @@\n+bad\n",
        encoding="utf-8",
    )
    assert unpack_code(git_patch, project) == 1


def test_unpack_code_rejects_symlink_traversal(tmp_path: Path):
    project = tmp_path / "project"
    outside = tmp_path / "outside"
    project.mkdir()
    outside.mkdir()
    (project / "link").symlink_to(outside, target_is_directory=True)
    patch = tmp_path / "changes.patch"
    patch.write_text(
        "diff --git a/link/evil.txt b/link/evil.txt\n"
        "--- a/link/evil.txt\n+++ b/link/evil.txt\n@@ -0,0 +1 @@\n+bad\n",
        encoding="utf-8",
    )

    assert unpack_code(patch, project) == 1
    assert not (outside / "evil.txt").exists()


def test_unpack_code_rejects_symlink_file_mode(tmp_path: Path):
    project = tmp_path / "project"
    project.mkdir()
    patch = tmp_path / "symlink.patch"
    patch.write_text(
        "diff --git a/link b/link\nnew file mode 120000\n"
        "--- /dev/null\n+++ b/link\n@@ -0,0 +1 @@\n+../../outside\n",
        encoding="utf-8",
    )

    assert unpack_code(patch, project) == 1
    assert not (project / "link").exists()


def test_unpack_code_rejects_patch_that_does_not_apply(tmp_path: Path):
    project = tmp_path / "project"
    project.mkdir()
    (project / "app.py").write_text("different = True\n", encoding="utf-8")
    patch = tmp_path / "changes.patch"
    patch.write_text(
        "diff --git a/app.py b/app.py\n"
        "--- a/app.py\n+++ b/app.py\n"
        "@@ -1 +1 @@\n-old = True\n+new = True\n",
        encoding="utf-8",
    )

    assert unpack_code(patch, project) == 1
    assert (project / "app.py").read_text(encoding="utf-8") == "different = True\n"


def test_cli_uses_only_snapshot_and_git_patch_commands():
    parser = _build_arg_parser()
    pack_args = parser.parse_args(["pack_code", "src", "snapshot.txt", "--verbose"])
    unpack_args = parser.parse_args(["unpack_code", "changes.patch", ".", "--dry-run", "-v"])

    assert pack_args.src_dir == Path("src")
    assert pack_args.dump_file == Path("snapshot.txt")
    assert pack_args.verbose is True
    assert unpack_args.patch_file == Path("changes.patch")
    assert unpack_args.dry_run is True
    assert unpack_args.verbose is True

    try:
        parser.parse_args(["pack_code", "--ai"])
    except SystemExit as exc:
        assert exc.code == 2
    else:
        raise AssertionError("--ai должен быть удалён")

    try:
        parser.parse_args(["unpack_code", "changes.patch", "--no-backup"])
    except SystemExit as exc:
        assert exc.code == 2
    else:
        raise AssertionError("--no-backup должен быть удалён")



def test_unpack_code_finds_hunk_by_context_after_line_offset(tmp_path: Path, capsys):
    project = tmp_path / "project"
    project.mkdir()
    (project / "app.py").write_text(
        "inserted line 1\ninserted line 2\ndef calculate(value):\n"
        "    first = value + 1\n    second = first * 2\n"
        "    return second\n# end calculation\n",
        encoding="utf-8",
    )
    patch = tmp_path / "offset.patch"
    patch.write_text(
        "diff --git a/app.py b/app.py\n"
        "--- a/app.py\n+++ b/app.py\n"
        "@@ -1,5 +1,5 @@\n"
        " def calculate(value):\n"
        "     first = value + 1\n"
        "     second = first * 2\n"
        "-    return second\n+    return second + 1\n"
        " # end calculation\n",
        encoding="utf-8",
    )

    assert unpack_code(patch, project, verbose=True) == 0
    assert "return second + 1" in (project / "app.py").read_text(encoding="utf-8")
    output = capsys.readouterr().out
    assert "offset" in output.lower()


def test_unpack_code_uses_fuzz_for_changed_outer_context(tmp_path: Path, capsys):
    project = tmp_path / "project"
    project.mkdir()
    (project / "app.py").write_text(
        "BEFORE-1-CHANGED\nBEFORE-2\nBEFORE-3\nvalue = 1\n"
        "AFTER-1\nAFTER-2\nAFTER-3-CHANGED\n",
        encoding="utf-8",
    )
    patch = tmp_path / "fuzzy.patch"
    patch.write_text(
        "diff --git a/app.py b/app.py\n"
        "--- a/app.py\n+++ b/app.py\n"
        "@@ -1,7 +1,7 @@\n"
        " BEFORE-1\n BEFORE-2\n BEFORE-3\n"
        "-value = 1\n+value = 2\n"
        " AFTER-1\n AFTER-2\n AFTER-3\n",
        encoding="utf-8",
    )

    assert unpack_code(patch, project, verbose=True) == 0
    assert "value = 2" in (project / "app.py").read_text(encoding="utf-8")
    assert "fuzz" in capsys.readouterr().out.lower()


def test_unpack_code_preserves_intentionally_empty_added_file(tmp_path: Path):
    project = tmp_path / "project"
    project.mkdir()
    patch = tmp_path / "empty.patch"
    patch.write_text(
        "diff --git a/empty.txt b/empty.txt\n"
        "new file mode 100644\n"
        "index 0000000..e69de29\n",
        encoding="utf-8",
    )

    assert unpack_code(patch, project) == 0
    assert (project / "empty.txt").is_file()
    assert (project / "empty.txt").stat().st_size == 0


def test_unpack_code_rejects_mismatched_git_and_file_header_paths(tmp_path: Path):
    project = tmp_path / "project"
    project.mkdir()
    outside = tmp_path / "outside.txt"
    patch = tmp_path / "mismatch.patch"
    patch.write_text(
        "diff --git a/safe.txt b/safe.txt\n"
        "--- a/../outside.txt\n+++ b/../outside.txt\n"
        "@@ -0,0 +1 @@\n+bad\n",
        encoding="utf-8",
    )

    assert unpack_code(patch, project) == 1
    assert not outside.exists()
