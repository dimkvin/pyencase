"""
pyencase - команды: разбор аргументов и диспетчеризация (см. run_cli).

Сами команды живут в соседних модулях по смыслу - _compile (сборка), _installer
(системный пакет и доставка), _submodules (git-сабмодули), _venv (обновление
зависимостей), _ui (Qt-инструменты), _codeform (упаковка кода в один файл),
_preflight (проверка машины и doctor), _vsix (ссылка на расширение VS Code). Отдельный
раздел - "ПО для ИИ" (AI_TOOLS): инструменты, которыми Claude Code смотрит на проект сам,
- _screenshot (снимок окон готового скрипта) и _scene (сценарий окон: шаги, снимки,
описание окна). Общий фундамент, которым пользуются все -
_core (конфигурация проекта, запуск процессов), _console (вывод).

Сюда дело доходит уже ПОСЛЕ лончера (_bootstrap): git-сабмодули на месте, uv и
.venv готовы, мы работаем на python из .venv. Сам лончер живёт отдельно и написан
синтаксисом попроще, потому что должен пережить и старый системный python.
"""

import argparse
import shutil
import textwrap
from collections.abc import Callable
from pathlib import Path

from . import _bootstrap, _core, _venv
from ._codeform import OUTPUT_FILE, pack_code, patch_feedback, unpack_code
from ._compile import pack_from_nuitka, pack_from_nuitka_onefile, pack_from_pyinstaller
from ._console import EXIT_RESTART, RestartRequested
from ._core import (
    _add_venv_scripts_to_path,
    proj_conf_init,
    resolve_targets,
    set_mod_meta,
    shell,
)
from ._installer import copy_package_to, deploy_dist_dir, install_package
from ._preflight import preflight, run_doctor
from ._submodules import sync_submodules
from ._ui import convert_ui, run_designer
from ._vsix import VSIX_PLATFORMS, vsix_url

BUILDS_FROM_SOURCES = {
    "make",
    "build",
    "make_nuitka",
    "make_nuitka_debug",
    "make_nuitka_onefile",
    "make_pyinstaller",
    "make_pyinstaller_onefile",
}
"""команды, собирающие проект из исходников: перед ними один раз на команду - convert_ui.
ui_*.py/*_rc.py - сгенерированные файлы, не под git: без свежей конвертации собранное
приложение молча получило бы устаревший интерфейс и упало бы на старте (AttributeError).
installer сюда не входит - он пакует уже готовую сборку"""

AI_TOOLS = {
    "screenshot": "снять окна готового Qt-скрипта в PNG без дисплея (offscreen) - запускает как есть, "
    "снимает через --wait-ms; свой проект или чужой, годится и по SSH без монитора",
    "scene": "сценарий окон: файл хоста с run(stage) строит окна, щёлкает, ждёт; снимки каждого "
    "состояния в PNG и описание окна строкой; без дисплея или --live на настоящем",
}
"""раздел справки "ПО для ИИ" - инструменты, которыми Claude Code смотрит на проект сам
(решение пользователя: многоцелевые инструменты для себя - сюда). Своим разделом под общим
списком команд: subparser без help= в общий список не попадает, описание - отсюда"""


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
        "  - если pyencase установлен как отдельная команда\n"
        "python3 -m tools.pyencase [аргумент]\n"
        f"  - если подключён сабмодулем внутри проекта (более общий случай){shell.palette.NC}"
    )

    columns = shutil.get_terminal_size().columns - 2
    ai_section = "ПО для ИИ (инструменты, которыми Claude Code смотрит на проект сам):\n" + "\n".join(
        textwrap.fill(text, columns, initial_indent=f"    {name:<20}", subsequent_indent=" " * 24)
        for name, text in AI_TOOLS.items()
    )
    # колонки - как у общего списка команд выше (argparse: отступ 4, описание с 24-й)

    parser = argparse.ArgumentParser(
        prog="pyencase",
        description=usage_note,
        epilog=ai_section,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    subparsers = parser.add_subparsers(dest="command", metavar="команда", title="команды")
    deploy_parent = _deploy_confirm_parent()
    target_parent = _target_parent()

    run = subparsers.add_parser("run", help="подготовить окружение и запустить проект из исходников")
    run.add_argument("--target", default="1", help="номер одной цели, по умолчанию 1")
    run.add_argument("--no-terminal", action="store_true", help="не открывать терминал при ошибке")
    run.add_argument("arguments", nargs=argparse.REMAINDER, help="после -- передаются приложению")

    _venv.add_commands(subparsers)
    subparsers.add_parser("tui", help="панель проекта в терминале (pyencase[tui])")
    subparsers.add_parser("publish", help="пошаговая публикация на TestPyPI или PyPI (pyencase[tui])")
    subparsers.add_parser(
        "sync",
        help="обновить или докачать подмодули проекта через системный Git",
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
    subparsers.add_parser(
        "make_nuitka_onefile",
        parents=[target_parent],
        help="выпускная portable-сборка Nuitka в 1 файл + vendor_tools рядом, без установщика",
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
    flash_parser = subparsers.add_parser(
        "flash",
        parents=[target_parent],
        help="скопировать уже собранный пакет-установщик (.deb/.exe/.dmg) в папку - на флешку и т.п.",
    )
    flash_parser.add_argument("destination", type=Path, help="куда копировать (папка должна существовать)")
    subparsers.add_parser("designer", help="запустить редактор qt-шных .ui файлов")
    subparsers.add_parser(
        "doctor",
        help="проверить, всё ли готово к сборке (uv, .venv, сабмодули, компилятор, patchelf, "
        "dpkg-deb, сеть) и что именно ставить, если чего-то нет - ничего не меняет",
    )

    screenshot_parser = subparsers.add_parser("screenshot", description=AI_TOOLS["screenshot"])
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

    from ._scene import add_arguments as add_scene_arguments

    add_scene_arguments(subparsers.add_parser("scene", description=AI_TOOLS["scene"]))

    pack_code_parser = subparsers.add_parser(
        "pack_code", help="создать полный текстовый снимок проекта для ИИ (через git ls-files)"
    )
    pack_code_parser.add_argument(
        "src_dir",
        nargs="?",
        default=Path(),
        type=Path,
        help="корень проекта (по умолчанию - текущая директория)",
    )
    pack_code_parser.add_argument(
        "dump_file",
        nargs="?",
        default=Path(OUTPUT_FILE),
        type=Path,
        help=f"куда сохранить снимок (по умолчанию - {OUTPUT_FILE})",
    )
    pack_code_parser.add_argument(
        "-v", "--verbose", action="store_true", help="вывести список включённых файлов"
    )

    unpack_code_parser = subparsers.add_parser(
        "unpack_code", help="проверить или применить Unified Diff через GNU patch (по контексту, fuzz=2)"
    )
    unpack_code_parser.add_argument("patch_file", type=Path, help="файл изменений в формате Git Unified Diff")
    unpack_code_parser.add_argument(
        "dest_dir",
        nargs="?",
        default=Path(),
        type=Path,
        help="корень проекта, в который применить патч (по умолчанию - текущая директория)",
    )
    unpack_code_parser.add_argument(
        "--dry-run", action="store_true", help="проверить применимость патча по контексту без изменения файлов"
    )
    unpack_code_parser.add_argument(
        "-v", "--verbose", action="store_true", help="вывести список затронутых файлов"
    )
    unpack_code_parser.add_argument(
        "--report",
        type=Path,
        help="путь JSON-отчёта для любого результата (по умолчанию: только при ошибке, рядом с патчем)",
    )

    feedback_parser = subparsers.add_parser("patch_feedback", help="собрать для агента только проблемные hunks и диагностику")
    feedback_parser.add_argument("patch_file", type=Path, help="исходный патч")
    feedback_parser.add_argument("report_file", type=Path, help="JSON-отчёт unpack_code со статусом rejected")
    feedback_parser.add_argument("--output", type=Path, help="сохранить обратную связь в новый Markdown-файл")
    feedback_parser.add_argument(
        "--context", action="append", nargs=3, metavar=("FILE", "FIRST", "LAST"),
        help="добавить строки FIRST–LAST из FILE относительно текущего каталога; можно повторять",
    )

    vsix_parser = subparsers.add_parser(
        "vsix",
        help="ссылка на скачивание расширения VS Code (.vsix) - поставить его на машине без интернета",
    )
    vsix_parser.add_argument("extension_id", help="издатель.имя, как в карточке расширения: ms-python.vscode-pylance")
    vsix_parser.add_argument("version", nargs="?", default="latest", help="версия (по умолчанию latest)")
    vsix_parser.add_argument(
        "--platform",
        choices=VSIX_PLATFORMS,
        help="сборка под ОС и процессор - нужна расширениям с нативным кодом (pylance, C/C++...)",
    )

    subparsers.add_parser("help", aliases=["HELP", "НЕГР"], help="вывод этой справки")

    return parser


def _for_each_target(target_confs: list[dict] | None, step: Callable[[], int], *, stamp: bool = True) -> int:
    """step() по очереди для каждой выбранной цели сборки ([[tool.pyencase.targets]], см.
    resolve_targets): на время шага _core.proj_conf - конфигурация этой цели, stamp - сначала
    проставить версию и видимое имя в её пакет (set_mod_meta). step возвращает код выхода;
    первый ненулевой останавливает остальные цели и становится кодом команды"""

    for target_conf in target_confs or []:
        _core.proj_conf = target_conf
        if stamp:
            set_mod_meta()
        code = step()
        if code != 0:
            return code

    return 0


def _exit_code(ok: bool) -> int:
    return 0 if ok else 1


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
        # без аргументов - справка, а не угадывание действия
        parser.print_help()
        return 0

    if args.command in {"tui", "publish"}:
        try:
            from ._tui import launch
        except ModuleNotFoundError as exc:
            shell.print(f"Не найден {exc.name}. Установи pyencase[tui] или выполни "
                        "python3 -m tools.pyencase upgrade --sync-only и запусти .venv/bin/pyencase.")
            return 1
        return launch(Path.cwd(), publish=args.command == "publish")

    _core.proj_conf = proj_conf_init()
    # Читаем toml с параметрами проекта (в стандартной библиотеке, ставить нечего).
    # Присваиваем АТРИБУТ модуля _core, не своё локальное имя: конфигурацию читают
    # все остальные модули пакета, и читают её как _core.proj_conf - импортом
    # имени они получили бы копию ссылки на момент импорта, то есть пустоту

    needs_project = _bootstrap.COMMAND_LEVELS.get(args.command, _bootstrap.LEVEL_NONE) != _bootstrap.LEVEL_NONE
    # справке, скриншоту, упаковке кода, vsix проект не нужен - тот же список, по
    # которому лончер решает, готовить ли окружение
    if needs_project and _core.proj_conf == {}:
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

    if args.command in BUILDS_FROM_SOURCES:
        convert_ui()
        # один раз на всю команду, не на каждую цель: конвертация общая на проект

    match args.command:
        case "run":
            from ._run import run_project

            try:
                targets = resolve_targets(args.target)
                if len(targets) != 1:
                    raise ValueError("Для run выбери одну цель через --target N")
                if _core.proj_conf.get("convert_ui"):
                    convert_ui()
                arguments = args.arguments
                if arguments[:1] == ["--"]:
                    arguments = arguments[1:]
                return run_project(targets[0], arguments, terminal=not args.no_terminal)
            except (ValueError, OSError) as exc:
                shell.print(str(exc), shell.palette.BIRed, shell.fillers.warning)
                return 1

        case "upgrade" | "uv-path":
            return _venv.execute(args)

        case "sync":
            return _exit_code(sync_submodules())

        case "make":
            # залпом "хочу готовый пакет": собрать nuitka'й и сразу упаковать в
            # .deb/.exe/.dmg. Раздельные шаги (build/installer) - для тех, кому нужно
            # остановиться между ними. Окружение (git-сабмодули, uv, .venv по uv.lock)
            # к этому моменту уже приведено в порядок лончером (_bootstrap); версии
            # пакетов он не поднимает (это делает лишь `pyencase upgrade`), так что
            # сборка воспроизводима
            def make_step() -> int:
                if not pack_from_nuitka(reuse_fresh=True):
                    return 1
                    # reuse_fresh: собранное прошлым запуском (упаковка тогда упала) не
                    # компилируется заново - см. pack_from_nuitka
                    # упавшую сборку не упаковываем: недособранный .dist дал бы свою,
                    # непонятную ошибку упаковщика, и настоящая причина потерялась бы
                return install_package(force=force)

            return _for_each_target(target_confs, make_step)

        case "build" | "make_nuitka":
            # только компиляция, без упаковки (make_nuitka - прежнее имя, синоним).
            # Пакета нет, поэтому в deploy_dir уходит сама папка сборки (deploy_dist_dir)
            def build_step() -> int:
                if not pack_from_nuitka():
                    return 1
                deploy_dist_dir(force=force)
                return 0

            return _for_each_target(target_confs, build_step)

        case "make_nuitka_debug":
            return _for_each_target(target_confs, lambda: _exit_code(pack_from_nuitka(debug=True)))

        case "make_nuitka_onefile":
            return _for_each_target(target_confs, lambda: _exit_code(pack_from_nuitka_onefile()))

        case "make_pyinstaller":
            return _for_each_target(target_confs, lambda: _exit_code(pack_from_pyinstaller(onefile=False)))

        case "make_pyinstaller_onefile":
            return _for_each_target(target_confs, lambda: _exit_code(pack_from_pyinstaller(onefile=True)))

        case "convert_ui":
            convert_ui()

        case "installer":
            return _for_each_target(target_confs, lambda: install_package(force=force), stamp=False)

        case "flash":
            return _for_each_target(target_confs, lambda: copy_package_to(args.destination), stamp=False)

        case "vsix":
            try:
                print(vsix_url(args.extension_id, args.version, args.platform))
            except ValueError as exc:
                shell.print(str(exc), shell.palette.BIRed, shell.fillers.warning)
                return 1

        case "designer":
            run_designer()
            convert_ui()

        case "doctor":
            return run_doctor(resolve_targets("all"))

        case "screenshot":
            from ._screenshot import main as screenshot_main

            return screenshot_main([args.target, args.output, str(args.wait_ms)])

        case "scene":
            from ._scene import run_scene

            return run_scene(args.scenario, out_dir=args.out, live=args.live, args=args.scene_args)

        case "pack_code":
            return pack_code(args.src_dir, args.dump_file, verbose=args.verbose)

        case "unpack_code":
            return unpack_code(
                args.patch_file,
                args.dest_dir,
                dry_run=args.dry_run,
                verbose=args.verbose,
                report_path=args.report,
            )

        case "patch_feedback":
            return patch_feedback(
                args.patch_file, args.report_file, output_path=args.output, contexts=args.context or (),
            )

        case "help" | "HELP" | "НЕГР":
            parser.print_help()

    return 0


######################## ======================== MAIN END ======================== ########################

