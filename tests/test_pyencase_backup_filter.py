"""Проверка исключения локальных резервных копий из AI-снимка."""

import subprocess
from pathlib import Path

from pyencase._codeform import pack_code


def _git(cwd: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, check=False)


def test_pack_code_excludes_pyencase_backup_even_if_git_tracked(tmp_path: Path):
    project = tmp_path / "project"
    project.mkdir()
    result = subprocess.run(["git", "init", str(project)], capture_output=True, check=False)
    assert result.returncode == 0, result.stderr.decode(errors="replace")

    (project / "app.py").write_text("app = True\n", encoding="utf-8")
    backup = project / ".pyencase-backup" / "old" / "app.py"
    backup.parent.mkdir(parents=True)
    backup.write_text("backup = True\n", encoding="utf-8")
    assert _git(project, "add", ".").returncode == 0

    dump = tmp_path / "snapshot.txt"
    assert pack_code(project, dump) == 0
    snapshot = dump.read_text(encoding="utf-8")
    assert "FILE: app.py\n" in snapshot
    assert ".pyencase-backup" not in snapshot
