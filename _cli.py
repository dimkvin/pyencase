"""
pyencase - команды: разбор аргументов и диспетчеризация (см. run_cli).

Сами команды живут в соседних модулях по смыслу - _compile (сборка), _installer
(системный пакет и доставка), _submodules (git-сабмодули), _venv (обновление
зависимостей), _ui (Qt-инструменты), _codeform (упаковка кода в один файл),
_screenshot (скриншот offscreen-Qt), _preflight (проверка машины и doctor),
_extras (мелочи). Общий фундамент, которым пользуются все - _core (конфигурация
проекта, запуск процессов), _console (вывод).

Сюда дело доходит уже ПОСЛЕ лончера (_bootstrap): git-сабмодули на месте, uv и
.venv готовы, мы работаем на python из .venv. Сам лончер живёт отдельно и написан
синтаксисом попроще, потому что должен пережить и старый системный python.
"""

import argparse
from pathlib import Path

from . import _core
from ._codeform import OUTPUT_FILE, pack_code, unpack_code
from ._compile import pack_from_nuitka, pack_from_pyinstaller_dir, pack_from_pyinstaller_onefile
from ._console import EXIT_RESTART, RestartRequested
from ._core import (
    _add_venv_scripts_to_path,
    proj_conf_init,
    resolve_targets,
    set_mod_meta,
    shell,
)
from ._installer import deploy_dist_dir, install_package
from ._preflight import preflight, run_doctor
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
        "-y",
        "--yes",
        action="store_true",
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
        "build_target",
        nargs="?",
        default="1",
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
        help="поднять зависимости проекта (и pyencase) до НОВЕЙШИХ версий: uv lock --upgrade + "
        "uv sync. Единственная команда, что двигает версии - остальные ставят строго по uv.lock",
    )
    subparsers.add_parser(
        "sync",
        help="обновить/докачать git-сабмодули проекта (git, либо dulwich, если git "
        "не установлен - см. pip install pyencase[nogit])",
    )
    subparsers.add_parser(
        "make",
        parents=[deploy_parent, target_parent],
        help="залпом: build + installer (готовый пакет за 1 команду)",
    )
    subparsers.add_parser(
        "build",
        aliases=["make_nuitka"],
        parents=[deploy_parent, target_parent],
        help="только сборка проекта nuitka'й, без упаковки",
    )
    subparsers.add_parser(
        "make_nuitka_debug",
        parents=[target_parent],
        help="сборка проекта nuitka'й для отладки в 1 файл",
    )
    subparsers.add_parser("make_pyinstaller", parents=[target_parent], help="сборка проекта pyinstaller'ом")
    subparsers.add_parser(
        "make_pyinstaller_onefile",
        parents=[target_parent],
        help="сборка проекта pyinstaller'ом в 1 файл",
    )
    subparsers.add_parser("convert_ui", help="конвертировать qt-шные .ui в .py файлы")
    subparsers.add_parser(
        "installer",
        parents=[deploy_parent, target_parent],
        help="собрать системный пакет (.deb/Inno Setup .exe) из готовой Nuitka-сборки, "
        "см. [tool.pyencase.installer] в pyproject.toml",
    )
    subparsers.add_parser("designer", help="запустить редактор qt-шных .ui файлов")
    subparsers.add_parser(
        "doctor",
        help="проверить, всё ли готово к сборке (uv, .venv, сабмодули, компилятор, patchelf, "
        "dpkg-deb, сеть) и что именно ставить, если чего-то нет - ничего не меняет",
    )

    screenshot_parser = subparsers.add_parser(
        "screenshot",
        help="сграбить окна offscreen-Qt-скрипта в PNG без живого дисплея (см. _screenshot.py) - "
        "свой проект или чужой, годится и по SSH без монитора",
    )
    screenshot_parser.add_argument("target", help="путь к запускаемому .py скрипту (сам поднимает QApplication)")
    screenshot_parser.add_argument(
        "output",
        nargs="?",
        default="screenshot",
        help="префикс имени файла(ов) - по умолчанию 'screenshot' в текущей директории",
    )
    screenshot_parser.add_argument(
        "--wait-ms",
        type=int,
        default=500,
        help="сколько ждать (мс) после старта event loop цели перед захватом (по умолчанию 500)",
    )

    pack_code_parser = subparsers.add_parser("pack_code", help="упаковать весь код в 1 файл для удобной пересылки")
    pack_code_parser.add_argument(
        "src_dir",
        nargs="?",
        default=Path(),
        type=Path,
        help="что паковать (по умолчанию - текущая директория)",
    )
    pack_code_parser.add_argument(
        "dump_file",
        nargs="?",
        default=Path(OUTPUT_FILE),
        type=Path,
        help=f"куда (по умолчанию - {OUTPUT_FILE})",
    )

    unpack_code_parser = subparsers.add_parser("unpack_code", help="распаковать весь код из 1 файла")
    unpack_code_parser.add_argument(
        "dump_file",
        nargs="?",
        default=Path(OUTPUT_FILE),
        type=Path,
        help=f"откуда (по умолчанию - {OUTPUT_FILE})",
    )
    unpack_code_parser.add_argument(
        "dest_dir",
        nargs="?",
        default=Path(),
        type=Path,
        help="куда распаковать (по умолчанию - текущая директория)",
    )

    subparsers.add_parser("help", aliases=["HELP", "НЕГР"], help="вывод этой справки")

    return parser


def run_cli(argv: list[str]) -> int:
    """выполнить команду (argv - без имени программы) в ЭТОМ процессе. Зовётся
    лончером (_bootstrap) уже внутри venv. RestartRequested - причина сбоя
    исправлена, начать сначала - превращается в EXIT_RESTART, а сам перезапуск делает
    владелец цикла (см. _bootstrap.main)"""

    try:
        return _dispatch(argv)
    except RestartRequested as exc:
        shell.print(f"Перезапуск: {exc}", shell.palette.BIYellow, shell.fillers.caption)
        return EXIT_RESTART


def _dispatch(argv: list[str]) -> int:
    "разбор argv через argparse и диспетчеризация"

    _add_venv_scripts_to_path()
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

    if target_confs is not None:
        # долгая сборка - сначала убедиться, что для неё есть всё (иначе узнаем об
        # отсутствии patchelf/dpkg-deb через полчаса компиляции)
        code = preflight(args.command, target_confs)
        if code is not None:
            return code

    match args.command:
        case "upgrade":
            return 0 if upgrade() else 1

        case "sync":
            return 0 if sync_submodules() else 1

        case "make":
            # дефолтный залповый путь - "хочу готовый пакет, не буду разбираться,
            # из чего он состоит": собрать nuitka'й и сразу упаковать в .deb/.exe.
            # Раздельные шаги (build/installer) остаются для тех, кому нужно
            # тормознуть между ними (проверить сборку до упаковки и т.п.).
            # Окружение (git-сабмодули, uv, .venv по uv.lock) к этому моменту уже
            # приведено в порядок лончером (_bootstrap) - но ТОЛЬКО когда чего-то
            # не хватало или pyproject.toml/uv.lock изменились; версии пакетов он
            # не поднимает (это делает лишь `pyencase upgrade`), так что сборка
            # воспроизводима.
            # convert_ui() - ДРУГОЕ дело: чистая локальная генерация .py из .ui,
            # без сети и без риска снести тулчейн (в отличие от голого uv sync) -
            # её уборка отсюда коммитом 55cd131 была коллатеральным ущербом заодно
            # с уборкой опасного uv_sync, не отдельным осознанным решением, и на
            # практике дала ровно ту тихую беду, о которой предупреждал докстринг
            # _venv.py::upgrade() - собранное приложение молча получало
            # УСТАРЕВШИЕ ui_*.py (например .ui обновили `mb_connect`, а собранный
            # Launcher его не видел вовсе). Возвращена ОДИН раз на всю команду
            # (не в цикле по target_conf) - конвертация общая на проект, не per-target
            convert_ui()
            for target_conf in target_confs or []:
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
            for target_conf in target_confs or []:
                _core.proj_conf = target_conf
                set_mod_meta()
                if not pack_from_nuitka():
                    return 1
                deploy_dist_dir(force=force)
            return 0

        case "make_nuitka_debug":
            convert_ui()  # см. комментарий у "make" выше про 55cd131
            for target_conf in target_confs or []:
                _core.proj_conf = target_conf
                set_mod_meta()
                if not pack_from_nuitka(True):
                    return 1
            return 0

        case "make_pyinstaller":
            convert_ui()  # см. комментарий у "make" выше про 55cd131
            for target_conf in target_confs or []:
                _core.proj_conf = target_conf
                set_mod_meta()
                pack_from_pyinstaller_dir()

        case "make_pyinstaller_onefile":
            convert_ui()  # см. комментарий у "make" выше про 55cd131
            for target_conf in target_confs or []:
                _core.proj_conf = target_conf
                set_mod_meta()
                pack_from_pyinstaller_onefile()

        case "convert_ui":
            convert_ui()

        case "installer":
            for target_conf in target_confs or []:
                _core.proj_conf = target_conf
                result = install_package(force=force)
                if result != 0:
                    return result
            return 0

        case "designer":
            run_designer()
            convert_ui()

        case "doctor":
            return run_doctor(resolve_targets("all"))

        case "screenshot":
            from ._screenshot import main as screenshot_main

            return screenshot_main([args.target, args.output, str(args.wait_ms)])

        case "pack_code":
            pack_code(args.src_dir, args.dump_file)

        case "unpack_code":
            unpack_code(args.dump_file, args.dest_dir)

        case "help" | "HELP" | "НЕГР":
            parser.print_help()

    return 0


######################## ======================== MAIN END ======================== ########################
