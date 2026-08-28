"""
Qt-инструменты: .ui/.qrc -> .py (convert_ui) и запуск Qt Designer (run_designer).
"""

import os

from pathlib import Path
from subprocess import run

from . import _core
from ._core import _find_console_script, do_switch_term, proj_conf_init, shell

def pyside6_rcc(
    qrc: Path,
    rc_py: Path,
):
    """Запуск pyside6-rcc

    qrc - входной .qrc файл
    rc_py - выходной .py файл
    """

    command = [
        _find_console_script("pyside6-rcc") or "pyside6-rcc",
        str(qrc.absolute()),
        "-o",
        str(rc_py.absolute()),
    ]

    _ = run(command)

    shell.print(f"Файл ресурсов обновлён в {rc_py} !", shell.palette.BIYellow)


def pyside_uic(ui: Path, ui_py: Path, rc_py: Path = None):
    """Конвертация через pyside6-uic

    Аргументы:
    ui: входной .ui файл
    ui_py: выходной ui_.py файл
    rc_py: фал ресурсов, на который заменить импорт
    """

    command = [
        _find_console_script("pyside6-uic") or "pyside6-uic",
        str(ui.absolute()),
        "-o",
        str(ui_py.absolute()),
    ]

    _ = run(command)

    if rc_py:
        name_rc_py = rc_py.with_suffix("").name
        do_switch_term(ui_py, f"import {name_rc_py}", f"from . import {name_rc_py}")

    shell.print(
        f"Файл дизайна конвертирован в {ui_py} !",
        shell.palette.IYellow,
    )


def convert_ui():
    """Конвертация всех PySide .ui и .qrc файлов в директории (которые указаны в конфигурации проекта)"""

    _core.proj_conf = proj_conf_init()

    file_dict: str | dict[str, str] | None = _core.proj_conf.get("convert_ui")
    # .get(), не [] - у проекта [tool.pyencase.convert_ui] необязателен (см.
    # example_pyproject.toml), а upgrade() теперь зовёт convert_ui() всегда

    if type(file_dict) is not dict:
        shell.print(
            "Нет ui?",
            shell.palette.On_IGreen,
        )
        # если там просто строка, то конвертировать нечего (точнее некуда)
        return

    shell.print(
        f"Настроено {len(file_dict)} файлов/папок, считаем:... ",
        shell.palette.On_IWhite,
    )
    files_num = 0

    p = Path().absolute()

    for ui, ui_py in file_dict.items():
        # перебираем настроенные файлы

        d_ui: Path = p / ui
        d_ui_py: Path = p / ui_py
        # пути к указанным файлам/директориям

        shell.print(f"Numero di un fascicolo |{files_num:2}| ", shell.palette.BIWhite)
        # пишем номер файла/директории
        files_num += 1

        if d_ui.is_dir():
            # если папка

            rcc = next(d_ui.glob("*.qrc"), None)
            # ищем ресы
            if rcc is not None:
                # если нашли ресы

                if not d_ui_py.exists():
                    d_ui_py.mkdir(parents=True)

                rc_py: Path = d_ui_py / f"{rcc.with_suffix('').name}_rc.py".lower()
                pyside6_rcc(
                    rcc.absolute(),
                    rc_py,
                )
                # конвертим их в папку назначения

            naidennie_ui = d_ui.glob("*.ui")
            "Найденые ui"
            # ищем в ней всё .ui

            if naidennie_ui is not None:
                if not d_ui_py.exists():
                    d_ui_py.mkdir(parents=True)

            for ui in naidennie_ui:
                # каждый .ui конвертим в указанную папку
                pyside_uic(
                    ui,
                    d_ui_py / f"ui_{ui.with_suffix('.py').name}".lower(),
                    rc_py,
                )  # конвертируем ui, меняем ресы

        elif d_ui.is_file() and d_ui_py.is_file():
            pyside_uic(d_ui, d_ui_py)  # просто конвертируем ui


def run_designer():
    """Команда для запуска designer - через ПОЛНЫЙ путь (см. _find_console_script),
    не голой командой через run_bash(shell=True): re-exec в venv (см. main()/
    _find_project_venv_python) меняет только sys.executable, PATH процесса не
    трогает вовсе - venv не "активирован" в шелльном смысле, и голое имя
    команды через PATH консольный скрипт этого venv (в т.ч. pyside6-designer)
    не находит, даже когда бинарник реально лежит рядом (тот же приём, что и
    у pyside6_rcc/pyside_uic выше)"""

    src_path = str(Path(_core.proj_conf.get("src_path", "")).absolute())
    # cwd = Path.cwd()
    # os.chdir(src_path)

    os.environ["PYSIDE_DESIGNER_PLUGINS"] = src_path
    # регистрируем модули

    shell.print(
        f"Директория разработки (она же для плагинов): {src_path}",
        shell.palette.BICyan,
        shell.fillers.caption,
    )
    run([_find_console_script("pyside6-designer") or "pyside6-designer"])

    # os.chdir(cwd)
