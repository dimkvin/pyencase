"""Проверки упрощённого Context Diff без номеров и счётчиков строк."""

from pathlib import Path

from pyencase._codeform import unpack_code


def _write_patch(path: Path, sections: str) -> Path:
    patch = path / "changes.patch"
    patch.write_text(sections, encoding="utf-8", newline="")
    return patch


def test_context_diff_updates_file_without_line_counters(tmp_path: Path):
    project = tmp_path / "project"
    project.mkdir()
    target = project / "app.py"
    target.write_text(
        "def calculate(value):\n    base = value\n    return base\n",
        encoding="utf-8",
    )
    patch = _write_patch(
        tmp_path,
        "diff --git a/app.py b/app.py\n"
        "--- a/app.py\n+++ b/app.py\n"
        "@@\n"
        " def calculate(value):\n"
        "     base = value\n"
        "-    return base\n"
        "+    return base + 1\n",
    )

    assert unpack_code(patch, project) == 0
    assert target.read_text(encoding="utf-8") == (
        "def calculate(value):\n    base = value\n    return base + 1\n"
    )


def test_context_diff_rejects_ambiguous_match_without_writing(tmp_path: Path):
    project = tmp_path / "project"
    project.mkdir()
    target = project / "app.py"
    original = "value = 1\nprint(value)\nvalue = 1\n"
    target.write_text(original, encoding="utf-8")
    patch = _write_patch(
        tmp_path,
        "diff --git a/app.py b/app.py\n"
        "--- a/app.py\n+++ b/app.py\n"
        "@@\n-value = 1\n+value = 2\n",
    )

    assert unpack_code(patch, project) == 1
    assert target.read_text(encoding="utf-8") == original


def test_context_diff_rejects_stale_match_without_writing(tmp_path: Path):
    project = tmp_path / "project"
    project.mkdir()
    target = project / "app.py"
    original = "value = 3\n"
    target.write_text(original, encoding="utf-8")
    patch = _write_patch(
        tmp_path,
        "diff --git a/app.py b/app.py\n"
        "--- a/app.py\n+++ b/app.py\n"
        "@@\n-value = 1\n+value = 2\n",
    )

    assert unpack_code(patch, project) == 1
    assert target.read_text(encoding="utf-8") == original


def test_context_diff_preflights_all_files_before_applying(tmp_path: Path):
    project = tmp_path / "project"
    project.mkdir()
    first = project / "first.py"
    second = project / "second.py"
    first.write_text("first = 1\n", encoding="utf-8")
    second.write_text("second = 3\n", encoding="utf-8")
    patch = _write_patch(
        tmp_path,
        "diff --git a/first.py b/first.py\n"
        "--- a/first.py\n+++ b/first.py\n"
        "@@\n-first = 1\n+first = 2\n"
        "diff --git a/second.py b/second.py\n"
        "--- a/second.py\n+++ b/second.py\n"
        "@@\n-second = 1\n+second = 2\n",
    )

    assert unpack_code(patch, project) == 1
    assert first.read_text(encoding="utf-8") == "first = 1\n"
    assert second.read_text(encoding="utf-8") == "second = 3\n"


def test_context_diff_adds_and_deletes_files(tmp_path: Path):
    project = tmp_path / "project"
    project.mkdir()
    (project / "remove.txt").write_text("remove me\n", encoding="utf-8")
    patch = _write_patch(
        tmp_path,
        "diff --git a/new.txt b/new.txt\n"
        "new file mode 100644\n"
        "--- /dev/null\n+++ b/new.txt\n"
        "@@\n+first\n+second\n"
        "diff --git a/remove.txt b/remove.txt\n"
        "deleted file mode 100644\n"
        "--- a/remove.txt\n+++ /dev/null\n"
        "@@\n-remove me\n",
    )

    assert unpack_code(patch, project) == 0
    assert (project / "new.txt").read_text(encoding="utf-8") == "first\nsecond\n"
    assert not (project / "remove.txt").exists()


def test_context_diff_preserves_crlf_and_missing_final_newline(tmp_path: Path):
    project = tmp_path / "project"
    project.mkdir()
    crlf = project / "crlf.txt"
    no_eof = project / "no_eof.txt"
    crlf.write_bytes(b"first\r\nsecond\r\n")
    no_eof.write_bytes(b"old")
    patch = _write_patch(
        tmp_path,
        "diff --git a/crlf.txt b/crlf.txt\n"
        "--- a/crlf.txt\n+++ b/crlf.txt\n"
        "@@\n first\n-second\n+third\n"
        "diff --git a/no_eof.txt b/no_eof.txt\n"
        "--- a/no_eof.txt\n+++ b/no_eof.txt\n"
        "@@\n-old\n+new\n",
    )

    assert unpack_code(patch, project) == 0
    assert crlf.read_bytes() == b"first\r\nthird\r\n"
    assert no_eof.read_bytes() == b"new"


def test_context_diff_dry_run_handles_line_offsets_between_hunks(tmp_path: Path):
    project = tmp_path / "project"
    project.mkdir()
    target = project / "app.py"
    original = (
        "def first():\n"
        "    marker = 1\n"
        "    return marker\n"
        "\n"
        "# spacer 1\n# spacer 2\n# spacer 3\n# spacer 4\n# spacer 5\n"
        "# spacer 6\n# spacer 7\n# spacer 8\n"
        "def second():\n"
        "    marker = 2\n"
        "    return marker\n"
    )
    target.write_text(original, encoding="utf-8")
    patch = _write_patch(
        tmp_path,
        "diff --git a/app.py b/app.py\n"
        "--- a/app.py\n+++ b/app.py\n"
        "@@\n"
        " def first():\n"
        "-    marker = 1\n"
        "+    marker = 10\n"
        "+    extra_one = True\n"
        "+    extra_two = True\n"
        "     return marker\n"
        "@@\n"
        " def second():\n"
        "-    marker = 2\n"
        "+    marker = 20\n"
        "     return marker\n",
    )

    assert unpack_code(patch, project, dry_run=True) == 0
    assert target.read_text(encoding="utf-8") == original


def test_context_diff_rejects_overlapping_hunks_without_writing(tmp_path: Path):
    project = tmp_path / "project"
    project.mkdir()
    target = project / "app.py"
    original = "a = 1\nb = 2\nc = 3\n"
    target.write_text(original, encoding="utf-8")
    patch = _write_patch(
        tmp_path,
        "diff --git a/app.py b/app.py\n"
        "--- a/app.py\n+++ b/app.py\n"
        "@@\n-a = 1\n+b = 10\n b = 2\n"
        "@@\n b = 2\n-c = 3\n+c = 30\n",
    )

    assert unpack_code(patch, project) == 1
    assert target.read_text(encoding="utf-8") == original


def test_context_diff_rejects_multiple_sections_for_same_file(tmp_path: Path):
    project = tmp_path / "project"
    project.mkdir()
    target = project / "app.py"
    original = "value = 1\nother = 2\n"
    target.write_text(original, encoding="utf-8")
    patch = _write_patch(
        tmp_path,
        "diff --git a/app.py b/app.py\n"
        "--- a/app.py\n+++ b/app.py\n"
        "@@\n-value = 1\n+value = 2\n"
        "diff --git a/app.py b/app.py\n"
        "--- a/app.py\n+++ b/app.py\n"
        "@@\n-other = 2\n+other = 3\n",
    )

    assert unpack_code(patch, project) == 1
    assert target.read_text(encoding="utf-8") == original


def test_regular_git_unified_diff_remains_supported(tmp_path: Path):
    project = tmp_path / "project"
    project.mkdir()
    target = project / "app.py"
    target.write_text("value = 1\n", encoding="utf-8")
    patch = _write_patch(
        tmp_path,
        "diff --git a/app.py b/app.py\n"
        "--- a/app.py\n+++ b/app.py\n"
        "@@ -1 +1 @@\n-value = 1\n+value = 2\n",
    )

    assert unpack_code(patch, project) == 0
    assert target.read_text(encoding="utf-8") == "value = 2\n"
