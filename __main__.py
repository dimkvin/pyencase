#!/usr/bin/env python3
"""
pyencase - точка входа: разбор аргументов и диспетчеризация команд.

Сами команды живут в соседних модулях по смыслу - _compile (сборка), _installer
(системный пакет и доставка), _submodules (git-сабмодули), _venv (обновление
зависимостей), _ui (Qt-инструменты), _codeform (упаковка кода в один файл),
_screenshot (скриншот offscreen-Qt), _extras (мелочи). Общий фундамент, которым
пользуются все - _core (конфигурация проекта, вывод в консоль, запуск процессов).
"""

import argparse
import os
import sys

from pathlib import Path
from subprocess import CompletedProcess, run

from . import _core
from ._codeform import OUTPUT_FILE, pack_code, unpack_code
from ._compile import pack_from_nuitka, pack_from_pyinstaller_dir, pack_from_pyinstaller_onefile
from ._core import (
    _ensure_uv_available,
    _fix_windows_path,
    is_linux,
    proj_conf_init,
    resolve_targets,
    set_mod_meta,
    shell,
)
from ._installer import deploy_dist_dir, install_package
from ._submodules import sync_submodules
from ._ui import convert_ui, run_designer
from ._venv import upgrade


######################## ======================== MAIN ======================== ########################
def _deploy_confirm_parent() -> argparse.ArgumentParser:
    """родительский парсер с -y/--yes и -n/--no (mutually exclusive) -
    переиспользуется через parents=[...] только у make/build/installer (а не
    глобально у всех команд - convert_ui/pack_code про deploy_dir знать не должны)"""

    parent = argparse.ArgumentParser(add_help=False)
    group = parent.add_mutually_exclusive_group()
    group.add_argument(
        "-y", "--yes", action="store_true",
        help="сразу ДА на вопрос 'отправить готовый exe/bin (или папку сборки у build) "
        "в deploy_dir?', без единого вопроса (см. [tool.pyencase].deploy_dir)",
    )
    group.add_argument("-n", "--no", action="store_true", help="сразу НЕТ на тот же вопрос")
    return parent


def _target_parent() -> argparse.ArgumentParser:
    """родительский парсер с необязательным позиционным build_target (см.
    resolve_targets в _core.py) - переиспользуется через parents=[...] у всех
    команд, реально собирающих проект (make/build/make_nuitka_debug/
    make_pyinstaller*/installer) - не нужен upgrade/sync/convert_ui/designer и
    остальным, не завязанным на конкретный proj_conf. Имя НЕ "target" - тот уже
    занят командой screenshot (путь к .py скрипту, другой смысл целиком)."""

    parent = argparse.ArgumentParser(add_help=False)
    parent.add_argument(
        "build_target", nargs="?", default="1",
        help="что собирать: '1'/'2'/'3'/... - номер цели по порядку объявления в "
        "[[tool.pyencase.targets]] (по умолчанию '1'; без единого [[targets]] "
        "вовсе - весь [tool.pyencase] как есть, тем же духом, что и раньше), "
        "'все'/'all' (все цели разом)",
    )
    return parent


def _build_arg_parser() -> argparse.ArgumentParser:
    "argparse не трогает ANSI-коды внутри строк - раскрашенное описание почти бесплатно, без кастомного HelpFormatter"

    usage_note = (
        f"{shell.palette.BIWhite}pyencase [аргумент]\n"
        "  - если pyencase установлен через pip (pip install pyencase)\n"
        "python3 -m tools.pyencase [аргумент]\n"
        f"  - если подключён сабмодулем внутри проекта (более общий случай){shell.palette.NC}"
        # запуск ПУТЁМ ФАЙЛА (python ./tools/pyencase/__main__.py) здесь раньше
        # предлагался третьим вариантом - он больше не работает в принципе: после
        # разбиения на модули (_core/_compile/...) файл, запущенный без пакета,
        # падает на первом же относительном импорте. Только -m, см. main()
    )

    parser = argparse.ArgumentParser(
        prog="pyencase",
        description=usage_note,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    subparsers = parser.add_subparsers(dest="command")
    deploy_parent = _deploy_confirm_parent()
    target_parent = _target_parent()

    subparsers.add_parser(
        "upgrade",
        help="обновление pyencase'а и зависимостей проекта до новейших версий "
        "(uv lock --upgrade + uv sync) - сама тоже зовёт sync (см. ниже)",
    )
    subparsers.add_parser(
        "sync",
        help="обновить/докачать git-сабмодули проекта (git, либо dulwich, если git "
        "не установлен - см. pip install pyencase[nogit])",
    )
    subparsers.add_parser(
        "make", parents=[deploy_parent, target_parent],
        help="залпом: build + installer (готовый пакет за 1 команду)",
    )
    subparsers.add_parser(
        "build", aliases=["make_nuitka"], parents=[deploy_parent, target_parent],
        help="только сборка проекта nuitka'й, без упаковки",
    )
    subparsers.add_parser(
        "make_nuitka_debug", parents=[target_parent],
        help="сборка проекта nuitka'й для отладки в 1 файл",
    )
    subparsers.add_parser(
        "make_pyinstaller", parents=[target_parent], help="сборка проекта pyinstaller'ом"
    )
    subparsers.add_parser(
        "make_pyinstaller_onefile", parents=[target_parent],
        help="сборка проекта pyinstaller'ом в 1 файл",
    )
    subparsers.add_parser("convert_ui", help="конвертировать qt-шные .ui в .py файлы")
    subparsers.add_parser(
        "installer", parents=[deploy_parent, target_parent],
        help="собрать системный пакет (.deb/Inno Setup .exe) из готовой Nuitka-сборки, "
        "см. [tool.pyencase.installer] в pyproject.toml",
    )
    subparsers.add_parser("designer", help="запустить редактор qt-шных .ui файлов")

    screenshot_parser = subparsers.add_parser(
        "screenshot",
        help="сграбить окна offscreen-Qt-скрипта в PNG без живого дисплея (см. _screenshot.py) - "
        "свой проект или чужой, годится и по SSH без монитора",
    )
    screenshot_parser.add_argument(
        "target", help="путь к запускаемому .py скрипту (сам поднимает QApplication)"
    )
    screenshot_parser.add_argument(
        "output", nargs="?", default="screenshot",
        help="префикс имени файла(ов) - по умолчанию 'screenshot' в текущей директории",
    )
    screenshot_parser.add_argument(
        "--wait-ms", type=int, default=500,
        help="сколько ждать (мс) после старта event loop цели перед захватом (по умолчанию 500)",
    )

    pack_code_parser = subparsers.add_parser(
        "pack_code", help="упаковать весь код в 1 файл для удобной пересылки"
    )
    pack_code_parser.add_argument(
        "src_dir", nargs="?", default=Path(), type=Path,
        help="что паковать (по умолчанию - текущая директория)",
    )
    pack_code_parser.add_argument(
        "dump_file", nargs="?", default=Path(OUTPUT_FILE), type=Path,
        help=f"куда (по умолчанию - {OUTPUT_FILE})",
    )

    unpack_code_parser = subparsers.add_parser(
        "unpack_code", help="распаковать весь код из 1 файла"
    )
    unpack_code_parser.add_argument(
        "dump_file", nargs="?", default=Path(OUTPUT_FILE), type=Path,
        help=f"откуда (по умолчанию - {OUTPUT_FILE})",
    )
    unpack_code_parser.add_argument(
        "dest_dir", nargs="?", default=Path(), type=Path,
        help="куда распаковать (по умолчанию - текущая директория)",
    )

    subparsers.add_parser("help", aliases=["HELP", "НЕГР"], help="вывод этой справки")

    return parser


def _dispatch(argv: list[str]) -> int:
    "разбор уже-без-имени-программы argv через argparse и диспетчеризация - вызывается уже ВНУТРИ venv (см. main())"

    _fix_windows_path()
    # ОДИН раз на весь запуск, до разбора конкретной команды - см. её докстринг

    parser = _build_arg_parser()
    args = parser.parse_args(argv)

    if args.command is None:
        # без аргументов - справка, а не угадывание действия (тот же UX, что и раньше)
        parser.print_help()
        return 0

    _core.proj_conf = proj_conf_init()
    # Читаем toml с параметрами проекта (в стандартной библиотеке, ставить нечего).
    # Присваиваем АТРИБУТ модуля _core, не своё локальное имя: конфигурацию читают
    # все остальные модули пакета, и читают её как _core.proj_conf - импортом
    # имени они получили бы копию ссылки на момент импорта, то есть пустоту

    if _core.proj_conf == {}:
        shell.print(
            "Не найден файл конфигурации проекта pyproject.toml ([project]/[tool.pyencase])",
            shell.palette.BIRed,
            shell.fillers.warning,
        )
        return 1

    force = True if getattr(args, "yes", False) else (False if getattr(args, "no", False) else None)
    "готовый ответ на deploy_package/deploy_dist_dir - см. _deploy_confirm_parent; None - спросить как обычно"

    target_confs: list[dict] | None = None
    if hasattr(args, "build_target"):
        # команды без _target_parent (upgrade/sync/convert_ui/screenshot/...)
        # вообще не знают про build_target - resolve_targets тут не звать
        try:
            target_confs = resolve_targets(args.build_target)
        except ValueError as exc:
            shell.print(str(exc), shell.palette.BIRed, shell.fillers.warning)
            return 1

    match args.command:
        case "upgrade":
            upgrade()

        case "sync":
            result = sync_submodules()
            # sync_submodules() отдаёт то, что вернул её внутренний путь: bool
            # (нет сабмодулей / dulwich-путь) или CompletedProcess (системный git) -
            # тут нужен именно код возврата процесса, а не просто "объект не None"
            ok = result.returncode == 0 if isinstance(result, CompletedProcess) else bool(result)
            return 0 if ok else 1

        case "make":
            # дефолтный залповый путь - "хочу готовый пакет, не буду разбираться,
            # из чего он состоит": собрать nuitka'й и сразу упаковать в .deb/.exe.
            # Раздельные шаги (build/installer) остаются для тех, кому нужно
            # тормознуть между ними (проверить сборку до упаковки и т.п.). sync
            # (git-сабмодули И uv-зависимости) сюда НЕ входит - это отдельная,
            # осознанная команда (`pyencase sync`/`upgrade`), не подразумеваемый
            # побочный шаг перед сборкой - см. её докстринг про опасность.
            # convert_ui() - ДРУГОЕ дело: чистая локальная генерация .py из .ui,
            # без сети и без риска снести тулчейн (в отличие от uv sync) - её
            # уборка отсюда коммитом 55cd131 была коллатеральным ущербом заодно
            # с уборкой опасного uv_sync, не отдельным осознанным решением, и на
            # практике дала ровно ту тихую беду, о которой предупреждал докстринг
            # _venv.py::upgrade() - собранное приложение молча получало
            # УСТАРЕВШИЕ ui_*.py (например .ui обновили `mb_connect`, а собранный
            # Launcher его не видел вовсе). Возвращена ОДИН раз на всю команду
            # (не в цикле по target_conf) - конвертация общая на проект, не per-target
            convert_ui()
            for target_conf in target_confs:
                _core.proj_conf = target_conf
                set_mod_meta()
                if not pack_from_nuitka():
                    # раньше шли в install_package() и при упавшей компиляции -
                    # тот пытался упаковать частично собранный (или вовсе
                    # пустой) .dist, падал своей отдельной непонятной ошибкой
                    # (Inno Setup "No files found..."), а настоящая причина
                    # (сама Nuitka упала) терялась
                    return 1
                result = install_package(force=force)
                if result != 0:
                    return result
            return 0

        case "build" | "make_nuitka":
            # только компиляция - без упаковки в системный пакет (см. "make" выше
            # и "installer" ниже). make_nuitka - прежнее имя, оставлено синонимом.
            # Упаковки тут нет, поэтому "отправить" - сама папка сборки целиком
            # (см. deploy_dist_dir), а не готовый .deb/.exe
            convert_ui()  # см. комментарий у "make" выше про 55cd131
            for target_conf in target_confs:
                _core.proj_conf = target_conf
                set_mod_meta()
                if not pack_from_nuitka():
                    return 1
                deploy_dist_dir(force=force)
            return 0

        case "make_nuitka_debug":
            convert_ui()  # см. комментарий у "make" выше про 55cd131
            for target_conf in target_confs:
                _core.proj_conf = target_conf
                set_mod_meta()
                if not pack_from_nuitka(True):
                    return 1
            return 0

        case "make_pyinstaller":
            convert_ui()  # см. комментарий у "make" выше про 55cd131
            for target_conf in target_confs:
                _core.proj_conf = target_conf
                set_mod_meta()
                pack_from_pyinstaller_dir()

        case "make_pyinstaller_onefile":
            convert_ui()  # см. комментарий у "make" выше про 55cd131
            for target_conf in target_confs:
                _core.proj_conf = target_conf
                set_mod_meta()
                pack_from_pyinstaller_onefile()

        case "convert_ui":
            convert_ui()

        case "installer":
            for target_conf in target_confs:
                _core.proj_conf = target_conf
                result = install_package(force=force)
                if result != 0:
                    return result
            return 0

        case "designer":
            run_designer()
            convert_ui()

        case "screenshot":
            from tools.pyencase._screenshot import main as screenshot_main

            return screenshot_main([args.target, args.output, str(args.wait_ms)])

        case "pack_code":
            pack_code(args.src_dir, args.dump_file)

        case "unpack_code":
            unpack_code(args.dump_file, args.dest_dir)

        case "help" | "HELP" | "НЕГР":
            parser.print_help()

    return 0


def _already_in_venv() -> bool:
    """мы уже внутри КАКОГО-ТО venv? Проверяем ДВУМЯ независимыми признаками, а не
    только VIRTUAL_ENV - тот выставляется исключительно активацией шелла (source
    activate/Activate.ps1) и остаётся пустым, если venv-python запущен НАПРЯМУЮ по
    пути (.venv/bin/python -m ..., тот же путь, которым его вызывает отладчик IDE
    или прямой абсолютный путь в терминале) - хотя интерпретатор уже честно
    работает внутри venv. sys.prefix != sys.base_prefix - штатный признак самого
    интерпретатора (venv/virtualenv, включая созданные uv, кладут pyvenv.cfg и
    сами выставляют эту разницу), не зависит от того, КАК его запустили - именно
    он и был упущен, из-за чего main() пытался перезапускаться через uv даже
    будучи уже внутри нужного .venv (см. баг: AttributeError на свежесобранный UI
    после pull - пользователь запускал .venv/bin/python напрямую, без activate)"""

    return os.environ.get("VIRTUAL_ENV") is not None or sys.prefix != sys.base_prefix


def _find_project_venv_python() -> Path | None:
    """путь к python уже существующего .venv рядом с проектом (проверяем в
    текущей папке и на 1 уровень выше - тот же неглубокий поиск, что и
    proj_conf_init делает для pyproject.toml, см. её докстринг), если такой
    .venv уже есть - None, если нет.

    Нужен для того, чтобы main() не тащил uv в СОВСЕМ постороннюю систему
    python при первом же случайном запуске не тем интерпретатором (например
    голым `python`, который на многих Linux-дистрибутивах - системный python
    без pip вовсе, см. PEP 668 - "externally managed environment"): если
    рабочий .venv уже кем-то создан и настроен раньше (например тем же uv run
    изнутри него самого), логичнее перезапуститься ЧЕРЕЗ НЕГО напрямую, а не
    пытаться поставить uv туда, откуда нас позвали"""

    exe_name = "python.exe" if not is_linux() else "python"
    subpath = Path(".venv") / ("Scripts" if not is_linux() else "bin") / exe_name

    for base in (Path(), Path("..")):
        candidate = (base / subpath).absolute()
        if candidate.exists():
            return candidate

    return None


def main(argv: list[str]) -> int:
    """точка входа - если ещё не внутри НИКАКОГО venv (см. _already_in_venv), сама
    себя перезапускает: если рядом уже есть готовый .venv (см.
    _find_project_venv_python) - напрямую через его python, иначе через `uv run`
    (см. _ensure_uv_available/_uv_sync) - та сама создаст/синхронизирует .venv по
    workspace-lock'у ХОЗЯЙСКОГО проекта (см. [tool.uv.workspace] в его
    pyproject.toml) и перезапустит нас же уже внутри. Уже внутри - обычный
    разбор argparse. argv - как есть, списком (не пересобирается в shell-строку -
    раньше именно так и ловилась хрупкость путей с пробелами/спецсимволами)"""

    if not _already_in_venv():
        self_module = ["-m", __package__ or "pyencase"]
        """чем перезапускать САМИХ СЕБЯ - МОДУЛЕМ (-m пакет), а не путём файла.
        Раньше здесь стоял str(Path(__file__).absolute()) - и это работало,
        пока весь pyencase был одним монолитным __main__.py без единого
        относительного импорта. После разбиения на модули (_core/_compile/...)
        запуск файлом оставляет ребёнка БЕЗ пакета, и первый же `from . import
        _core` падает "attempted relative import with no known parent package"
        ещё на импортах, до любой команды. __package__ берём у себя же: при
        обычном `python -m tools.pyencase` это "tools.pyencase" (сабмодуль
        внутри хозяйского проекта), у установленного пакетом - "pyencase"
        (см. cli_entrypoint/[project.scripts]) - так работает в обоих случаях,
        без зашитого имени хозяйской папки"""

        venv_python = _find_project_venv_python()
        if venv_python is not None:
            result = run([str(venv_python), *self_module, *argv[1:]])
            return result.returncode

        uv_path = _ensure_uv_available()
        # --all-packages/--all-extras ОБЯЗАТЕЛЬНЫ уже на этом, самом первом sync'е
        # (не только в _uv_sync) - без них uv run по умолчанию ставит только
        # корневой проект (Barriator), пропуская зависимости pyencase (nuitka/
        # pyinstaller/qrcode) - проверено эмпирически, см. докстринг _uv_sync
        result = run(
            [uv_path, "run", "--all-packages", "--all-extras", "python",
             *self_module, *argv[1:]]
        )
        return result.returncode

    return _dispatch(argv[1:])


def cli_entrypoint():
    "точка входа консольного скрипта pyencase (см. [project.scripts] в pyproject.toml) - main() ждёт argv руками, а не через параметры"

    sys.exit(main(sys.argv))


if __name__ == "__main__":
    cli_entrypoint()

######################## ======================== MAIN END ======================== ########################
