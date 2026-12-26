"""
_bootstrap.py + __main__.py - лончер: довести свежий клон до рабочей
сборки (uv, .venv, сабмодули) и только потом выполнить команду; цикл перезапусков.

Половина тестов - юниты на логику (таблица команд, цикл, синтаксис для старого
python). Вторая половина - НАСТОЯЩИЙ запуск `python -m tools.pyencase` в свежем
мини-проекте во временной папке, с реальным uv (пропускается, если uv на машине нет):
именно так воспроизводится исходный сбой "склонировал заново - make не собирается"
(пустой .venv без pip/ensurepip, отсутствующий uv).
"""

import ast
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from pyencase import _bootstrap, _cli, _diag, _env, _uv
from pyencase._console import EXIT_RESTART

PACKAGE_DIR = Path(__file__).resolve().parents[1]

LAUNCHER_MODULES = ["_console", "_diag", "_sysdeps", "_uv", "_env", "_bootstrap", "_venv"]
"всё, что работает ДО окружения проекта, на СИСТЕМНОМ (возможно старом) python"


######################## ======================== совместимость со старым python ======================== ########################


@pytest.mark.parametrize("module", LAUNCHER_MODULES)
def test_launcher_modules_parse_as_python_3_8(module):
    "match/walrus в скобках/`X | Y` и т.п. в лончере - SyntaxError на Debian 11/Ubuntu 20.04 вместо понятного сообщения"

    source = (PACKAGE_DIR / f"{module}.py").read_text(encoding="utf-8")

    ast.parse(source, feature_version=(3, 8))


def test_entry_file_parses_as_the_oldest_python_it_can_report_on():
    source = (PACKAGE_DIR / "__main__.py").read_text(encoding="utf-8")

    ast.parse(source, feature_version=(3, 6))


def test_direct_launch_from_unpacked_sdist(tmp_path):
    source = tmp_path / "pyencase-0.3.0"
    source.mkdir()
    for path in PACKAGE_DIR.glob("*.py"):
        shutil.copyfile(path, source / path.name)
    result = subprocess.run([sys.executable, "-I", str(source / "__main__.py"), "--help"],
                            cwd=tmp_path, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert "publish" in result.stdout


def test_entry_point_on_too_old_python_says_so_instead_of_crashing(monkeypatch, capsys):
    monkeypatch.setattr(sys, "version_info", (3, 7, 3, "final", 0))
    main = __import__("pyencase.__main__", fromlist=["cli_entrypoint"])

    with pytest.raises(SystemExit) as caught:
        main.cli_entrypoint()

    assert caught.value.code == 1
    assert "нужен Python 3.8" in capsys.readouterr().err


######################## ======================== таблица команд ======================== ########################


def _parser_commands() -> set:
    parser = _cli._build_arg_parser()
    subparsers = next(action for action in parser._actions if action.choices and action.dest == "command")
    return set(subparsers.choices)


def test_every_cli_command_has_a_bootstrap_level():
    """забыть внести новую команду в COMMAND_LEVELS нельзя: незнакомая команда молча получила бы
    уровень 'окружение не нужно' и запустилась бы на системном python без .venv"""

    assert _parser_commands() == set(_bootstrap.COMMAND_LEVELS)


def test_commands_that_touch_the_project_need_the_environment():
    for command in ("make", "build", "installer", "convert_ui", "upgrade", "designer", "doctor"):
        assert _bootstrap.COMMAND_LEVELS[command] == _bootstrap.LEVEL_ENV

    for command in ("help", "pack_code", "unpack_code", "screenshot"):
        assert _bootstrap.COMMAND_LEVELS[command] == _bootstrap.LEVEL_NONE, "им проект не нужен - работают и вне него"


def test_first_command_skips_flags():
    assert _bootstrap.first_command(["-y", "make", "2"]) == "make"
    assert _bootstrap.first_command(["--help"]) is None
    assert _bootstrap.first_command([]) is None


######################## ======================== цикл перезапусков ======================== ########################


@pytest.fixture
def clean_env(monkeypatch):
    for name in (_diag.STATE_ENV, _bootstrap.READY_ENV, _bootstrap.SKIP_ENV):
        monkeypatch.delenv(name, raising=False)


def test_owner_restarts_until_the_command_finally_runs(clean_env, monkeypatch):
    passes = iter([EXIT_RESTART])
    restarts = []
    monkeypatch.setattr(_bootstrap, "_one_pass", lambda package, args: next(passes))
    monkeypatch.setattr(
        _bootstrap.subprocess,
        "run",
        lambda command, **kwargs: restarts.append(command) or subprocess.CompletedProcess(command, 0),
    )

    assert _bootstrap.main("tools.pyencase", ["build"]) == 0
    assert restarts == [[sys.executable, "-m", "tools.pyencase", "build"]], (
        "перезапуск - тот же интерпретатор и те же аргументы, с самого начала"
    )


def test_restart_loop_is_bounded(clean_env, monkeypatch, capsys):
    "лечение, каждый раз находящее новую проблему, не должно крутить pyencase вечно"

    monkeypatch.setattr(_bootstrap, "_one_pass", lambda package, args: EXIT_RESTART)
    calls = []
    monkeypatch.setattr(
        _bootstrap.subprocess,
        "run",
        lambda command, **kwargs: calls.append(1) or subprocess.CompletedProcess(command, EXIT_RESTART),
    )

    assert _bootstrap.main("tools.pyencase", ["build"]) == 1
    assert len(calls) == _bootstrap.MAX_ROUNDS - 1
    assert "перезапускался" in capsys.readouterr().out


def test_a_child_launcher_passes_the_restart_code_up_instead_of_looping(monkeypatch):
    "не владелец цикла (лончер-ребёнок) сам не перезапускается - отдаёт код наверх, где цикл один"

    monkeypatch.setenv(_diag.STATE_ENV, "/somewhere")
    monkeypatch.setattr(_bootstrap, "_one_pass", lambda package, args: EXIT_RESTART)

    assert _bootstrap.main("tools.pyencase", ["build"]) == EXIT_RESTART


def test_owner_cleans_up_its_state_file(clean_env, monkeypatch):
    seen = []
    monkeypatch.setattr(_bootstrap, "_one_pass", lambda package, args: seen.append(os.environ[_diag.STATE_ENV]) or 0)

    _bootstrap.main("tools.pyencase", ["build"])

    assert _diag.STATE_ENV not in os.environ and not os.path.exists(seen[0])


def test_the_emergency_switch_runs_the_command_as_is(clean_env, monkeypatch):
    monkeypatch.setenv(_bootstrap.SKIP_ENV, "1")
    monkeypatch.setattr(_bootstrap, "_run_cli", lambda args: 42)
    monkeypatch.setattr(_bootstrap, "_one_pass", lambda package, args: pytest.fail("проверки не должны запускаться"))

    assert _bootstrap.main("tools.pyencase", ["build"]) == 42


def test_commands_that_do_not_need_a_project_skip_all_checks(clean_env, monkeypatch):
    monkeypatch.setattr(_bootstrap, "_run_cli", lambda args: 7)
    monkeypatch.setattr(_env, "check_submodules", lambda root: pytest.fail("сабмодули для help не нужны"))

    assert _bootstrap._one_pass("tools.pyencase", ["help"]) == 7


######################## ======================== живой запуск в мини-проекте ======================== ########################

REAL_UV = _uv.find_uv()
needs_uv = pytest.mark.skipif(REAL_UV is None or sys.platform == "win32", reason="нужен настоящий uv (POSIX)")

MINI_PYPROJECT = """\
[project]
name = "demo"
version = "0.0.1"
requires-python = ">=3.11"
dependencies = []

[tool.uv]
package = false

[tool.pyencase]
output_dir = "output"
"""


@pytest.fixture
def mini_project(tmp_path) -> Path:
    "свежий 'клон': проект с pyproject.toml и pyencase как сабмодулем, без .venv, без uv.lock"

    root = tmp_path / "proj"
    (root / "tools").mkdir(parents=True)
    shutil.copytree(
        PACKAGE_DIR, root / "tools" / "pyencase", ignore=shutil.ignore_patterns("__pycache__", ".git", "tests")
    )
    (root / "pyproject.toml").write_text(MINI_PYPROJECT, encoding="utf-8")
    return root


def run_pyencase(root: Path, *args: str, **env) -> subprocess.CompletedProcess:
    environment = {
        key: value
        for key, value in os.environ.items()
        if key not in ("VIRTUAL_ENV", _diag.STATE_ENV, _bootstrap.READY_ENV)
    }
    environment.update({"PYENCASE_UV": REAL_UV or "", "PYTHONIOENCODING": "utf-8", **env})

    return subprocess.run(
        [sys.executable, "-m", "tools.pyencase", *args],
        cwd=root,
        env=environment,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=180,
    )


@needs_uv
@pytest.mark.parametrize("options", [[], ["--sync-only"]])
def test_upgrade_without_git_or_network_uses_supplied_uv(mini_project, options):
    (mini_project / ".gitmodules").write_text(
        '[submodule "missing"]\npath = missing\nurl = https://example.invalid/missing\n', encoding="utf-8"
    )
    result = run_pyencase(
        mini_project, "upgrade", "--uv", REAL_UV, "--offline", *options,
        PATH="", PYENCASE_UV="/invalid/default", UV_PYTHON=sys.executable,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert (mini_project / ".venv" / _env.STAMP_NAME).is_file()
    assert not (mini_project / "missing").exists()
    assert ("uv lock --upgrade" in result.stdout) == (not options)


@needs_uv
def test_uv_path_does_not_prepare_project(mini_project):
    result = run_pyencase(mini_project, "uv-path")
    assert result.returncode == 0
    assert Path(result.stdout.strip()).samefile(REAL_UV)
    assert not (mini_project / ".venv").exists()
    assert not (mini_project / "output").exists()


def test_upgrade_offline_does_not_download_uv(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "pyproject.toml").write_text(MINI_PYPROJECT, encoding="utf-8")
    monkeypatch.delenv("PYENCASE_UV", raising=False)
    monkeypatch.setattr(_uv, "find_uv", lambda root: None)
    monkeypatch.setattr(_uv, "install_uv", lambda root: pytest.fail("unexpected download"))
    monkeypatch.setattr(_env, "check_submodules", lambda root: pytest.fail("unexpected git check"))
    assert _bootstrap.main("pyencase", ["upgrade", "--offline"]) == 1
    assert _bootstrap.main("pyencase", ["upgrade", "--uv", "missing"]) == 1


@needs_uv
def test_run_bootstraps_plain_project_and_does_not_repeat_app_exit_75(mini_project):
    (mini_project / "pyproject.toml").write_text(MINI_PYPROJECT.split("[tool.uv]")[0], encoding="utf-8")
    (mini_project / "main.py").write_text(
        "import sys\n"
        "from pathlib import Path\n"
        "assert Path(sys.prefix) == Path.cwd() / '.venv'\n"
        "assert sys.argv[1:] == ['--flag', 'two words']\n"
        "print('APP_STARTED')\n"
        "raise SystemExit(75)\n",
        encoding="utf-8",
    )
    result = run_pyencase(mini_project, "run", "--no-terminal", "--", "--flag", "two words")
    assert result.returncode == 75, result.stdout + result.stderr
    assert result.stdout.count("APP_STARTED") == 1
    assert (mini_project / "uv.lock").is_file()


@needs_uv
def test_fresh_clone_gets_its_environment_and_then_runs_the_command(mini_project):
    result = run_pyencase(mini_project, "convert_ui")

    assert result.returncode == 0, result.stdout + result.stderr
    assert "Готовлю окружение проекта" in result.stdout
    assert (mini_project / ".venv" / _env.STAMP_NAME).is_file()
    assert _env.env_state(mini_project, mini_project / "tools" / "pyencase") == ""


@needs_uv
def test_second_run_finds_the_environment_fresh_and_does_not_sync_again(mini_project):
    run_pyencase(mini_project, "convert_ui")

    result = run_pyencase(mini_project, "convert_ui")

    assert result.returncode == 0, result.stdout + result.stderr
    assert "Готовлю окружение проекта" not in result.stdout


@needs_uv
def test_the_original_failure_an_empty_venv_left_by_a_failed_ensurepip(mini_project):
    """исходный сбой: `python -m venv` не смог поставить pip (нет python3-venv), оставил
    .venv без пакетов, а pyencase принял его за готовый и упал на 'pyside6-rcc не найден'"""

    venv = mini_project / ".venv"
    (venv / "bin").mkdir(parents=True)
    (venv / "pyvenv.cfg").write_text("home = /usr/bin\nversion = 3.13.5\n")
    (venv / "bin" / "python").symlink_to(sys.base_prefix + "/bin/python3")

    result = run_pyencase(mini_project, "convert_ui")

    assert result.returncode == 0, result.stdout + result.stderr
    assert "нет штампа синхронизации" in result.stdout
    assert (venv / _env.STAMP_NAME).is_file()


@needs_uv
def test_changed_pyproject_triggers_a_resync_but_a_touch_does_not(mini_project):
    run_pyencase(mini_project, "convert_ui")

    (mini_project / "pyproject.toml").touch()
    assert "Готовлю окружение проекта" not in run_pyencase(mini_project, "convert_ui").stdout, (
        "хеш содержимого, не время"
    )

    (mini_project / "pyproject.toml").write_text(MINI_PYPROJECT.replace("0.0.1", "0.0.2"), encoding="utf-8")
    result = run_pyencase(mini_project, "convert_ui")

    assert result.returncode == 0, result.stdout + result.stderr
    assert "изменились с прошлой синхронизации" in result.stdout


@needs_uv
def test_explicitly_configured_but_broken_uv_is_reported_not_replaced(mini_project):
    result = run_pyencase(mini_project, "convert_ui", PYENCASE_UV="/nonexistent/uv")

    assert result.returncode == 1
    assert "это не рабочий uv" in result.stdout
    assert not (mini_project / ".venv").exists()


@needs_uv
def test_without_network_and_uv_the_diagnosis_names_the_way_out(mini_project, tmp_path):
    result = run_pyencase(
        mini_project,
        "convert_ui",
        PYENCASE_UV="",
        PATH="/nonexistent",
        HOME=str(tmp_path / "home"),
        XDG_CACHE_HOME=str(tmp_path / "cache"),
        HTTPS_PROXY="http://127.0.0.1:9",
        https_proxy="http://127.0.0.1:9",
    )

    assert result.returncode == 1
    assert "uv не найден" in result.stdout and "PYENCASE_UV" in result.stdout
    assert "Traceback" not in result.stderr


@needs_uv
def test_emergency_switch_does_not_touch_the_environment(mini_project):
    result = run_pyencase(mini_project, "convert_ui", PYENCASE_NO_BOOTSTRAP="1")

    assert result.returncode == 0, result.stdout + result.stderr
    assert not (mini_project / ".venv").exists()


def test_nuitka_onefile_is_registered_as_source_build():
    from pyencase import _cli

    assert "make_nuitka_onefile" in _cli.BUILDS_FROM_SOURCES
    args = _cli._build_arg_parser().parse_args(["make_nuitka_onefile"])
    assert args.command == "make_nuitka_onefile"
