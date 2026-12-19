import subprocess
import sys
from pathlib import Path

import pytest

from pyencase import _bootstrap, _cli, _core, _run


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("CI", raising=False)
    monkeypatch.setattr(_core, "proj_conf", {"project_dir": str(tmp_path), "modname": "my-app"})
    return tmp_path


def test_module_relative_imports_args_and_env(project, capfd, monkeypatch):
    package = project / "src/my_app"
    package.mkdir(parents=True)
    (package / "data.py").write_text("value = 42")
    (package / "__main__.py").write_text(
        "import os, sys\nfrom .data import value\n"
        "assert 'PYENCASE_ENV_READY' not in os.environ and 'PYENCASE_STATE' not in os.environ\n"
        "print(value, sys.argv[1:])\n"
    )
    monkeypatch.setenv(_bootstrap.READY_ENV, "stale")
    monkeypatch.setenv(_bootstrap.STATE_ENV, "stale")
    assert _cli.run_cli(["run", "--", "--help", "two words", ";"]) == 0
    assert "42 ['--help', 'two words', ';']" in capfd.readouterr().out


def test_script_failure_views_trace_once(project, monkeypatch, capfd):
    (project / "test app.py").write_text("raise RuntimeError('https://secret@example.org/failure')")
    _core.proj_conf["targets"] = [{"run": "missing.py"}, {"run": "test app.py"}]
    shown = []
    monkeypatch.setattr(_run, "show_error", shown.append)
    assert _cli.run_cli(["run", "--target", "2"]) == 1
    assert "RuntimeError" in capfd.readouterr().err
    assert len(shown) == 1 and "Traceback" in shown[0] and "secret@" not in shown[0]
    assert _cli.run_cli(["run", "--target", "2", "--no-terminal"]) == 1
    monkeypatch.setenv("CI", "true")
    assert _cli.run_cli(["run", "--target", "2"]) == 1
    assert len(shown) == 1


def test_app_exit_75_does_not_restart(project, monkeypatch):
    (project / "main.py").write_text("raise SystemExit(75)")
    monkeypatch.delenv(_bootstrap.STATE_ENV, raising=False)
    monkeypatch.setattr(_bootstrap, "_one_pass", lambda package, args: _cli.run_cli(args))
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: pytest.fail("unexpected restart"))
    assert _bootstrap.main("pyencase", ["run", "--no-terminal"]) == 75


def test_missing_entrypoint(project):
    with pytest.raises(ValueError, match="точка входа"):
        _run.entrypoint(_core.proj_conf)
    _core.proj_conf["run"] = "demo.launcher"
    assert _run.entrypoint(_core.proj_conf) == ["-m", "demo.launcher"]


@pytest.mark.skipif(sys.platform != "linux", reason="Linux terminal selection")
def test_linux_default_terminal_and_viewer(project, monkeypatch):
    monkeypatch.setenv("DISPLAY", ":123")
    monkeypatch.setattr(_run.shutil, "which", lambda name: "/bin/example" if name == "x-terminal-emulator" else None)
    with monkeypatch.context() as patch:
        commands = []
        patch.setattr(subprocess, "Popen", commands.append)
        _run.show_error("trace\n$HOME; echo hello")
    command, = commands
    assert command[:2] == ["/bin/example", "-e"]
    assert "$HOME" not in repr(command)
    result = subprocess.run(command[2:], input="\n", text=True, capture_output=True, check=True)
    assert "$HOME; echo hello" in result.stdout
    assert not Path(command[-1]).exists()
