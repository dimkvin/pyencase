#!/usr/bin/env python3
"""
pyencase - точка входа. Сам ничего не делает: передаёт управление лончеру
(_bootstrap) - тот сначала приводит машину в порядок (git-сабмодули, uv, .venv), а
потом запускает команду (_cli) уже на python из .venv.

Этот файл нарочно написан синтаксисом самого старого Python (без f-строк с
выражениями, walrus, match, аннотаций `X | Y`): он первым встречает системный
python, который может оказаться старым (Debian 11 - 3.9, Ubuntu 20.04 - 3.8), и
должен дожить хотя бы до понятного сообщения - а не SyntaxError на первой строке.
Запускается и как модуль (`python -m tools.pyencase`), и просто файлом
(`python tools/pyencase/__main__.py` - так его запускает "Run file" в IDE): во втором
случае пакет вычисляется по расположению файла.
"""

import os
import sys

MIN_PYTHON = (3, 8)
"ниже лончер не тянет (нужны dataclasses/from __future__ import annotations)"


def _package_name():
    "имя пакета для `python -m <имя>`: при запуске модулем его знает сам python, при запуске файлом - по расположению файла"

    if __package__:
        return __package__

    folder = os.path.dirname(os.path.abspath(__file__))
    parent = os.path.dirname(folder)
    name = os.path.basename(folder)

    if "." in name:
        # У распакованного sdist имя вроде pyencase-0.3.0. Точки в нём
        # не обозначают вложенные пакеты. Загружаем именно этот каталог.
        import importlib.util

        alias = "_pyencase_source"
        spec = importlib.util.spec_from_file_location(alias, os.path.join(folder, "__init__.py"))
        module = importlib.util.module_from_spec(spec)
        sys.modules[alias] = module
        spec.loader.exec_module(module)
        return alias

    if os.path.basename(parent) == "tools":
        # подключён сабмодулем внутри проекта: <корень>/tools/pyencase -> tools.pyencase
        sys.path.insert(0, os.path.dirname(parent))
        return "tools." + name

    sys.path.insert(0, parent)
    return name


def cli_entrypoint():
    "точка входа консольного скрипта pyencase (см. [project.scripts] в pyproject.toml)"

    if sys.version_info < MIN_PYTHON:
        sys.stderr.write(
            "pyencase: нужен Python %d.%d или новее, а запущен %s\n"
            "Поставь python3 посвежее (Debian/Ubuntu: sudo apt install python3) и повтори\n"
            % (MIN_PYTHON[0], MIN_PYTHON[1], sys.version.split()[0])
        )
        sys.exit(1)

    package = _package_name()
    import importlib

    bootstrap = importlib.import_module(package + "._bootstrap")
    sys.exit(bootstrap.main(package, sys.argv[1:]))


if __name__ == "__main__":
    cli_entrypoint()
