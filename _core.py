#!/usr/bin/env python3
"""Набор частоиспользуеммых функций для инструментов (скриптов) разработки"""

__version__ = "0.1.1"
__author__ = "@dimkvin <dimkvin@ya.ru>"

## суповой набор
import json
import os
import shutil
import sys
from datetime import datetime
from pathlib import Path
from subprocess import CompletedProcess, run

from ._console import shell

# shell (цветной вывод, лог в файл) живёт в _console - им пользуется и лончер,
# который работает ещё ДО того, как этот модуль вообще можно импортировать (см.
# докстринг _console). Здесь - тот же объект под прежним именем: остальные модули
# пакета как импортировали `from ._core import shell`, так и импортируют.
# Настройка кодировки потоков и colorama тоже переехала туда - выполняется при импорте


######################## ======================== инициализация инструментов ======================== ########################

proj_conf: dict = {}
"""конфигурация текущего проекта из pyproject.toml - заполняется ОДИН раз, при
разборе команды (см. _cli._dispatch), и читается всеми модулями пакета
ИМЕННО как _core.proj_conf: импортом имени они получили бы копию ссылки на
момент импорта, то есть навсегда пустой словарь"""


def _author_bio_from_project(project: dict) -> str:
    """Собрать текст "об авторе" из [project].authors (PEP 621 - list[{name,
    email}]) - без отдельного дублирующего поля в [tool.pyencase]."""

    lines = []

    for author in project.get("authors", []):
        name = author.get("name", "")
        email = author.get("email")
        lines.append(f"{name} <{email}>" if email else name)

    return "\n".join(lines)


def proj_conf_init():
    """Инициализация конфигурации проекта - хаваем параметры из ./pyproject.toml:
    [project] (стандартные PEP 621 поля - name/version/authors/urls/...) +
    [tool.pyencase] (всё специфичное для этого инструмента - icon/homename/
    convert_ui/...), см. example_pyproject.toml рядом с этим файлом - полный
    пример со всеми полями и комментарием на каждое.

    Расплющиваем обе таблицы в один плоский словарь (proj_conf["homename"], а не
    proj_conf["tool"]["pyencase"]["homename"]) - так все обращения к proj_conf[...]
    по всему модулю остаются короткими и не знают о том, откуда именно взялось
    значение. author_bio/author_src - исключение: их в [tool.pyencase] нет вовсе,
    они всегда ВЫВОДЯТСЯ из [project].authors/[project].urls.Author, чтобы кто
    автор проекта не приходилось писать в двух разных местах."""

    global proj_conf

    if not proj_conf:
        # ещё не читали (или прошлое чтение не нашло pyproject.toml - см. ниже,
        # там proj_conf остаётся пустым): успешно прочитанная конфигурация
        # пустой не бывает, так что пустота и есть признак "надо читать"

        name_file = "pyproject.toml"

        if not (file_toml := Path(name_file).absolute()).exists():
            # если рядом нет то выше где-то
            if not (file_toml := Path(f"../{name_file}").absolute()).exists():
                # даже выше нету
                proj_conf = {}
                return proj_conf

        shell.enable_file_log(file_toml.parent / "output" / "pyencase.log")
        # лог-файл включаем до первого же print, поэтому путь не берём из
        # output_dir - тот читается из [tool.pyencase] чуть НИЖЕ, ещё не готов

        shell.print(
            f"Обнаружена конфигурация проекта: {file_toml}",
            shell.palette.Yellow,
            shell.fillers.caption,
        )

        import tomllib
        # в стандартной библиотеке с Python 3.11 - отдельный пакет не нужен

        with open(str(file_toml), "rb") as file:
            # tomllib читает только байты, не текст
            pyproject = tomllib.load(file)

        project = pyproject.get("project", {})
        pyencase_conf = pyproject.get("tool", {}).get("pyencase", {})

        if not project and not pyencase_conf:
            proj_conf = {}
        else:
            proj_conf = {
                "modname": project.get("name"),
                "version": project.get("version"),
                "description": project.get("description", ""),
                "dependencies": project.get("dependencies", []),
                # по ним выбираются плагины Nuitka (см. _compile.nuitka_plugins)
                **pyencase_conf,
                "author_bio": _author_bio_from_project(project),
                "author_names": [author["name"] for author in project.get("authors", []) if author.get("name")],
                # для копирайта в сведениях о собранном файле (см. _compile.nuitka_version_info)
                "author_src": project.get("urls", {}).get("Author"),
                "project_dir": str(file_toml.parent),
            }

            global __author__
            __author__ = proj_conf["author_bio"] or __author__

    return proj_conf


def resolve_targets(spec: str) -> list[dict]:
    """Какие цели сборки собрать - см. [[tool.pyencase.targets]] в
    example_pyproject.toml. Цели РАВНОПРАВНЫ - каждая просто элемент массива
    [[tool.pyencase.targets]], НОМЕРА ПО ПОРЯДКУ ОБЪЯВЛЕНИЯ (targets[0] - "1",
    targets[1] - "2", ...), поверх общих ключей САМОГО [tool.pyencase] (author_bio/
    version/deploy_dir/output_dir/icon/... - общее на все цели разом, если
    конкретная цель явно не переопределяет ключ своим значением).

    Проект БЕЗ единого [[tool.pyencase.targets]] вовсе (простой случай -
    обратная совместимость для проектов, которым не нужно несколько целей) -
    единственная неявная цель "1" - весь [tool.pyencase] как есть, тем же
    духом, что и раньше до появления targets.

    spec - "1"/"2"/... (какая ОДНА цель) или "все"/"all" (все разом, по
    порядку объявления). Регистр spec не важен. ValueError на нечисловой spec,
    не являющийся "все"/"all", или на номер вне диапазона 1..N - вызывающий
    (argparse-обработчик в __main__.py) сам решает, что показать пользователю."""

    shared = {key: value for key, value in proj_conf.items() if key != "targets"}
    targets = proj_conf.get("targets") or []

    all_confs = [{**shared, **target} for target in targets] if targets else [shared]

    spec_norm = spec.strip().lower()
    if spec_norm in ("все", "all"):
        return all_confs

    index = int(spec_norm)
    if not (1 <= index <= len(all_confs)):
        raise ValueError(f"нет target'а номер {index} - доступно 1..{len(all_confs)}")

    return [all_confs[index - 1]]


_print_doc_and_result_tabs = -1


def print_doc_and_result(func):
    """Декоратор, печатающий __doc__ и bool результат"""

    def print_doc_and_result_wrapper(*args, **kwargs):

        global _print_doc_and_result_tabs

        if func.__doc__ is not None:
            # если есть доки

            _print_doc_and_result_tabs += 1

            shell.print(
                "│\t" * _print_doc_and_result_tabs
                + "┌"
                + func.__doc__.splitlines()[0]
                + f" {shell.palette.IPurple}{[str(a) for a in args]}{shell.palette.IBlue}",
                shell.palette.IBlue,
            )
            # Печатаем docstring

        result = func(*args, **kwargs)

        match result:
            # Печатаем result

            case bool():
                shell.print(
                    "│\t" * _print_doc_and_result_tabs + "└" + f"Результат: {result}",
                    shell.palette.IBlue,
                )

            case CompletedProcess() if result.stdout is not None:
                command = result.args if type(result.args) is str else str.join("", [str(i) for i in result.args])
                ret_code_color = (
                    shell.palette.BIGreen
                    if result.returncode < 1
                    else None
                    if result.returncode > 1
                    else shell.palette.BIRed
                )
                comm_colr = shell.palette.BIPurple
                txt_colr = shell.palette.IBlue

                shell.print(
                    "│\t" * _print_doc_and_result_tabs
                    + "└"
                    + f"Результат (код) {comm_colr}{command}{txt_colr} : {ret_code_color}{result.returncode}",
                    txt_colr,
                )

            case _:
                pass

        _print_doc_and_result_tabs -= 1

        return result

    return print_doc_and_result_wrapper


BUILD_STAMP_NAME = "__last_build_datetime__"
"имя метки времени сборки в __init__.py пакета (см. set_mod_meta)"

LEGACY_BUILD_STAMP_NAME = "__last_buld_datetime__"
"прежнее имя той же метки, с опечаткой - см. set_mod_meta"


def do_switch_term(filename: str | Path, search_term: str, switch_term: str, max_area: int = 50):
    """Замена (всей) строки в файле
    меняет строку с search_term на switch_term"""

    with open(filename, encoding="utf-8") as file:
        # Читаем весь файл
        lines = file.readlines()

    modified = False

    for i, line in enumerate(lines):
        # Модифицируем нужные строки
        if search_term in line:
            lines[i] = switch_term + "\n"  # Добавляем \n, если switch_term без него
            shell.print(f'Строка "{search_term}" найдена - {i}', shell.palette.IGreen)
            modified = True
            break

        elif i > max_area:
            shell.print(f'Строка "{search_term}" не найдена', shell.palette.IBlue)
            break

    if modified:
        # Записываем обратно, только если были изменения
        with open(filename, "w", encoding="utf-8") as file:
            file.writelines(lines)
        shell.print(f"Откоректирован файл {filename} !", shell.palette.IGreen)
    else:
        shell.print(f"Не изменён файл {filename}", shell.palette.IBlue)


def display_name() -> str:
    """Имя, которое видит ПОЛЬЗОВАТЕЛЬ: ярлыки (рабочий стол, Пуск/меню приложений),
    заголовок мастера установки и "Программы и компоненты", Name= в .desktop. Ключ
    display_name в [tool.pyencase] (обычно у своей цели - см. [[tool.pyencase.targets]]);
    не задан - homename, как было до появления ключа. Папка установки, имя exe/пакета и
    AppId по-прежнему считаются от homename: от них зависит обновление уже
    установленных версий, а видимое имя - нет"""

    return str(proj_conf.get("display_name") or proj_conf["homename"])


@print_doc_and_result
def set_mod_meta():
    """замена версии модуля (и видимого имени, если задан display_name - приложение читает его
    оттуда же, откуда __version__, чтобы имя в заголовках окон и на ярлыке не разъезжалось)"""

    proj_conf_init()

    do_switch_term(
        f"{proj_conf['src_path']}/{proj_conf['modname']}/__init__.py",
        "__version__",
        f'__version__ = "{proj_conf["version"]}"',
    )
    init_path = f"{proj_conf['src_path']}/{proj_conf['modname']}/__init__.py"
    with open(init_path, encoding="utf-8") as init_file:
        stamp_name = BUILD_STAMP_NAME if BUILD_STAMP_NAME in init_file.read() else LEGACY_BUILD_STAMP_NAME
    do_switch_term(init_path, stamp_name, f'{BUILD_STAMP_NAME} = "{datetime.now()}"')
    # у проектов, собиравшихся раньше, строка называется по-старому (с опечаткой) -
    # заменяется на правильное имя первой же сборкой

    if proj_conf.get("display_name"):
        do_switch_term(
            f"{proj_conf['src_path']}/{proj_conf['modname']}/__init__.py",
            "__display_name__",
            f"__display_name__ = {json.dumps(str(proj_conf['display_name']), ensure_ascii=False)}",
        )
        # json.dumps - строка с кавычками/обратными слэшами остаётся ВАЛИДНЫМ python-литералом

    shell.print("Метаданные обновлены", shell.palette.BIYellow, shell.fillers.caption)


@print_doc_and_result
def run_bash(command: str | list[str], capture: bool = False) -> CompletedProcess[str]:
    """Запуск команды в терминале
    Аргументы:
    command: строка или список строк - bash-команда
    capture:
        True - захватывать вывод в CompletedProcess,
        Fasle (default) - вывод в терминал
    """

    from ._platform import current_platform

    return run(
        rf"{command}",
        shell=True,
        executable=current_platform().shell_executable,
        capture_output=capture,
        text=capture,
    )


def _find_console_script(name: str) -> str | None:
    """путь к консольному скрипту ЭТОГО интерпретатора (uv, pyside6-uic,
    pyside6-rcc...) - сначала PATH (shutil.which), потом рядом со СВОИМ
    sys.executable: pip-консольные скрипты ЭТОГО python'а не всегда попадают в
    PATH (проверено эмпирически - shutil.which не находит их, например, если
    venv не АКТИВИРОВАН шеллом, а запущен напрямую по пути к его python - PATH
    тогда не трогается вовсе, хотя бинарники лежат на месте).

    Два разных расположения проверяем по очереди, а не одно - venv на Windows
    кладёт python.exe САМ внутрь Scripts/ (так что консольные скрипты лежат
    В ТОЙ ЖЕ папке, что и sys.executable), а вот системная установка Windows
    Python кладёт их в СОСЕДНЮЮ папку Scripts/ рядом с python.exe - одна и та
    же добавка "/Scripts" даёт разные, часто НЕ существующие пути в зависимости
    от того, какая это установка (проверено эмпирически - первая версия этой
    функции всегда добавляла Scripts/ безусловно и из-за этого не находила
    ничего в venv, только в системной установке). None, если не нашли нигде"""

    found = shutil.which(name)
    if found is not None:
        return found

    from ._platform import current_platform

    exe_name = name + current_platform().console_script_suffix
    executable_dir = Path(sys.executable).parent

    for candidate in (
        executable_dir / exe_name,
        executable_dir / "Scripts" / exe_name,
        executable_dir / "bin" / exe_name,
    ):
        if candidate.exists():
            return str(candidate)

    return None


def _add_venv_scripts_to_path():
    """Один раз, ДО диспетчеризации любой команды (см. _dispatch) - добавить в
    PATH папку консольных скриптов ЭТОГО интерпретатора. main() заходит в venv
    ПЕРЕЗАПУСКОМ себя напрямую по пути к venv-python (см.
    _find_project_venv_python/uv run) - в отличие от настоящей активации шелла
    (source activate/Activate.ps1) это PATH процесса не трогает вовсе, хотя
    интерпретатор уже честно работает внутри venv. Голая команда по имени
    (run_bash(...), shell=True, или просто run(["имя"]) без явного пути) тогда
    не находит консольные скрипты venv, даже когда бинарник реально лежит
    рядом - тот же диагноз, что и у _find_console_script, только здесь чинится
    ОДИН РАЗ на весь процесс, а не для каждого бинарника по отдельности
    (_find_console_script остаётся - двойная страховка для мест, которые уже
    резолвят путь сами явно, не полагаясь на голое имя через PATH).

    Восстанавливает то, что раньше называлось fix_windows_env() и терялось при
    переходе на нынешний venv/uv-вход (см. git-историю tools/pyencase) - тогда
    это был отдельный ad hoc воркэраунд под конкретно designer, здесь - общий
    этап входа, для любой будущей команды тоже"""

    executable_dir = Path(sys.executable).parent

    current = os.environ.get("PATH", "").split(os.pathsep)
    to_add = [
        str(candidate)
        for candidate in (
            executable_dir,
            executable_dir / "Scripts",
            executable_dir / "bin",
        )
        # см. _find_console_script - venv на Windows кладёт python.exe САМ
        # внутрь Scripts/, системная установка - в СОСЕДНЮЮ Scripts/ (Linux -
        # bin/); проверяем все три, лишние для текущей ОС просто не существуют
        if candidate.is_dir() and str(candidate) not in current
    ]

    if to_add:
        os.environ["PATH"] = os.pathsep.join([*to_add, *current])


def print_author_info(author_info: str | None = None, author_src: str | None = None):
    "Напечатать всё контактики"

    proj_conf = proj_conf_init()

    if author_src is None:
        author_src = str(proj_conf["author_src"])
    if author_info is None:
        author_info = str(proj_conf["author_bio"])

    shell.print(author_info, shell.palette.BIWhite, shell.fillers.caption)

    from qrcode import QRCode  # pyright: ignore[reportMissingModuleSource]

    qr_author_contact = QRCode()
    qr_author_contact.add_data(author_src)
    qr_author_contact.print_ascii()


@print_doc_and_result
def run_capture(command: str | list[str]) -> CompletedProcess[str]:
    "Запуск команды с захватом заложников"

    return run(
        command.split(" ") if type(command) is str else command,
        capture_output=True,
        text=True,
    )


def _output_dir() -> Path:
    "куда класть всё, что pyencase собирает - output_dir в [tool.pyencase] (по умолчанию 'output')"

    return Path(str(proj_conf.get("output_dir") or "output"))


def _dist_dir() -> Path:
    """Nuitka сложила сюда сборку (см. pack_from_nuitka) - <output_dir>/<имя_пакета>.dist,
    на macOS - бандл <имя_пакета>.app (см. _platform)"""

    from ._platform import current_platform

    return current_platform().dist_dir(_output_dir(), str(proj_conf["modname"]))
