"""
Лончер pyencase: довести машину от "только что склонировали" до "можно собирать"
и лишь потом запустить саму команду.

    python3 -m tools.pyencase build
        -> git-сабмодули на месте?          (нет - докачиваем)
        -> uv есть?                         (нет - скачиваем с PyPI, без pip/sudo)
        -> .venv свежий (штамп pyproject+uv.lock)?  (нет - uv sync)
        -> запуск команды ВНУТРИ .venv (python из .venv, не системный)

Каждый шаг - проверка + автоисправление (см. _env, _diag). Исправили - лончер
перезапускает pyencase с самого начала (не "продолжаем с того же места": после
докачки сабмодулей/установки пакетов состояние процесса могло устареть) и
проверяет всё заново, пока не дойдёт до команды или не упрётся в то, что сам
исправить не может - тогда печатает конкретный диагноз (что не так, что делать), а
не трассировку. Цикл ограничен (MAX_ROUNDS), а одно и то же лечение дважды не
пробуется (см. _diag.already_tried) - бесконечно крутиться по кругу нечему.

Только синтаксис Python 3.8 (см. _console): лончер работает на СИСТЕМНОМ python,
который может быть старше, чем нужен самой pyencase.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import List, Optional

from . import _env, _sysdeps, _venv
from ._console import EXIT_RESTART, shell
from ._diag import STATE_ENV, HealFailed, Problem, handle_problem, new_state_file, report_problem

MAX_ROUNDS = 6
"сколько раз всего запускать pyencase сначала (первый запуск + перезапуски после исправлений)"

READY_ENV = "PYENCASE_ENV_READY"
"лончер выставляет ребёнку (python из .venv): 'окружение уже проверено, повторно не проверяй'"

SKIP_ENV = "PYENCASE_NO_BOOTSTRAP"
"аварийный выключатель: PYENCASE_NO_BOOTSTRAP=1 - запустить команду как есть, без проверок окружения"

LEVEL_NONE = 0
"команде не нужен ни проект, ни окружение (справка, упаковка кода, скриншот, vsix)"
LEVEL_SUBMODULES = 1
"нужен проект и git (sync) - но не окружение: команда как раз для того, когда окружения ещё нет"
LEVEL_ENV = 2
"команде нужен готовый проект: сабмодули, uv, свежий .venv"

COMMAND_LEVELS = {
    "help": LEVEL_NONE,
    "HELP": LEVEL_NONE,
    "НЕГР": LEVEL_NONE,
    "pack_code": LEVEL_NONE,
    "unpack_code": LEVEL_NONE,
    "patch_feedback": LEVEL_NONE,
    "screenshot": LEVEL_NONE,
    "vsix": LEVEL_NONE,
    "sync": LEVEL_SUBMODULES,
    "upgrade": LEVEL_ENV,
    "uv-path": LEVEL_NONE,
    "tui": LEVEL_NONE,
    "publish": LEVEL_NONE,
    "run": LEVEL_ENV,
    "make": LEVEL_ENV,
    "build": LEVEL_ENV,
    "make_nuitka": LEVEL_ENV,
    "make_nuitka_debug": LEVEL_ENV,
    "make_nuitka_onefile": LEVEL_ENV,
    "make_pyinstaller": LEVEL_ENV,
    "make_pyinstaller_onefile": LEVEL_ENV,
    "convert_ui": LEVEL_ENV,
    "installer": LEVEL_ENV,
    "flash": LEVEL_ENV,
    "designer": LEVEL_ENV,
    "doctor": LEVEL_ENV,
    "scene": LEVEL_ENV,
}
"""какому уровню подготовки соответствует каждая команда (по имени, включая синонимы).
Незнакомая команда - LEVEL_NONE: пусть argparse внутри _cli сам скажет, что такой нет.
Список сверяется с настоящим парсером тестом (tests/test_pyencase_bootstrap.py) - забыть
внести сюда новую команду нельзя"""


def first_command(args: List[str]) -> Optional[str]:
    "первая команда в аргументах (не флаг) - None, если её нет (тогда pyencase просто покажет справку)"

    for arg in args:
        if not arg.startswith("-"):
            return arg

    return None


def _run_cli(args: List[str]) -> int:
    "выполнить саму команду в ЭТОМ процессе (см. _cli.run_cli)"

    try:
        from ._cli import run_cli
    except SyntaxError as exc:
        version = "%d.%d" % sys.version_info[:2]
        report_problem(
            Problem(
                key="python-too-old",
                title=f"Этот Python ({version}) слишком старый для pyencase",
                details=str(exc),
                hints=[
                    "Нужен Python 3.11+. Для команд, работающих с окружением проекта (make, build, ...) "
                    "это не требуется - pyencase сам создаст .venv с подходящим Python (через uv)",
                    "Для остальных команд (справка, pack_code, screenshot) поставь python 3.11+",
                ],
            )
        )
        return 1

    return run_cli(args)


def _warn_if_sudo():
    "make/pyencase через sudo оставят .venv и кэши во владении root - потом без sudo не удалить и не обновить"

    if hasattr(os, "geteuid") and os.geteuid() == 0 and os.environ.get("SUDO_USER"):
        shell.print(
            "pyencase запущен через sudo: созданные .venv и кэш станут принадлежать root и "
            "потом мешать обычному пользователю. Запускай без sudo (sudo pyencase попросит сам, "
            "когда понадобится)",
            shell.palette.BIYellow,
            shell.fillers.warning,
        )


def _sync_command(root: Path) -> int:
    """команда sync: git submodule update --init --recursive. Реализована здесь, а не
    в _cli, потому что нужна как раз тогда, когда окружения ещё нет"""

    if shutil.which("git") is None:
        return handle_problem(
            Problem(
                key="git-install",
                title="git не установлен - сабмодули не скачать",
                hints=["Поставь git (Debian/Ubuntu: sudo apt install git) и повтори"],
                heal=lambda: _sysdeps.offer_install(["git"], why="Без git сабмодули не скачать"),
            )
        )

    try:
        _env.update_submodules(root)
    except HealFailed as exc:
        return handle_problem(
            Problem(
                key="submodules-sync:failed",
                title="git submodule update не удался",
                details=exc.details,
                hints=exc.hints,
            )
        )

    shell.print(
        "Сабмодули на месте и соответствуют зафиксированным коммитам", shell.palette.BIGreen, shell.fillers.caption
    )
    return 0


def _inside(venv: Path) -> bool:
    "мы уже работаем на python из этого venv?"

    try:
        return Path(sys.prefix).resolve() == venv.resolve()
    except OSError:
        return False


def _one_pass(package: str, args: List[str]) -> int:
    """Один проход: проверить/починить всё, что нужно команде, и выполнить её.
    EXIT_RESTART - что-то починили, надо начинать сначала; иначе - код команды/ошибки"""

    command = first_command(args)
    if command in ("tui", "publish") and not _inside(_env.venv_dir(Path.cwd())):
        # Подмодуль может запускаться системным Python, а extra tui установлен в .venv.
        # Сам просмотр проекта не должен синхронизировать зависимости или Git.
        if package.startswith("tools.") and (Path.cwd() / "tools" / "pyencase").resolve() == Path(__file__).resolve().parent:
            python = _env.venv_python(_env.venv_dir(Path.cwd()))
            if python.is_file():
                return subprocess.run([str(python), "-m", package, *args]).returncode
    if args and args[0] in ("upgrade", "uv-path"):
        # Само обновление и есть подготовка окружения. Нельзя предварительно
        # синхронизировать .venv, скачивать uv или требовать Git.
        return _venv.dispatch(args)
    if args in (["run", "--help"], ["run", "-h"]):
        return _run_cli(args)
    level = COMMAND_LEVELS.get(command or "", LEVEL_NONE)
    package_dir = Path(__file__).resolve().parent

    root = _env.find_project_root(Path.cwd(), package_dir) if level > LEVEL_NONE else None
    if root is None:
        # команде проект не нужен - или проекта нет (тогда _cli сама ругнётся на
        # отсутствие pyproject.toml понятным сообщением)
        return _run_cli(args)

    os.chdir(root)
    # относительные пути (.venv, pyproject.toml, src/...) дальше везде считаются от корня
    shell.enable_file_log(root / "output" / "pyencase.log")
    _warn_if_sudo()

    if command == "sync":
        return _sync_command(root)

    if os.environ.get(READY_ENV) == str(_env.venv_dir(root)) and _inside(_env.venv_dir(root)):
        return _run_cli(args)
        # нас запустил родительский лончер, уже всё проверивший, - повторять незачем

    problem = _env.check_submodules(root)
    if problem is not None:
        return handle_problem(problem)

    if command != "run" and not _env.is_uv_managed(root):
        return _run_cli(args)
        # проект без uv.lock/[tool.uv] (например pip-установленный pyencase на чужом
        # проекте) - окружение там не наше дело, работаем как раньше, в текущем python

    problem = _env.check_venv(root, package_dir, inexact=command == "run")
    if problem is not None:
        return handle_problem(problem)

    venv = _env.venv_dir(root)
    if _inside(venv):
        return _run_cli(args)

    env = dict(os.environ)
    env[READY_ENV] = str(venv)
    if command == "run" or package == "_pyencase_source":
        # Установленная отдельно команда не обязана быть зависимостью проекта.
        # Загружаем этот же pyencase, не добавляя чужой site-packages в PYTHONPATH.
        return subprocess.run([str(_env.venv_python(venv)), str(package_dir / "__main__.py"), *args], env=env).returncode
    return subprocess.run([str(_env.venv_python(venv)), "-m", package, *args], env=env).returncode


def main(package: str, args: List[str]) -> int:
    """Точка входа лончера. package - имя пакета pyencase для `python -m` (обычно
    'tools.pyencase', у pip-установленного - 'pyencase'). Владелец цикла - самый
    внешний лончер (тот, кого запустили руками/make): он и перезапускает pyencase
    после исправлений. Лончеры-дети (python из .venv, перезапуски) владельцем не
    являются - отдают код наверх как есть"""

    if os.environ.get(SKIP_ENV):
        return _run_cli(args)

    owner = STATE_ENV not in os.environ
    state_path = None
    if owner:
        state_path = new_state_file()
        os.environ[STATE_ENV] = state_path

    try:
        code = _one_pass(package, args)
        rounds = 1

        while owner and code == EXIT_RESTART:
            # Код 75 может вернуть само приложение. Повторять его запуск нельзя.
            if first_command(args) == "run" and "app-exit-75" in Path(state_path).read_text(encoding="utf-8").splitlines():
                break
            if rounds >= MAX_ROUNDS:
                report_problem(
                    Problem(
                        key="restart-limit",
                        title=f"pyencase перезапускался {MAX_ROUNDS} раз подряд, но так и не дошёл до команды",
                        details="Каждое исправление находило следующую проблему - остановился, чтобы не крутиться вечно",
                        hints=[
                            "Посмотри выше, что исправлялось на каждом круге, и лог output/pyencase.log; "
                            "перезапусти вручную: make (или python3 -m tools.pyencase ...)"
                        ],
                    )
                )
                return 1

            rounds += 1
            shell.print(
                f"Круг {rounds} из {MAX_ROUNDS}: pyencase заново, с самого начала",
                shell.palette.Cyan,
                shell.fillers.caption,
            )
            entry = [str(Path(__file__).with_name("__main__.py"))] if package == "_pyencase_source" else ["-m", package]
            code = subprocess.run([sys.executable, *entry, *args]).returncode

        return code
    except KeyboardInterrupt:
        shell.print("Прервано (Ctrl+C)", shell.palette.BIYellow, shell.fillers.warning)
        return 130
    finally:
        if state_path is not None:
            os.environ.pop(STATE_ENV, None)
            try:
                os.remove(state_path)
            except OSError:
                pass
