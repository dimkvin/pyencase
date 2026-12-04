"""Проверки формата дампов и безопасного применения AI changeset."""

import re
from pathlib import Path

from pyencase._codeform import pack_code, unpack_code


def _snapshot_header(dump: Path) -> tuple[str, str, dict[str, str]]:
    text = dump.read_text(encoding="utf-8")
    base = re.search(r"(?m)^BASE: ([0-9a-f]{64})$", text).group(1)
    separator = re.search(r"(?m)^SEPARATOR: (.+)$", text).group(1)
    hashes = {
        path: file_hash
        for path, file_hash in re.findall(
            rf"(?m)^{re.escape(separator)}\nFILE: ([^\n]+)\nSHA256: ([0-9a-f]{{64}})$", text
        )
    }
    return base, separator, hashes


def _changeset(base: str, separator: str, operations: list[tuple[str, dict[str, str], str]]) -> str:
    lines = ["PYENCASE CHANGESET: 1", f"BASE: {base}", f"SEPARATOR: {separator}", ""]
    result = "\n".join(lines)
    for operation, metadata, content in operations:
        result += f"\n{separator}\nOP: {operation}\n"
        for key, value in metadata.items():
            result += f"{key}: {value}\n"
        result += f"{separator}\n{content}"
    return result


def test_ai_snapshot_round_trip_preserves_trailing_newlines(tmp_path: Path):
    project = tmp_path / "project"
    project.mkdir()
    (project / "one.py").write_bytes("print('one')\n\n".encode())
    (project / "two.txt").write_bytes(b"no final newline")
    (project / "crlf.txt").write_bytes(b"first\r\nsecond\r\n")
    (project / "empty.txt").write_bytes(b"")
    dump = tmp_path / "project_dump.txt"

    assert pack_code(project, dump, ai=True) == 0

    restored = tmp_path / "restored"
    assert unpack_code(dump, restored) == 0
    for name in ("one.py", "two.txt", "crlf.txt", "empty.txt"):
        assert (restored / name).read_bytes() == (project / name).read_bytes()


def test_changeset_updates_adds_deletes_and_renames_with_backup(tmp_path: Path):
    project = tmp_path / "project"
    project.mkdir()
    (project / "update.py").write_text("old = True\n", encoding="utf-8")
    (project / "remove.txt").write_text("remove me\n", encoding="utf-8")
    (project / "old_name.py").write_text("value = 7\n", encoding="utf-8")
    dump = tmp_path / "project_dump.txt"
    assert pack_code(project, dump, ai=True) == 0
    base, separator, hashes = _snapshot_header(dump)

    patch = tmp_path / "project_changes.txt"
    patch.write_text(
        _changeset(
            base,
            separator,
            [
                ("UPDATE", {"FILE": "update.py", "EXPECT": hashes["update.py"]}, "new = True\n"),
                ("DELETE", {"FILE": "remove.txt", "EXPECT": hashes["remove.txt"]}, ""),
                (
                    "RENAME",
                    {"FROM": "old_name.py", "TO": "new_name.py", "EXPECT": hashes["old_name.py"]},
                    "",
                ),
                ("ADD", {"FILE": "added.py", "EXPECT": "ABSENT"}, "added = 1"),
            ],
        ),
        encoding="utf-8",
    )

    assert unpack_code(patch, project) == 0
    assert (project / "update.py").read_text(encoding="utf-8") == "new = True\n"
    assert (project / "added.py").read_text(encoding="utf-8") == "added = 1"
    assert not (project / "remove.txt").exists()
    assert not (project / "old_name.py").exists()
    assert (project / "new_name.py").read_text(encoding="utf-8") == "value = 7\n"

    backup_root = project / ".pyencase-backup"
    assert backup_root.is_dir()
    backups = list(backup_root.glob("*"))
    assert backups
    backup = backups[0]
    assert (backup / "update.py").read_text(encoding="utf-8") == "old = True\n"
    assert (backup / "remove.txt").read_text(encoding="utf-8") == "remove me\n"
    assert (backup / "old_name.py").read_text(encoding="utf-8") == "value = 7\n"


def test_changeset_rejects_stale_base_without_writing(tmp_path: Path):
    project = tmp_path / "project"
    project.mkdir()
    (project / "app.py").write_text("version = 1\n", encoding="utf-8")
    dump = tmp_path / "project_dump.txt"
    assert pack_code(project, dump, ai=True) == 0
    base, separator, hashes = _snapshot_header(dump)
    patch = tmp_path / "changes.txt"
    patch.write_text(
        _changeset(base, separator, [("UPDATE", {"FILE": "app.py", "EXPECT": hashes["app.py"]}, "version = 2\n")]),
        encoding="utf-8",
    )

    (project / "app.py").write_text("local edit = True\n", encoding="utf-8")
    assert unpack_code(patch, project) == 1
    assert (project / "app.py").read_text(encoding="utf-8") == "local edit = True\n"


def test_changeset_dry_run_does_not_change_project(tmp_path: Path):
    project = tmp_path / "project"
    project.mkdir()
    (project / "app.py").write_text("version = 1\n", encoding="utf-8")
    dump = tmp_path / "project_dump.txt"
    assert pack_code(project, dump, ai=True) == 0
    base, separator, hashes = _snapshot_header(dump)
    patch = tmp_path / "changes.txt"
    patch.write_text(
        _changeset(base, separator, [("UPDATE", {"FILE": "app.py", "EXPECT": hashes["app.py"]}, "version = 2\n")]),
        encoding="utf-8",
    )

    assert unpack_code(patch, project, dry_run=True) == 0
    assert (project / "app.py").read_text(encoding="utf-8") == "version = 1\n"
    assert not (project / ".pyencase-backup").exists()


def test_changeset_rejects_path_traversal(tmp_path: Path):
    project = tmp_path / "project"
    project.mkdir()
    (project / "app.py").write_text("version = 1\n", encoding="utf-8")
    dump = tmp_path / "project_dump.txt"
    assert pack_code(project, dump, ai=True) == 0
    base, separator, _hashes = _snapshot_header(dump)
    patch = tmp_path / "changes.txt"
    patch.write_text(
        _changeset(base, separator, [("ADD", {"FILE": "../escaped.txt", "EXPECT": "ABSENT"}, "bad\n")]),
        encoding="utf-8",
    )

    assert unpack_code(patch, project) == 1
    assert not (tmp_path / "escaped.txt").exists()


def test_no_changes_is_a_successful_noop(tmp_path: Path):
    patch = tmp_path / "changes.txt"
    patch.write_text("NO_CHANGES\n", encoding="utf-8")
    assert unpack_code(patch, tmp_path / "project") == 0
    assert not (tmp_path / "project").exists()


def test_legacy_dump_rejects_absolute_and_parent_paths(tmp_path: Path):
    dump = tmp_path / "legacy.txt"
    separator = "=" * 80
    dump.write_text(
        f"{separator}\nДАМП ПРОЕКТА: sample\n{separator}\n\n"
        f"{separator}\nFILE: ../outside.txt\n{separator}\nbad\n",
        encoding="utf-8",
    )
    assert unpack_code(dump, tmp_path / "project") == 1
    assert not (tmp_path / "outside.txt").exists()


def test_update_preserves_executable_permission_bits(tmp_path: Path):
    project = tmp_path / "project"
    project.mkdir()
    script = project / "run.sh"
    script.write_text("echo old\n", encoding="utf-8")
    script.chmod(0o755)
    dump = tmp_path / "project_dump.txt"
    assert pack_code(project, dump, ai=True) == 0
    base, separator, hashes = _snapshot_header(dump)
    patch = tmp_path / "changes.txt"
    patch.write_text(
        _changeset(base, separator, [("UPDATE", {"FILE": "run.sh", "EXPECT": hashes["run.sh"]}, "echo new\n")]),
        encoding="utf-8",
    )

    assert unpack_code(patch, project) == 0
    assert script.read_text(encoding="utf-8") == "echo new\n"
    assert script.stat().st_mode & 0o777 == 0o755


def test_snapshot_dry_run_does_not_create_destination(tmp_path: Path):
    project = tmp_path / "project"
    project.mkdir()
    (project / "app.py").write_text("app = True\n", encoding="utf-8")
    dump = tmp_path / "project_dump.txt"
    assert pack_code(project, dump, ai=True) == 0

    destination = tmp_path / "restore-preview"
    assert unpack_code(dump, destination, dry_run=True) == 0
    assert not destination.exists()


def test_cli_exposes_ai_pack_and_safe_unpack_options():
    from pyencase._cli import _build_arg_parser

    parser = _build_arg_parser()
    pack_args = parser.parse_args(["pack_code", "--ai"])
    unpack_args = parser.parse_args(["unpack_code", "changes.txt", ".", "--dry-run", "--no-backup"])

    assert pack_args.ai is True
    assert unpack_args.dry_run is True
    assert unpack_args.no_backup is True


def test_git_metadata_pointer_is_excluded_from_snapshot(tmp_path: Path):
    project = tmp_path / "project"
    project.mkdir()
    (project / ".git").write_text("gitdir: ../.git/modules/project\n", encoding="utf-8")
    (project / "app.py").write_text("app = True\n", encoding="utf-8")
    dump = tmp_path / "project_dump.txt"

    assert pack_code(project, dump, ai=True) == 0
    _base, _separator, hashes = _snapshot_header(dump)
    assert ".git" not in hashes
    assert "app.py" in hashes


def test_ai_snapshot_requires_default_name_when_saved_inside_project(tmp_path: Path):
    project = tmp_path / "project"
    project.mkdir()
    (project / "app.py").write_text("app = True\n", encoding="utf-8")

    assert pack_code(project, project / "snapshot.txt", ai=True) == 1
    assert not (project / "snapshot.txt").exists()
