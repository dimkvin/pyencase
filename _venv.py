"""Команды окружения работают до создания .venv, в том числе на Python 3.8."""

import argparse
import os
import shutil
import sys
from pathlib import Path

from . import _env, _uv
from ._console import shell
from ._diag import Problem, resolve_problem


def add_commands(subparsers):
    parser = subparsers.add_parser("upgrade", help="обновить только окружение Python, без Git и генерации Qt")
    parser.add_argument("--uv", type=Path, help="исполняемый файл uv или uv.exe, например с флешки")
    parser.add_argument("--offline", action="store_true", help="не скачивать uv, использовать локальный кэш пакетов")
    parser.add_argument("--sync-only", action="store_true", help="установить зависимости без uv lock --upgrade")
    subparsers.add_parser("uv-path", help="показать путь к uv без загрузки и подготовки проекта")


def dispatch(argv):
    parser = argparse.ArgumentParser(prog="pyencase")
    add_commands(parser.add_subparsers(dest="command", required=True))
    return execute(parser.parse_args(argv))


def execute(args):
    package_dir = Path(__file__).resolve().parent
    root = _env.find_project_root(Path.cwd(), package_dir)
    if args.command == "uv-path":
        uv = _uv.find_uv(root)
        if uv:
            print(Path(shutil.which(uv) or uv).absolute())
            return 0
        print(f"Рабочий uv не найден. Кэш: {_uv.cache_root()}. Укажи PYENCASE_UV.", file=sys.stderr)
        return 1

    if root is None:
        print("Не найден pyproject.toml. Запусти upgrade из каталога проекта.", file=sys.stderr)
        return 1

    if args.uv is not None:
        uv = str(args.uv.expanduser().absolute())
        if not Path(uv).is_file() or not _uv.uv_version(uv):
            print(f"Не удалось запустить {uv} --version. Проверь файл и права запуска.", file=sys.stderr)
            return 1
    else:
        uv = _uv.find_uv(root)
        if uv:
            uv = str(Path(shutil.which(uv) or uv).absolute())
        if not uv and os.environ.get(_uv.PATH_ENV):
            print(f"Не работает {_uv.PATH_ENV}={os.environ[_uv.PATH_ENV]}", file=sys.stderr)
            return 1
    offline = args.offline or os.environ.get("UV_OFFLINE", "").lower() in ("1", "true", "yes")
    if not uv and offline:
        print("Автономный режим: укажи --uv /путь/к/uv или PYENCASE_UV.", file=sys.stderr)
        return 1

    shell.enable_file_log(root / "output" / "pyencase.log")

    def sync():
        executable = uv or _uv.install_uv(root)
        shell.print(f"uv: {executable}")
        return _env.sync_venv(root, package_dir, executable, upgrade=not args.sync_only, offline=offline)

    title = "Устанавливаю зависимости (uv sync)" if args.sync_only else "Обновляю зависимости (uv lock --upgrade + uv sync)"
    return 0 if resolve_problem(Problem(key="upgrade-sync", title=title, heal=sync)) else 1
