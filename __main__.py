#!/usr/bin/env python3
"""Набор частоиспользуеммых функций для инструментов (скриптов) разработки"""

__version__ = "0.1.1"
__author__ = "@dimkvin <dimkvin@ya.ru>"

## суповой набор
import argparse
import html
import importlib.util
import math
import os
import platform
import re
import shutil
import sys
import threading
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from subprocess import CalledProcessError, CompletedProcess, run

for _stream in (sys.stdout, sys.stderr):
    # без консоли (лог в файл, pipe, CI) Windows подставляет вместо UTF-8 текущую
    # ANSI-кодовую страницу (напр. cp1251) - shell.print ниже печатает не только
    # кириллицу, но и рамки из box-drawing символов, которых там нет -
    # UnicodeEncodeError и падение сборки посреди самого первого вывода
    if _stream is not None and (_stream.encoding or "").lower() != "utf-8":
        _stream.reconfigure(encoding="utf-8", errors="replace")

try:
    import colorama

    colorama.init()
    # без этого ANSI-цвета shell.print ниже на голом cmd.exe (без VT100) печатаются
    # как есть - буквально "\x1b[0;33m" посреди текста, выглядит как будто вывод
    # оборван/сломан. colorama транслирует их в нативные вызовы консоли на Windows,
    # на Linux/современных терминалах это уже no-op (там ANSI и так работает)
except ImportError:
    pass


def is_linux() -> bool:
    "Это линукс?"
    return platform.system().lower() == "linux"


######################## ======================== инициализация инструментов ======================== ########################

proj_conf: dict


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

    if globals().get("proj_conf", None) is None:
        # если proj_conf нет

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
                **pyencase_conf,
                "author_bio": _author_bio_from_project(project),
                "author_src": project.get("urls", {}).get("Author"),
                "project_dir": str(file_toml.parent),
            }

            global __author__
            __author__ = proj_conf["author_bio"] or __author__

    return proj_conf


class shell:
    "строковые терминальные юниты"

    @dataclass
    class palette:
        "палитра цветов терминала"

        # Regular Colors
        Black: str = "\033[0;30m"  # Black
        Red: str = "\033[0;31m"  # Red
        Green: str = "\033[0;32m"  # Green
        Yellow: str = "\033[0;33m"  # Yellow
        Blue: str = "\033[0;34m"  # Blue
        Purple: str = "\033[0;35m"  # Purple
        Cyan: str = "\033[0;36m"  # Cyan
        White: str = "\033[0;37m"  # White
        # Bold
        BBlack: str = "\033[1;30m"  # Black
        BRed: str = "\033[1;31m"  # Red
        BGreen: str = "\033[1;32m"  # Green
        BYellow: str = "\033[1;33m"  # Yellow
        BBlue: str = "\033[1;34m"  # Blue
        BPurple: str = "\033[1;35m"  # Purple
        BCyan: str = "\033[1;36m"  # Cyan
        BWhite: str = "\033[1;37m"  # White
        # Underline
        UBlack: str = "\033[4;30m"  # Black
        URed: str = "\033[4;31m"  # Red
        UGreen: str = "\033[4;32m"  # Green
        UYellow: str = "\033[4;33m"  # Yellow
        UBlue: str = "\033[4;34m"  # Blue
        UPurple: str = "\033[4;35m"  # Purple
        UCyan: str = "\033[4;36m"  # Cyan
        UWhite: str = "\033[4;37m"  # White
        # Background
        On_Black: str = "\033[40m"  # Black
        On_Red: str = "\033[41m"  # Red
        On_Green: str = "\033[42m"  # Green
        On_Yellow: str = "\033[43m"  # Yellow
        On_Blue: str = "\033[44m"  # Blue
        On_Purple: str = "\033[45m"  # Purple
        On_Cyan: str = "\033[46m"  # Cyan
        On_White: str = "\033[47m"  # White
        # High Intensity
        IBlack: str = "\033[0;90m"  # Black
        IRed: str = "\033[0;91m"  # Red
        IGreen: str = "\033[0;92m"  # Green
        IYellow: str = "\033[0;93m"  # Yellow
        IBlue: str = "\033[0;94m"  # Blue
        IPurple: str = "\033[0;95m"  # Purple
        ICyan: str = "\033[0;96m"  # Cyan
        IWhite: str = "\033[0;97m"  # White
        # Bold High Intensity
        BIBlack: str = "\033[1;90m"  # Black
        BIRed: str = "\033[1;91m"  # Red
        BIGreen: str = "\033[1;92m"  # Green
        BIYellow: str = "\033[1;93m"  # Yellow
        BIBlue: str = "\033[1;94m"  # Blue
        BIPurple: str = "\033[1;95m"  # Purple
        BICyan: str = "\033[1;96m"  # Cyan
        BIWhite: str = "\033[1;97m"  # White
        # High Intensity backgrounds
        On_IBlack: str = "\033[0;100m"  # Black
        On_IRed: str = "\033[0;101m"  # Red
        On_IGreen: str = "\033[0;102m"  # Green
        On_IYellow: str = "\033[0;103m"  # Yellow
        On_IBlue: str = "\033[0;104m"  # Blue
        On_IPurple: str = "\033[0;105m"  # Purple
        On_ICyan: str = "\033[0;106m"  # Cyan
        On_IWhite: str = "\033[0;107m"  # White
        NC: str = "\033[0m"  # No Color

    @dataclass
    class fillers:
        "заполнители для терминала"

        caption: str = "\t======\t"
        warning: str = "\t!!!!!!\t"

    _log_file = None
    _ansi_re = re.compile(r"\033\[[0-9;]*m")

    @staticmethod
    def enable_file_log(path: Path):
        """Начать дублировать весь shell.print ещё и в файл (см. proj_conf_init -
        включается сразу, как только известен корень проекта, до первого же print).
        Цвета (ANSI-коды) в файл не пишем - там от них никакого толку, только мусор"""

        path.parent.mkdir(parents=True, exist_ok=True)
        shell._log_file = open(path, "a", encoding="utf-8")
        shell._log_file.write(f"\n===== {datetime.now()} =====\n")
        shell._log_file.flush()

    @staticmethod
    def print(text: str, color: str = "", fillers: str = ""):
        "Красивая печать в коммандной строке + дублирование в файл лога, если он включён"
        for sto4ka in str(text).splitlines():
            line = f"{color}{datetime.now()}|{fillers}{sto4ka}{color}{fillers}{shell.palette.NC}"
            print(line)

            if shell._log_file is not None:
                shell._log_file.write(shell._ansi_re.sub("", line) + "\n")
                shell._log_file.flush()
                # flush сразу - сборка может упасть где-то посреди, лог всё равно
                # должен показать, что успело произойти ДО падения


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
                command = (
                    result.args
                    if type(result.args) is str
                    else str.join("", [str(i) for i in result.args])
                )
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


@print_doc_and_result
def set_mod_meta():
    "замена версии модуля"

    proj_conf_init()

    do_switch_term(
        f"{proj_conf['src_path']}/{proj_conf['modname']}/__init__.py",
        "__version__",
        f'__version__ = "{proj_conf["version"]}"',
    )
    do_switch_term(
        f"{proj_conf['src_path']}/{proj_conf['modname']}/__init__.py",
        "__last_buld_datatime__",
        f'__last_buld_datatime__ = "{datetime.now()}"',
    )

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

    if is_linux():
        cmd_name = "/bin/bash"
    else:
        cmd_name = None

    return run(
        rf"{command}",
        shell=True,
        executable=cmd_name,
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

    exe_name = name if is_linux() else f"{name}.exe"
    executable_dir = Path(sys.executable).parent

    for candidate in (
        executable_dir / exe_name,
        executable_dir / "Scripts" / exe_name,
        executable_dir / "bin" / exe_name,
    ):
        if candidate.exists():
            return str(candidate)

    return None


def _fix_windows_path():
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


def _find_uv() -> str | None:
    return _find_console_script("uv")


def _bootstrap_uv_via_stdlib_venv() -> str | None:
    """Резервный способ поставить uv, когда у ТЕКУЩЕГО интерпретатора вообще нет
    pip (см. _ensure_uv_available) - создать САМ .venv проекта через голый
    `python -m venv` (только стандартная библиотека, pip тут не нужен вовсе), а
    ensurepip у venv-модуля обычно сеет pip уже ВНУТРЬ новосозданного venv (в
    отличие от прямой установки в системный python - PEP 668 обычно блокирует
    именно её, venv остаётся штатным способом обхода). Дальше main() зовёт
    `uv run` как обычно - раз .venv уже существует, uv его просто
    досинхронизирует, а не станет создавать заново.

    None, если и это не получилось (например ensurepip тоже отключён/сломан) -
    тогда дальше уже ничего не поделать без вмешательства человека"""

    venv_dir = Path(".venv").absolute()

    shell.print(
        f"У этого python нет pip - пробуем создать {venv_dir} через stdlib venv",
        shell.palette.Yellow, shell.fillers.caption,
    )

    try:
        run([sys.executable, "-m", "venv", str(venv_dir)], check=True)
    except CalledProcessError:
        return None

    venv_python = venv_dir / ("Scripts/python.exe" if not is_linux() else "bin/python")
    if not venv_python.exists():
        return None

    try:
        run([str(venv_python), "-m", "pip", "install", "--no-cache-dir", "-U", "uv"], check=True)
    except CalledProcessError:
        return None

    exe_name = "uv.exe" if not is_linux() else "uv"
    uv_candidate = venv_dir / ("Scripts" if not is_linux() else "bin") / exe_name

    return str(uv_candidate) if uv_candidate.exists() else None


def _ensure_uv_available() -> str:
    """путь к uv - ставит его (pip install uv, обычный pip-пакет со своим
    платформенным бинарником) в ТЕКУЩИЙ интерпретатор, если бинарника нигде не
    нашлось. Разово, при отсутствии - не спрашивает подтверждения (в отличие от
    deploy_package/_confirm) - без uv дальше вообще ничего не соберётся, это не
    опциональное удобство.

    Обычный путь работает, только если у ТЕКУЩЕГО интерпретатора вообще есть
    pip - если main() позвали совсем посторонним системным python (а не через
    уже существующий .venv проекта, см. _find_project_venv_python) и рядом нет
    ни единого .venv вообще, pip там может отсутствовать в принципе (обычное
    дело у современных Debian/Ubuntu - PEP 668, "externally managed
    environment"). На этот случай - см. _bootstrap_uv_via_stdlib_venv. curl|sh
    с astral.sh как ещё один обход - осознанно НЕ делаем (см. историю правки,
    агрессивнее собственного "последнего рубежа" для системных пакетов)"""

    uv_path = _find_uv()
    if uv_path is not None:
        return uv_path

    if importlib.util.find_spec("pip") is None:
        uv_path = _bootstrap_uv_via_stdlib_venv()
        if uv_path is not None:
            return uv_path

        raise RuntimeError(
            "uv не найден, а у этого python нет pip, чтобы его поставить (см. "
            "PEP 668) - и даже создать .venv через python -m venv не получилось "
            "(возможно, отключён и ensurepip). Поставь uv любым другим способом "
            "(pipx install uv, системный пакет, официальный установщик с "
            "astral.sh) и повтори - дальше pyencase найдёт его сам"
        )

    shell.print(
        "uv не найден - ставим (pip install uv)", shell.palette.Yellow, shell.fillers.caption
    )
    run([sys.executable, "-m", "pip", "install", "--no-cache-dir", "-U", "uv"], check=True)

    uv_path = _find_uv()
    if uv_path is None:
        raise RuntimeError(
            "uv установлен, но исполняемый файл не найден ни в PATH, ни рядом с интерпретатором"
        )

    return uv_path


def _uv_sync(*, upgrade: bool = False):
    """поставить/освежить зависимости ХОЗЯЙСКОГО проекта (workspace - см. [tool.uv.
    workspace] в его pyproject.toml, должен включать путь к этому сабмодулю) через
    uv - один общий venv/lock на оба проекта разом (сам pyencase + хозяйский). Сама
    резолвит путь к uv (_ensure_uv_available) - дёшево при уже поставленном uv, не
    нужно протаскивать его через границу самоперезапуска (см. main())

    upgrade=True (команда "upgrade" - явно просят самые свежие версии) - сначала
    `uv lock --upgrade` (пересчитать lock под новейшие допустимые версии), иначе
    (make/build/installer - просто "поставь то, что уже зафиксировано") - только
    `uv sync`, без изменения lock: быстро и воспроизводимо, а не тихая подтяжка
    более новых версий на каждой сборке (так было раньше, без lock-файла другого
    выбора и не было). --all-extras сохраняет прежнее поведение pip_install_project
    (тот ставил вообще все optional-dependencies группы разом) - --all-packages
    ОБЯЗАТЕЛЕН (проверено эмпирически): членства в [tool.uv.workspace] самого по
    себе НЕДОСТАТОЧНО, `uv sync` без этого флага ставит только корневой проект
    (Barriator), пропуская зависимости pyencase (nuitka/pyinstaller/qrcode) вовсе"""

    uv_path = _ensure_uv_available()

    if upgrade:
        run([uv_path, "lock", "--upgrade"], check=True)

    run([uv_path, "sync", "--all-extras", "--all-packages"], check=True)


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


############ ======================== COMPILE START ======================== ############


def pack_from_pyinstaller_onefile():
    """Упаковка в exe
    вызов настроенного pyinstaller`а"""

    proj_conf = proj_conf_init()
    # convert_ui() сюда не зовём - все пути, которыми доходят до этой функции,
    # уже прошли через upgrade() (она теперь сама всегда зовёт convert_ui(),
    # см. её докстринг) - повторный вызов тут просто дублировал работу

    icon_path = str(Path(proj_conf["icon"]).absolute())
    "Путь к иконке"
    src_path = str(Path(proj_conf["src_path"]).absolute())
    modname = str(proj_conf["modname"])
    module = src_path + "/" + modname
    # add_data = module + f":./{modname}"
    "Путь к приложению и соответсвующее расположение внутри бинарника"
    dist_path = str(Path("./output").absolute())
    "Папка вывода"
    main_path = str(Path(f"{module}/__main__.py").absolute())
    "Что собираем"

    command = [
        "pyinstaller",
        "-y",  # --noconfirm Replace output directory (default: SPECPATH\dist\SPECNAME) without asking for confirmation
        "-F",  # --onefile
        "--windowed",
        f"--icon={icon_path}",
        f"-n={proj_conf['homename']}_{proj_conf['version']}."
        + ("bin" if is_linux() else "exe"),
        "--clean",
        "--optimize=2",
        # f"--add-data={add_data}",
        f"--distpath={dist_path}",  # Папка вывода # Where to put the bundled app (default: ./dist)
        f"--collect-all=./{module}",
        main_path,
    ]

    # print(shell.palette.BBlack)

    if run(command).returncode == 0:
        print(shell.palette.NC)

        shell.print("Собралось", shell.palette.BIYellow, shell.fillers.caption)

    # print(shell.palette.NC)


def pack_from_pyinstaller_dir():
    """Сборка в dir
    вызов настроенного pyinstaller`а"""

    proj_conf = proj_conf_init()
    # convert_ui() сюда не зовём - см. тот же комментарий в pack_from_pyinstaller_onefile

    icon_path = str(Path(proj_conf["icon"]).absolute())
    "Путь к иконке"
    module = str(proj_conf["modname"])
    add_data = str(Path(module).absolute()) + f":./{module}"
    "Путь к приложению и соответсвующее расположение внутри бинарника"
    dist_path = str(Path("./output").absolute())
    "Папка вывода"
    main_path = str(Path(f"./{module}/__main__.py").absolute())
    "Что собираем"

    command = [
        "pyinstaller",
        "-y",  # --noconfirm Replace output directory (default: SPECPATH\dist\SPECNAME) without asking for confirmation
        "-D",  # --onedir
        "--windowed",
        f"--icon={icon_path}",
        f"-n={proj_conf['homename']}_{proj_conf['version']}."
        + ("bin" if is_linux() else "exe"),
        "--clean",
        "--optimize=2",
        f"--add-data={add_data}",
        f"--distpath={dist_path}",  # Папка вывода # Where to put the bundled app (default: ./dist)
        f"--collect-all=./{module}",
        main_path,
    ]

    # print(shell.palette.BBlack)

    if run(command).returncode == 0:
        print(shell.palette.NC)

        shell.print("Собралось", shell.palette.BIYellow, shell.fillers.caption)

    # print(shell.palette.NC)


def nuitka_interpret_and_compile(path_to_py: Path | str, *args: str) -> bool:
    "Интерпретация и компиляция Nuitka`ой - True при успехе"

    command = ["python", "-m", "nuitka", *args, str(path_to_py)]

    ok = run(command).returncode == 0
    if ok:
        shell.print("Собралось", shell.palette.BIYellow, shell.fillers.caption)

    return ok


def pack_from_nuitka(debug=False) -> bool:
    "Интерпретировать и скомпилировать Nuitka`ой с моими аргументами - True при успехе"

    # convert_ui() сюда не зовём - см. тот же комментарий в pack_from_pyinstaller_onefile
    """
    all_nuitka_args = [
        ## Options:
        # "--module",
        # Create an importable binary extension module
        # executable instead of a program. Defaults to off.
        #
        # "--mode=COMPILATION_MODE",
        # Mode in which to compile. Accelerated runs in your
        # Python installation and depends on it. Standalone
        # creates a folder with an executable contained to run
        # it. Onefile creates a single executable to deploy. App
        # is onefile except on macOS where it's not to be used.
        # Module makes a module, and package includes also all
        # sub-modules and sub-packages. Default is
        # 'accelerated'.
        #
        "--standalone",
        # Enable standalone mode for output. This allows you to
        # transfer the created binary to other machines without
        # it using an existing Python installation. This also
        # means it will become big. It implies these option: "--
        # follow-imports" and "--python-flag=no_site". Defaults
        # to off.
        #
        # "--onefile",
        # On top of standalone mode, enable onefile mode. This
        # means not a folder, but a compressed executable is
        # created and used. Defaults to off.
        #
        # "--python-flag=FLAG",
        # Python flags to use. Default is what you are using to
        # run Nuitka, this enforces a specific mode. These are
        # options that also exist to standard Python executable.
        # Currently supported: "-S" (alias "no_site"),
        # "static_hashes" (do not use hash randomization),
        # "no_warnings" (do not give Python run time warnings),
        # "-O" (alias "no_asserts"), "no_docstrings" (do not use
        # doc strings), "-u" (alias "unbuffered"), "isolated",
        # (do not load outside code) and "-m" (package mode,
        # compile as "package.__main__"). Default empty.
        #
        # "--python-debug",
        # Use debug version or not. Default uses what you are
        # using to run Nuitka, most likely a non-debug version.
        # Only for debugging and testing purposes.
        #
        # "--python-for-scons=PATH",
        # When compiling with Python 3.4 provide the path of a
        # Python binary to use for Scons. Otherwise Nuitka can
        # use what you run Nuitka with, or find Python
        # installation, e.g. from Windows registry. On Windows,
        # a Python 3.5 or higher is needed. On non-Windows, a
        # Python 2.6 or 2.7 will do as well.
        #
        # "--main=PATH",
        # If specified once, this takes the place of the
        # positional argument, i.e. the filename to compile.
        # When given multiple times, it enables "multidist" (see
        # User Manual) it allows you to create binaries that
        # depending on file name or invocation name.
        ## Control the inclusion of modules and packages in result:
        #
        # f"--include-package=./{proj_conf['src_path']}/*",
        # Include a whole package. Give as a Python namespace,
        # e.g. "some_package.sub_package" and Nuitka will then
        # find it and include it and all the modules found below
        # that disk location in the binary or extension module
        # it creates, and make it available for import by the
        # code. To avoid unwanted sub packages, e.g. tests you
        # can e.g. do this "--nofollow-import-to=*.tests".
        # Default empty.
        #
        # "--include-module=MODULE",
        # Include a single module. Give as a Python namespace,
        # e.g. "some_package.some_module" and Nuitka will then
        # find it and include it in the binary or extension
        # module it creates, and make it available for import by
        # the code. Default empty.
        #
        # "--include-plugin-directory=mostest",
        # Include also the code found in that directory,
        # considering as if they are each given as a main file.
        # Overrides all other inclusion options. You ought to
        # prefer other inclusion options, that go by names,
        # rather than filenames, those find things through being
        # in "sys.path". This option is for very special use
        # cases only. Can be given multiple times. Default
        # empty.
        #
        # "--include-plugin-files=PATTERN",
        # Include into files matching the PATTERN. Overrides all
        # other follow options. Can be given multiple times.
        # Default empty.
        #
        "--prefer-source-code",
        # For already compiled extension modules, where there is
        # both a source file and an extension module, normally
        # the extension module is used, but it should be better
        # to compile the module from available source code for
        # best performance. If not desired, there is --no-
        # prefer-source-code to disable warnings about it.
        # Default off.
        ## Control the following into imported modules:
        #
        # "--follow-imports",
        # Descend into all imported modules. Defaults to on in
        # standalone mode, otherwise off.
        #
        # "--follow-import-to=MODULE/PACKAGE",
        # Follow to that module if used, or if a package, to the
        # whole package. Can be given multiple times. Default
        # empty.
        #
        # "--nofollow-import-to=MODULE/PACKAGE",
        # Do not follow to that module name even if used, or if
        # a package name, to the whole package in any case,
        # overrides all other options. This can also contain
        # patterns, e.g. "*.tests". Can be given multiple times.
        # Default empty.
        #
        # "--nofollow-imports"
        # Do not descend into any imported modules at all,
        # overrides all other inclusion options and not usable
        # for standalone mode. Defaults to off.
        #
        # "--follow-stdlib"
        # Also descend into imported modules from standard
        # library. This will increase the compilation time by a
        # lot and is also not well tested at this time and
        # sometimes won't work. Defaults to off.
        # Onefile options:
        #
        # "--onefile-tempdir-spec=ONEFILE_TEMPDIR_SPEC",
        # Use this as a folder to unpack to in onefile mode.
        # Defaults to '{TEMP}/onefile_{PID}_{TIME}', i.e. user
        # temporary directory and being non-static it's removed.
        # Use e.g. a string like
        #'{CACHE_DIR}/{COMPANY}/{PRODUCT}/{VERSION}' which is a
        # good static cache path, this will then not be removed.
        #
        # "--onefile-child-grace-time=GRACE_TIME_MS",
        # When stopping the child, e.g. due to CTRL-C or
        # shutdown, etc. the Python code gets a
        # "KeyboardInterrupt", that it may handle e.g. to flush
        # data. This is the amount of time in ms, before the
        # child it killed in the hard way. Unit is ms, and
        # default 5000.
        #
        # "--onefile-no-compression",
        # When creating the onefile, disable compression of the
        # payload. This is mostly for debug purposes, or to save
        # time. Default is off.
        #
        "--onefile-as-archive",
        # When creating the onefile, use an archive format, that
        # can be unpacked with "nuitka-onefile-unpack" rather
        # than a stream that only the onefile program itself
        # unpacks. Default is off.
        ## Data files:
        #
        # f"--include-package-data={proj_conf['modname']}",
        # Include data files for the given package name. DLLs
        # and extension modules are not data files and never
        # included like this. Can use patterns the filenames as
        # indicated below. Data files of packages are not
        # included by default, but package configuration can do
        # it. This will only include non-DLL, non-extension
        # modules, i.e. actual data files. After a ":",
        # optionally a filename pattern can be given as well,
        # selecting only matching files. Examples: "--include-
        # package-data=package_name" (all files) "--include-
        # package-data=package_name:*.txt" (only certain type) ",
        # --include-package-data=package_name:some_filename.dat
        # (concrete file) Default empty.
        #
        # "--include-data-files=DESC",
        # Include data files by filenames in the distribution.
        # There are many allowed forms. With '--include-data-
        # files=/path/to/file/*.txt=folder_name/some.txt' it
        # will copy a single file and complain if it's multiple.
        # With '--include-data-
        # files=/path/to/files/*.txt=folder_name/' it will put
        # all matching files into that folder. For recursive
        # copy there is a form with 3 values that '--include-
        # data-files=/path/to/scan=folder_name/=**/*.txt' that
        # will preserve directory structure. Default empty.
        #
        # "--include-data-dir=DIRECTORY",
        # Include data files from complete directory in the
        # distribution. This is recursive. Check '--include-
        # data-files' with patterns if you want non-recursive
        # inclusion. An example would be '--include-data-
        # dir=/path/some_dir=data/some_dir' for plain copy, of
        # the whole directory. All non-code files are copied, if
        # you want to use '--noinclude-data-files' option to
        # remove them. Default empty.
        #
        # "--noinclude-data-files=PATTERN",
        # Do not include data files matching the filename
        # pattern given. This is against the target filename,
        # not source paths. So to ignore a file pattern from
        # package data for 'package_name' should be matched as
        #'package_name/*.txt'. Or for the whole directory
        # simply use 'package_name'. Default empty.
        #
        # "--include-onefile-external-data=PATTERN",
        # Include the specified data file patterns outside of
        # the onefile binary, rather than on the inside. Makes
        # only sense in case of '--onefile' compilation. First
        # files have to be specified as included with other
        # `--include-*data*` options, and then this refers to
        # target paths inside the distribution. Default empty.
        #
        # "--list-package-data=LIST_PACKAGE_DATA",
        # Output the data files found for a given package name.
        # Default not done.
        #
        # "--include-raw-dir=DIRECTORY",
        # Include raw directories completely in the
        # distribution. This is recursive. Check '--include-
        # data-dir' to use the sane option. Default empty.
        # Metadata support:
        #
        # "--include-distribution-metadata=DISTRIBUTION",
        # Include metadata information for the given
        # distribution name. Some packages check metadata for
        # presence, version, entry points, etc. and without this
        # option given, it only works when it's recognized at
        # compile time which is not always happening. This of
        # course only makes sense for packages that are included
        # in the compilation. Default empty.
        # DLL files:
        #
        # "--noinclude-dlls=PATTERN",
        # Do not include DLL files matching the filename pattern
        # given. This is against the target filename, not source
        # paths. So ignore a DLL 'someDLL' contained in the
        # package 'package_name' it should be matched as
        #'package_name/someDLL.*'. Default empty.
        #
        # "--list-package-dlls=LIST_PACKAGE_DLLS",
        # Output the DLLs found for a given package name.
        # Default not done.
        #
        # "--list-package-exe=LIST_PACKAGE_EXE",
        # Output the EXEs found for a given package name.
        # Default not done.
        # Control the warnings to be given by Nuitka:
        #
        "--warn-implicit-exceptions",
        # Enable warnings for implicit exceptions detected at
        # compile time.
        #
        "--warn-unusual-code",
        # Enable warnings for unusual code detected at compile
        # time.
        #
        "--assume-yes-for-downloads",
        # Allow Nuitka to download external code if necessary,
        # e.g. dependency walker, ccache, and even gcc on
        # Windows. To disable, redirect input from nul device,
        # e.g. "</dev/null" or "<NUL:". Default is to prompt.
        #
        # "--nowarn-mnemonic=MNEMONIC",
        # Disable warning for a given mnemonic. These are given
        # to make sure you are aware of certain topics, and
        # typically point to the Nuitka website. The mnemonic is
        # the part of the URL at the end, without the HTML
        # suffix. Can be given multiple times and accepts shell
        # pattern. Default empty.
        ## Immediate execution after compilation:
        #
        # "--run",
        # Execute immediately the created binary (or import the
        # compiled module). Defaults to off.
        #
        # "--debugger",
        # Execute inside a debugger, e.g. "gdb" or "lldb" to
        # automatically get a stack trace. The debugger is
        # automatically chosen unless specified by name with the
        # NUITKA_DEBUGGER_CHOICE environment variable. Defaults
        # to off.
        ## Compilation choices:
        #
        # "--user-package-configuration-file=YAML_FILENAME",
        # User provided Yaml file with package configuration.
        # You can include DLLs, remove bloat, add hidden
        # dependencies. Check the Nuitka Package Configuration
        # Manual for a complete description of the format to
        # use. Can be given multiple times. Defaults to empty.
        #
        # "--full-compat",
        # Enforce absolute compatibility with CPython. Do not
        # even allow minor deviations from CPython behavior,
        # e.g. not having better tracebacks or exception
        # messages which are not really incompatible, but only
        # different or worse. This is intended for tests only
        # and should *not* be used.
        #
        # "--file-reference-choice=FILE_MODE",
        # Select what value "__file__" is going to be. With
        # "runtime" (default for standalone binary mode and
        # module mode), the created binaries and modules, use
        # the location of themselves to deduct the value of
        # "__file__". Included packages pretend to be in
        # directories below that location. This allows you to
        # include data files in deployments. If you merely seek
        # acceleration, it's better for you to use the
        # "original" value, where the source files location will
        # be used. With "frozen" a notation "<frozen
        # module_name>" is used. For compatibility reasons, the
        # "__file__" value will always have ".py" suffix
        # independent of what it really is.
        #
        # "--module-name-choice=MODULE_NAME_MODE",
        # Select what value "__name__" and "__package__" are
        # going to be. With "runtime" (default for module mode),
        # the created module uses the parent package to deduce
        # the value of "__package__", to be fully compatible.
        # The value "original" (default for other modes) allows
        # for more static optimization to happen, but is
        # incompatible for modules that normally can be loaded
        # into any package.
        ## Output choices:
        #
        f"--output-filename={proj_conf['homename']}_{proj_conf['version']}",
        # Specify how the executable should be named. For
        # extension modules there is no choice, also not for
        # standalone mode and using it will be an error. This
        # may include path information that needs to exist
        # though. Defaults to '<program_name>.bin' on this
        # platform.
        #
        f"--output-dir={_output_dir()}",
        # Specify where intermediate and final output files
        # should be put. The DIRECTORY will be populated with
        # build folder, dist folder, binaries, etc. Defaults to
        # current directory.
        #
        # "--remove-output",
        # Removes the build directory after producing the module
        # or exe file. Defaults to off.
        #
        # "--no-pyi-file",
        # Do not create a '.pyi' file for extension modules
        # created by Nuitka. This is used to detect implicit
        # imports. Defaults to off.
        #
        # "--no-pyi-stubs",
        # Do not use stubgen when creating a '.pyi' file for
        # extension modules created by Nuitka. They expose your
        # API, but stubgen may cause issues. Defaults to off.
        ## Deployment control:
        #
        "--deployment",
        # Disable code aimed at making finding compatibility
        # issues easier. This will e.g. prevent execution with
        # "-c" argument, which is often used by code that
        # attempts run a module, and causes a program to start
        # itself over and over potentially. Disable once you
        # deploy to end users, for finding typical issues, this
        # is very helpful during development. Default off.
        #
        # "--no-deployment-flag=FLAG",
        # Keep deployment mode, but disable selectively parts of
        # it. Errors from deployment mode will output these
        # identifiers. Default empty.
        # Environment control:
        #
        # "--force-runtime-environment-variable=VARIABLE_SPEC",
        # Force an environment variables to a given value.
        # Default empty.
        # Debug features:
        #
        # "--debug",
        # Executing all self checks possible to find errors in
        # Nuitka, do not use for production. Defaults to off.
        #
        # "--no-debug-immortal-assumptions",
        # Disable check normally done with "--debug". With
        # Python3.12+ do not check known immortal object
        # assumptions. Some C libraries corrupt them. Defaults
        # to check being made if "--debug" is on.
        #
        # "--unstripped",
        # Keep debug info in the resulting object file for
        # better debugger interaction. Defaults to off.
        #
        # "--profile",
        # Enable vmprof based profiling of time spent. Not
        # working currently. Defaults to off.
        #
        # "--trace-execution",
        # Traced execution output, output the line of code
        # before executing it. Defaults to off.
        #
        # "--xml=XML_FILENAME",
        # Write the internal program structure, result of
        # optimization in XML form to given filename.
        #
        # "--experimental=FLAG",
        # Use features declared as 'experimental'. May have no
        # effect if no experimental features are present in the
        # code. Uses secret tags (check source) per experimented
        # feature.
        #
        # "--low-memory",
        # Attempt to use less memory, by forking less C
        # compilation jobs and using options that use less
        # memory. For use on embedded machines. Use this in case
        # of out of memory problems. Defaults to off.
        #
        # "--create-environment-from-report=CREATE_ENVIRONMENT_FROM_REPORT",
        # Create a new virtualenv in that non-existing path from
        # the report file given with e.g. '--report=compilation-
        # report.xml'. Default not done.
        #
        # "--generate-c-only",
        # Generate only C source code, and do not compile it to
        # binary or module. This is for debugging and code
        # coverage analysis that doesn't waste CPU. Defaults to
        # off. Do not think you can use this directly.
        ## Nuitka Development features:
        #
        "--devel-missing-code-helpers",
        # Report warnings for code helpers for types that were
        # attempted, but don't exist. This helps to identify
        # opportunities for improving optimization of generated
        # code from type knowledge not used. Default False.
        #
        "--devel-missing-trust",
        # Report warnings for imports that could be trusted, but
        # currently are not. This is to identify opportunities
        # for improving handling of hard modules, where this
        # sometimes could allow more static optimization.
        # Default False.
        #
        # "--devel-recompile-c-only",
        # This is not incremental compilation, but for Nuitka
        # development only. Takes existing files and simply
        # compiles them as C again after doing the Python steps.
        # Allows compiling edited C files for manual debugging
        # changes to the generated source. Allows us to add
        # printing, check and print values, but it is now what
        # users would want. Depends on compiling Python source
        # to determine which files it should look at.
        #
        # "--devel-internal-graph",
        # Create graph of optimization process internals, do not
        # use for whole programs, but only for small test cases.
        # Defaults to off.
        ## Backend C compiler choice:
        #
        # "--clang",
        # Enforce the use of clang. On Windows this requires a
        # working Visual Studio version to piggy back on.
        # Defaults to off.
        #
        # "--mingw64",
        # Enforce the use of MinGW64 on Windows. Defaults to off
        # unless MSYS2 with MinGW Python is used.
        #
        # "--msvc=MSVC_VERSION",
        # Enforce the use of specific MSVC version on Windows.
        # Allowed values are e.g. "14.3" (MSVC 2022) and other
        # MSVC version numbers, specify "list" for a list of
        # installed compilers, or use "latest".  Defaults to
        # latest MSVC being used if installed, otherwise MinGW64
        # is used.
        #
        # "--jobs=N",
        # Specify the allowed number of parallel C compiler
        # jobs. Negative values are system CPU minus the given
        # value. Defaults to the full system CPU count unless
        # low memory mode is activated, then it defaults to 1.
        #
        # "--lto=choice",
        # Use link time optimizations (MSVC, gcc, clang).
        # Allowed values are "yes", "no", and "auto" (when it's
        # known to work). Defaults to "auto".
        #
        # "--static-libpython=choice",
        # Use static link library of Python. Allowed values are
        # "yes", "no", and "auto" (when it's known to work).
        # Defaults to "auto".
        #
        # "--cf-protection=PROTECTION_MODE",
        # This option is gcc specific. For the gcc compiler,
        # select the "cf-protection" mode. Default "auto" is to
        # use the gcc default value, but you can override it,
        # e.g. to disable it with "none" value. Refer to gcc
        # documentation for "-fcf-protection" for the details.
        ## Cache Control:
        #
        # "--disable-cache=DISABLED_CACHES",
        # Disable selected caches, specify "all" for all cached.
        # Currently allowed values are:
        # "all","ccache","bytecode","compression". can be given
        # multiple times or with comma separated values. Default
        # none.
        #
        # "--clean-cache=CLEAN_CACHES",
        # Clean the given caches before executing, specify "all",
        # for all cached. Currently allowed values are:
        # "all","ccache","bytecode","compression". can be given
        # multiple times or with comma separated values. Default
        # none.
        ## PGO compilation choices:
        #
        # "--pgo-c",
        # Enables C level profile guided optimization (PGO), by
        # executing a dedicated build first for a profiling run,
        # and then using the result to feedback into the C
        # compilation. Note: This is experimental and not
        # working with standalone modes of Nuitka yet. Defaults
        # to off.
        #
        # "--pgo-args=PGO_ARGS",
        # Arguments to be passed in case of profile guided
        # optimization. These are passed to the special built
        # executable during the PGO profiling run. Default
        # empty.
        #
        # "--pgo-executable=PGO_EXECUTABLE",
        # Command to execute when collecting profile
        # information. Use this only, if you need to launch it
        # through a script that prepares it to run. Default use
        # created program.
        ## Tracing features:
        #
        # "--report=./output/nuitka_report.log",
        # Report module, data files, compilation, plugin, etc.
        # details in an XML output file. This is also super
        # useful for issue reporting. These reports can e.g. be
        # used to re-create the environment easily using it with
        # '--create-environment-from-report', but contain a lot
        # of information. Default is off.
        #
        # "--report-diffable",
        # Report data in diffable form, i.e. no timing or memory
        # usage values that vary from run to run. Default is
        # off.
        #
        # "--report-user-provided=KEY_VALUE",
        # Report data from you. This can be given multiple times
        # and be anything in 'key=value' form, where key should
        # be an identifier, e.g. use '--report-user-
        # provided=pipenv-lock-hash=64a5e4' to track some input
        # values. Default is empty.
        #
        # "--report-template=REPORT_DESC",
        # Report via template. Provide template and output
        # filename 'template.rst.j2:output.rst'. For built-in
        # templates, check the User Manual for what these are.
        # Can be given multiple times. Default is empty.
        #
        # "--quiet",
        # Disable all information outputs, but show warnings.
        # Defaults to off.
        #
        # "--show-scons",
        # Run the C building backend Scons with verbose
        # information, showing the executed commands, detected
        # compilers. Defaults to off.
        #
        # "--no-progressbar",
        # Disable progress bars. Defaults to off.
        #
        "--show-progress",
        # Obsolete: Provide progress information and statistics.
        # Disables normal progress bar. Defaults to off.
        #
        "--show-memory",
        # Provide memory information and statistics. Defaults to
        # off.
        #
        "--show-modules",
        # Provide information for included modules and DLLs
        # Obsolete: You should use '--report' file instead.
        # Defaults to off.
        #
        # "--show-modules-output=./output/nuitka_modules.log",
        # Where to output '--show-modules', should be a
        # filename. Default is standard output.
        #
        # "--verbose",
        # Output details of actions taken, esp. in
        # optimizations. Can become a lot. Defaults to off.
        #
        # "--verbose-output=PATH",
        # Where to output from '--verbose', should be a
        # filename. Default is standard output.
        ## General OS controls:
        #
        # "--force-stdout-spec=FORCE_STDOUT_SPEC",
        # Force standard output of the program to go to this
        # location. Useful for programs with disabled console
        # and programs using the Windows Services Plugin of
        # Nuitka commercial. Defaults to not active, use e.g.
        #'{PROGRAM_BASE}.out.txt', i.e. file near your program,
        # check User Manual for full list of available values.
        #
        # "--force-stderr-spec=FORCE_STDERR_SPEC",
        # Force standard error of the program to go to this
        # location. Useful for programs with disabled console
        # and programs using the Windows Services Plugin of
        # Nuitka commercial. Defaults to not active, use e.g.
        #'{PROGRAM_BASE}.err.txt', i.e. file near your program,
        # check User Manual for full list of available values.
        # Windows specific controls:
        #
        "--windows-console-mode=disable",
        # Select console mode to use. Default mode is 'force'
        # and creates a console window unless the program was
        # started from one. With 'disable' it doesn't create or
        # use a console at all. With 'attach' an existing
        # console will be used for outputs. With 'hide' a newly
        # spawned console will be hidden and an already existing
        # console will behave like 'force'. Default is 'force'.
        #
        # "--windows-icon-from-ico={proj_conf['icon']}",
        # Add executable icon. Can be given multiple times for
        # different resolutions or files with multiple icons
        # inside. In the later case, you may also suffix with
        # <n> where n is an integer index starting from 1,
        # specifying a specific icon to be included, and all
        # others to be ignored.
        #
        # "--windows-icon-from-exe=ICON_EXE_PATH",
        # Copy executable icons from this existing executable
        # (Windows only).
        #
        # "--onefile-windows-splash-screen-image={proj_conf['icon']}",
        # When compiling for Windows and onefile, show this
        # while loading the application. Defaults to off.
        #
        "--windows-uac-admin",
        # Request Windows User Control, to grant admin rights on
        # execution. (Windows only). Defaults to off.
        #
        # "--windows-uac-uiaccess",
        # Request Windows User Control, to enforce running from
        # a few folders only, remote desktop access. (Windows
        # only). Defaults to off.
        ## macOS specific controls:
        #
        # "--macos-create-app-bundle",
        # When compiling for macOS, create a bundle rather than
        # a plain binary application. This is the only way to
        # unlock the disabling of console, get high DPI
        # graphics, etc. and implies standalone mode. Defaults
        # to off.
        #
        # "--macos-target-arch=MACOS_TARGET_ARCH",
        # What architectures is this to supposed to run on.
        # Default and limit is what the running Python allows
        # for. Default is "native" which is the architecture the
        # Python is run with.
        #
        # "--macos-app-icon=ICON_PATH",
        # Add icon for the application bundle to use. Can be
        # given only one time. Defaults to Python icon if
        # available.
        #
        # "--macos-signed-app-name=MACOS_SIGNED_APP_NAME",
        # Name of the application to use for macOS signing.
        # Follow "com.YourCompany.AppName" naming results for
        # best results, as these have to be globally unique, and
        # will potentially grant protected API accesses.
        #
        # "--macos-app-name=MACOS_APP_NAME",
        # Name of the product to use in macOS bundle
        # information. Defaults to base filename of the binary.
        #
        # "--macos-app-mode=APP_MODE",
        # Mode of application for the application bundle. When
        # launching a Window, and appearing in Docker is
        # desired, default value "gui" is a good fit. Without a
        # Window ever, the application is a "background",
        # application. For UI elements that get to display
        # later, "ui-element" is in-between. The application
        # will not appear in dock, but get full access to
        # desktop when it does open a Window later.
        #
        # "--macos-sign-identity=MACOS_APP_VERSION",
        # When signing on macOS, by default an ad-hoc identify
        # will be used, but with this option your get to specify
        # another identity to use. The signing of code is now
        # mandatory on macOS and cannot be disabled. Use "auto",
        # to detect your only identity installed. Default "ad-
        # hoc" if not given.
        #
        # "--macos-sign-notarization",
        # When signing for notarization, using a proper TeamID
        # identity from Apple, use the required runtime signing
        # option, such that it can be accepted.
        #
        # "--macos-app-version=MACOS_APP_VERSION",
        # Product version to use in macOS bundle information.
        # Defaults to "1.0" if not given.
        #
        # "--macos-app-protected-resource=RESOURCE_DESC",
        # Request an entitlement for access to a macOS protected
        # resources, e.g.
        # "NSMicrophoneUsageDescription:Microphone access for
        # recording audio." requests access to the microphone
        # and provides an informative text for the user, why
        # that is needed. Before the colon, is an OS identifier
        # for an access right, then the informative text. Legal
        # values can be found on https://developer.apple.com/doc
        # umentation/bundleresources/information_property_list/p
        # rotected_resources and the option can be specified
        # multiple times. Default empty.
        ## Linux specific controls:
        #
        f"--linux-icon={proj_conf['icon']}",
        # Add executable icon for onefile binary to use. Can be
        # given only one time. Defaults to Python icon if
        # available.
        # Binary Version Information:
        #
        "--company-name=VALCOM",
        # Name of the company to use in version information.
        # Defaults to unused.
        #
        # "--product-name=PRODUCT_NAME",
        # Name of the product to use in version information.
        # Defaults to base filename of the binary.
        #
        # "--file-version=FILE_VERSION",
        # File version to use in version information. Must be a
        # sequence of up to 4 numbers, e.g. 1.0 or 1.0.0.0, no
        # more digits are allowed, no strings are allowed.
        # Defaults to unused.
        #
        f"--product-version={proj_conf['version']}",
        # Product version to use in version information. Same
        # rules as for file version. Defaults to unused.
        #
        # "--file-description=FILE_DESCRIPTION",
        # Description of the file used in version information.
        # Windows only at this time. Defaults to binary
        # filename.
        #
        # "--copyright=COPYRIGHT_TEXT",
        # Copyright used in version information. Windows/macOS
        # only at this time. Defaults to not present.
        #
        # "--trademarks=TRADEMARK_TEXT",
        # Trademark used in version information. Windows/macOS
        # only at this time. Defaults to not present.
        # Plugin control:
        #
        "--enable-plugins=pyside6",
        # Enabled plugins. Must be plug-in names. Use '--plugin-
        # list' to query the full list and exit. Default empty.
        #
        # "--disable-plugins=PLUGIN_NAME",
        # Disabled plugins. Must be plug-in names. Use '--
        # plugin-list' to query the full list and exit. Most
        # standard plugins are not a good idea to disable.
        # Default empty.
        #
        # "--user-plugin=PATH",
        # The file name of user plugin. Can be given multiple
        # times. Default empty.
        #
        # "--plugin-list",
        # Show list of all available plugins and exit. Defaults
        # to off.
        #
        # "--plugin-no-detection",
        # Plugins can detect if they might be used, and the you
        # can disable the warning via "--disable-plugin=plugin-
        # that-warned", or you can use this option to disable
        # the mechanism entirely, which also speeds up
        # compilation slightly of course as this detection code
        # is run in vain once you are certain of which plugins
        # to use. Defaults to off.
        #
        # "--module-parameter=MODULE_PARAMETERS",
        # Provide a module parameter. You are asked by some
        # packages to provide extra decisions. Format is
        # currently --module-parameter=module.name-option-
        # name=value Default empty.
        #
        # "--show-source-changes=SHOW_SOURCE_CHANGES",
        # ?Show source changes to original Python file content
        # before compilation. Mostly intended for developing
        # plugins and Nuitka package configuration. Use e.g. '--
        # show-source-changes=numpy.**' to see all changes below
        # a given namespace or use '*' to see everything which
        # can get a lot. Default empty.
        ## Cross compilation:
        #
        # "--target=TARGET_DESC",
        # Cross compilation target. Highly experimental and in
        # development, not supposed to work yet. We are working
        # on '--target=wasi' and nothing else yet.
        ## Plugin options of 'anti-bloat' (categories: core):
        #
        # "--show-anti-bloat-changes",
        # Annotate what changes are done by the plugin.
        #
        # "--noinclude-setuptools-mode=NOINCLUDE_SETUPTOOLS_MODE",
        # What to do if a 'setuptools' or import is encountered.
        # This package can be big with dependencies, and should
        # definitely be avoided. Also handles 'setuptools_scm'.
        #
        # "--noinclude-pytest-mode=NOINCLUDE_PYTEST_MODE",
        # What to do if a 'pytest' import is encountered. This
        # package can be big with dependencies, and should
        # definitely be avoided. Also handles 'nose' imports.
        #
        # "--noinclude-unittest-mode=NOINCLUDE_UNITTEST_MODE",
        # What to do if a unittest import is encountered. This
        # package can be big with dependencies, and should
        # definitely be avoided.
        #
        # "--noinclude-pydoc-mode=NOINCLUDE_PYDOC_MODE",
        # What to do if a pydoc import is encountered. This
        # package use is mark of useless code for deployments
        # and should be avoided.
        #
        # "--noinclude-IPython-mode=NOINCLUDE_IPYTHON_MODE",
        # What to do if a IPython import is encountered. This
        # package can be big with dependencies, and should
        # definitely be avoided.
        #
        # "--noinclude-dask-mode=NOINCLUDE_DASK_MODE",
        # What to do if a 'dask' import is encountered. This
        # package can be big with dependencies, and should
        # definitely be avoided.
        #
        # "--noinclude-numba-mode=NOINCLUDE_NUMBA_MODE",
        # What to do if a 'numba' import is encountered. This
        # package can be big with dependencies, and is currently
        # not working for standalone. This package is big with
        # dependencies, and should definitely be avoided.
        #
        # "--noinclude-default-mode=NOINCLUDE_DEFAULT_MODE",
        # This actually provides the default "warning" value for
        # above options, and can be used to turn all of these
        # on.
        #
        # "--noinclude-custom-mode=CUSTOM_CHOICES",
        # What to do if a specific import is encountered. Format
        # is module name, which can and should be a top level
        # package and then one choice, "error", "warning",
        # "nofollow", e.g. PyQt5:error.
    ]"""

    compile_args = [
        "--follow-imports",
        "--python-flag=-O",
        "--assume-yes-for-downloads",
        f"--output-filename={proj_conf['homename']}_{proj_conf['version']}."
        + ("bin" if is_linux() else "exe"),
        f"--output-dir={_output_dir()}",
        f"--windows-icon-from-ico={proj_conf['icon']}",
        f"--linux-icon={proj_conf['icon']}",
        # "--company-name=VALCOM",
        f"--product-name={str(proj_conf['modname']).rsplit(' ')[0]}",
        # f"--copyright={© 2024 МояКомпания}"
        "--enable-plugins=pyside6",
        "--lto=yes",
        # Лучшая оптимизация
        "--low-memory",
        # раньше здесь стоял ручной "--jobs=cpu_count()//2" (по ФИЗИЧЕСКИМ ядрам,
        # не по multiprocessing.cpu_count() напрямую) - с --lto=yes каждый
        # параллельный job компилятора (cl.exe на Windows) держит в памяти
        # большой оптимизируемый translation unit сам по себе, и job на КАЖДЫЙ
        # логический поток (12 на 6-ядерной/12-поточной машине) реально забивало
        # память до "compiler is out of heap space in pass 2". Ручная оценка
        # помогла для мелких файлов (openpyxl), но не для по-настоящему больших
        # (module.pyqtgraph.graphicsItems.ViewBox.ViewBox.c) - --low-memory
        # специально для этого у самой Nuitka: подразумевает --jobs=1 и вообще
        # экономнее по памяти на каждом шаге ценой более долгой сборки, не
        # только числом параллельных job'ов
        ## Оптимизация размера
        "--noinclude-default-mode=error",
        "--noinclude-pytest-mode=nofollow",
        "--noinclude-setuptools-mode=nofollow",
        "--noinclude-unittest-mode=nofollow",
    ]

    for module_name in proj_conf.get("nuitka", {}).get("nofollow_import_to") or []:
        # тяжёлые/неиспользуемые в рантайме зависимости - см. коммент к ключу
        # nofollow_import_to в pyproject.toml [tool.pyencase.nuitka] (например
        # openpyxl - MSVC давится компиляцией сгенерированного
        # openpyxl.chart.axis.c, "out of heap space in pass 2", а сам пакет нигде
        # реально не используется)
        compile_args.append(f"--nofollow-import-to={module_name}")

    if debug:
        compile_args.extend(
            [
                "--product-version=000.0.0",
                "--onefile",
                "--windows-console-mode=force",
                "--python-flag=-S",
                "--python-flag=-u",
                "--python-flag=-B",
                "--python-flag=-m",
                "--warn-implicit-exceptions",
                "--warn-unusual-code",
                "--prefer-source-code",
                "--show-progress",
                "--show-memory",
                "--show-modules",
            ]
        )
    else:
        console_mode = proj_conf.get("nuitka", {}).get("windows_console_mode") or "disable"
        """[tool.pyencase.nuitka].windows_console_mode - "disable" (по умолчанию,
        чистое гуи: консоль не создаётся и не используется) или "attach" для
        программ, у которых В ТОМ ЖЕ бинарнике живёт консольный режим: тогда
        запуск из cmd/терминала печатает в РОДИТЕЛЬСКУЮ консоль, а обычный запуск
        ярлыком по-прежнему не плодит чёрное окно. Без "attach" вывод консольных
        подкоманд собранного exe уходит в никуда"""

        compile_args.extend(
            [
                f"--product-version={str(proj_conf['version']).rsplit(' ')[0]}",
                "--standalone",
                f"--windows-console-mode={console_mode}",
                "--deployment",
            ]
        )

    return nuitka_interpret_and_compile(
        Path(f"{proj_conf['src_path']}/{proj_conf['modname']}"), *compile_args
    )


############ ======================== COMPILE END ======================== ############

############ ======================== INSTALLER START ======================== ############


def _output_dir() -> Path:
    "куда класть всё, что pyencase собирает - output_dir в [tool.pyencase] (по умолчанию 'output')"

    return Path(str(proj_conf.get("output_dir") or "output"))


def _dist_dir() -> Path:
    "Nuitka --standalone сложила сюда сборку (см. pack_from_nuitka) - <output_dir>/<имя_пакета>.dist"

    return _output_dir() / f"{proj_conf['modname']}.dist"


def find_executable(dist_dir: Path, homename: str, extension: str) -> Path:
    "исполняемый файл, который Nuitka --standalone оставила внутри dist_dir"

    matches = list(dist_dir.glob(f"{homename}_*.{extension}"))
    if not matches:
        raise FileNotFoundError(f"не нашли {homename}_*.{extension} в {dist_dir}")

    return matches[0]


def _vendor_excludes() -> list[str]:
    return list(proj_conf["installer"].get("vendor_exclude") or [])


def _is_vendor_data_file(path: Path) -> bool:
    """Файл достоин попасть в заводскую копию vendor-данных - см.
    [tool.pyencase.installer].vendor_exclude (glob-паттерны, например "*.yaml",
    "readme.txt" - дев-документация/исходники, приложению не нужны) + всегда
    исключённый служебный .git сабмодуля."""

    if ".git" in path.parts:
        return False

    return not any(path.match(pattern) for pattern in _vendor_excludes())


def _copy_vendor_data(destination_root: Path):
    """Копия всех [tool.pyencase.installer].vendor_data_dirs (кроме
    vendor_exclude/.git) под destination_root/<имя_папки>/... - заводской
    образец, который сам проект досевает в свой per-user конфиг при первом
    старте (это забота проекта, не installer'а - см. пример в
    example_pyproject.toml)."""

    for dirname in proj_conf["installer"].get("vendor_data_dirs") or []:
        source = Path(dirname)
        if not source.is_dir():
            continue

        for item in source.rglob("*"):
            if item.is_dir() or not _is_vendor_data_file(item):
                continue

            target = destination_root / dirname / item.relative_to(source)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(item, target)


def _vendor_org() -> str:
    "org-папка установки ({app}\\<vendor_org> на винде, /opt/<vendor_org> на линуксе) - см. vendor_org в конфиге"

    return str(proj_conf["installer"].get("vendor_org") or proj_conf["homename"])


def install_package(*, force: bool | None = None):
    """Собрать системный пакет из уже готовой Nuitka --standalone сборки
    (output/<имя_пакета>.dist/, см. `python -m tools.pyencase make`): .deb на
    linux (/opt/<vendor_org>/<пакет> + симлинк в /usr/bin), инсталлятор Inno
    Setup (.exe) на windows (Program Files\\<vendor_org>\\<Имя>) - требует секцию
    [tool.pyencase.installer] в pyproject.toml проекта (см.
    example_pyproject.toml). vendor_data_dirs (например settings/ у Barriator -
    конфигурация.db/темы/шрифты) едут рядом с бинарником read-only, per-user копию
    досевает уже само приложение при первом старте - это забота самого проекта,
    не installer'а.

    force - см. deploy_package()/_confirm() - -y/--yes/-n/--no из командной строки"""

    global shutil, uuid
    import shutil
    import uuid
    # ленивые - нужны только этой команде, остальные (make/convert_ui/...) их не
    # тянут; global делает имена видимыми и хелперам ниже (_build_deb,
    # _build_windows_installer и т.п.), которые install_package() вызывает дальше -
    # без этого пришлось бы дублировать те же 2 import в каждом из них

    if "installer" not in proj_conf:
        shell.print(
            "Нет секции [tool.pyencase.installer] в pyproject.toml - см. example_pyproject.toml",
            shell.palette.BIRed,
            shell.fillers.warning,
        )
        return 1

    dist_dir = _dist_dir()

    if not dist_dir.is_dir():
        shell.print(
            f"{dist_dir} не найден - сначала соберите Nuitka`й: python -m tools.pyencase make",
            shell.palette.BIRed,
            shell.fillers.warning,
        )
        return 1

    output_dir = _output_dir()

    if is_linux():
        package_path = _build_deb(dist_dir, output_dir)
    else:
        package_path = _build_windows_installer(dist_dir, output_dir)

    shell.print(f"Готово: {package_path}", shell.palette.BIGreen, shell.fillers.caption)

    deploy_package(package_path, force=force)

    return 0


def deploy_package(package_path: Path, *, force: bool | None = None):
    """скопировать готовый пакет (см. install_package) в deploy_dir из
    [tool.pyencase] (например сетевая шара с готовыми сборками) - если он вообще
    задан в pyproject.toml, ЕСТЬ ПРЯМО СЕЙЧАС (сеть/шара могут быть недоступны в
    моменте - не роняем сборку из-за этого) и пользователь подтвердил копирование.
    Любой из трёх случаев - тихо ничего не делаем, deploy_dir тут удобство, а не
    обязательный шаг.

    force - см. _confirm(): -y/--yes/-n/--no из командной строки решают за
    пользователя, без единого вопроса"""

    deploy_dir_conf = proj_conf.get("deploy_dir")
    if not deploy_dir_conf:
        return

    deploy_dir = Path(str(deploy_dir_conf))

    if not deploy_dir.is_dir():
        shell.print(
            f"deploy_dir не найден или недоступен ({deploy_dir}) - копирование пропущено",
            shell.palette.BIYellow,
            shell.fillers.warning,
        )
        return

    if not _confirm(f"Скопировать {package_path.name} в {deploy_dir}?", force=force):
        return

    global shutil
    import shutil

    target = deploy_dir / package_path.name
    shutil.copyfile(package_path, target)

    shell.print(f"Скопировано в {target}", shell.palette.BIGreen, shell.fillers.caption)


def deploy_dist_dir(*, force: bool | None = None):
    """скопировать ЦЕЛИКОМ папку сборки (см. _dist_dir - Nuitka --standalone, до
    какой-либо упаковки в системный пакет) в deploy_dir - та же осторожная логика,
    что и у deploy_package (см. её докстринг): нет deploy_dir в конфиге / он
    недоступен / сборки ещё нет / отказ подтверждения - тихо ничего не делаем.

    Отдельная функция, а не переиспользование deploy_package: та копирует ОДИН
    файл (готовый .deb/.exe), здесь же нужно скопировать целую ДИРЕКТОРИЮ (см.
    "build"/"make_nuitka" в main() - они останавливаются на голой Nuitka-сборке,
    без упаковки, и посылать им нечего, кроме самой этой папки)"""

    deploy_dir_conf = proj_conf.get("deploy_dir")
    if not deploy_dir_conf:
        return

    deploy_dir = Path(str(deploy_dir_conf))

    if not deploy_dir.is_dir():
        shell.print(
            f"deploy_dir не найден или недоступен ({deploy_dir}) - копирование пропущено",
            shell.palette.BIYellow,
            shell.fillers.warning,
        )
        return

    dist_dir = _dist_dir()
    if not dist_dir.is_dir():
        return
        # сборка не удалась (или это не --standalone) - копировать нечего

    if not _confirm(f"Скопировать папку сборки {dist_dir.name} в {deploy_dir}?", force=force):
        return

    target = deploy_dir / dist_dir.name
    shutil.rmtree(target, ignore_errors=True)
    shutil.copytree(dist_dir, target)

    shell.print(f"Скопировано в {target}", shell.palette.BIGreen, shell.fillers.caption)


def _confirm(question: str, *, force: bool | None = None) -> bool:
    """простой y/n в консоли. Вне интерактивного терминала (CI, вызов из скрипта,
    агент без stdin) - False без единого вопроса, а не зависание на input(): не
    у кого спрашивать. isatty() - первая линия защиты, но в MSYS/git-bash на
    Windows даже перенаправленный /dev/null иногда всё равно отвечает True - на
    этот случай input() дополнительно обёрнут в try/except EOFError, а не падает
    голым трейсбеком.

    force - ответ уже решён снаружи флагом командной строки (-y/--yes/-n/--no,
    см. main()) - тогда вопрос вообще не задаётся, ни интерактивно, ни через
    isatty()-эвристику выше"""

    if force is not None:
        shell.print(
            f"{question} - {'да' if force else 'нет'} (флаг -y/--yes или -n/--no)",
            shell.palette.BIYellow,
            shell.fillers.caption,
        )
        return force

    if not sys.stdin.isatty():
        shell.print(
            f"{question} - терминал не интерактивный, пропускаем без подтверждения",
            shell.palette.BIYellow,
            shell.fillers.warning,
        )
        return False

    try:
        answer = input(f"{question} [y/N] ").strip().lower()
    except EOFError:
        shell.print(
            f"{question} - stdin пуст, пропускаем без подтверждения",
            shell.palette.BIYellow,
            shell.fillers.warning,
        )
        return False

    return answer in ("y", "yes", "д", "да")


_ARCH_MAP = {"x86_64": "amd64", "aarch64": "arm64", "armv7l": "armhf"}
"platform.machine() -> имя архитектуры в терминах Debian (dpkg --print-architecture)"


def _debian_arch() -> str:
    return _ARCH_MAP.get(platform.machine(), platform.machine())


def _build_deb(dist_dir: Path, output_dir: Path) -> Path:
    """Собрать .deb из готовой Nuitka --standalone сборки. Устанавливает в
    /opt/<vendor_org>/<пакет>/ (самодостаточный бандл со своими библиотеками, как
    у Chrome/Slack/VSCode - НЕ /usr/lib, там ожидают систему пакетной зависимости
    между .so, а Nuitka всё носит с собой) + симлинк /usr/bin/<пакет> для запуска
    из любого места + .desktop-запись.

    Апдейт по версии: Package остаётся тем же именем при каждой сборке, а Version -
    из pyproject.toml - этого достаточно, чтобы dpkg сам считал новый .deb
    обновлением уже стоящего пакета (не отдельным новым), а не заменой: при `dpkg -i`
    он САМ удаляет файлы, которые были в СТАРОЙ версии пакета, но которых нет в
    новой. Бинарник дополнительно переименовываем в СТАБИЛЬНОЕ имя (без версии в
    названии файла, как кладёт Nuitka) - не полагаемся только на diff dpkg, симлинк
    /usr/bin/<пакет> при этом тоже не нужно переписывать на новый путь при апдейте."""

    vendor_org = _vendor_org()
    # БЕЗ .lower(): раньше принудительно приводили к нижнему регистру, следуя
    # обычаю Linux-пакетов класть вендорскую папку строчными - но vendor_org это
    # БРЕНД (см. app.setOrganizationName("Valcom") в barriator/app.py, тот же
    # регистр везде в репозитории), Debian Policy строчных для /opt не требует
    # (обязателен нижний регистр только у самого имени .deb-пакета - package_name
    # ниже, его не трогаем)
    package_name = str(proj_conf["modname"])
    version = str(proj_conf["version"])
    arch = _debian_arch()
    homename = str(proj_conf["homename"])

    executable = find_executable(dist_dir, homename, "bin")

    staging = output_dir / "deb" / f"{package_name}_{version}_{arch}"
    if staging.exists():
        shutil.rmtree(staging)

    install_dir = staging / "opt" / vendor_org / package_name
    shutil.copytree(dist_dir, install_dir)

    stable_exe_name = package_name
    (install_dir / executable.name).rename(install_dir / stable_exe_name)

    _copy_vendor_data(install_dir)
    icon_path = _copy_deb_icon(install_dir)

    bin_dir = staging / "usr" / "bin"
    bin_dir.mkdir(parents=True)
    (bin_dir / package_name).symlink_to(f"/opt/{vendor_org}/{package_name}/{stable_exe_name}")

    mime_type = _file_association_mime_type(package_name)
    _write_desktop_entry(staging, package_name, homename, icon_path, vendor_org, mime_type)

    needs_mime_hooks = mime_type is not None
    if needs_mime_hooks:
        _write_mime_package_xml(staging, package_name, mime_type)

    debian_dir = staging / "DEBIAN"
    debian_dir.mkdir()
    (debian_dir / "control").write_text(
        _control_file(package_name, version, arch), encoding="utf-8"
    )
    if needs_mime_hooks:
        _write_maintainer_scripts(debian_dir)

    deb_path = output_dir / f"{package_name}_{version}_{arch}.deb"
    _run_dpkg_deb(staging, deb_path)

    return deb_path


def _file_association_mime_type(package_name: str) -> str | None:
    """MIME-тип файлов, которые открывает это приложение - производный от
    [tool.pyencase.installer].file_extension (например ".db" -> "application/
    x-barriator-db"), None, если ключ не задан вовсе (тогда никакой ассоциации,
    как и раньше). СВОЙ, не переиспользующий чужой существующий MIME-тип (для
    ".db" это была бы application/vnd.sqlite3) - тот уже занят системным
    glob'ом, отдельный тип просто добавляет ЭТО приложение в список "Открыть с
    помощью", не отбирая обработчик по умолчанию (тот же принцип, что и у
    OpenWithProgids в Windows-инсталляторе, см. _iss_script)"""

    file_extension = proj_conf["installer"].get("file_extension")
    if not file_extension:
        return None

    return f"application/x-{package_name.lower()}-{file_extension.lstrip('.').lower()}"


def _copy_deb_icon(install_dir: Path) -> Path:
    icon_source = Path(proj_conf["icon"])
    icon_dest = install_dir / icon_source.name
    shutil.copy2(icon_source, icon_dest)
    return icon_dest


def _write_desktop_entry(
    staging: Path, package_name: str, homename: str, icon_path: Path, vendor_org: str,
    mime_type: str | None = None,
):
    apps_dir = staging / "usr" / "share" / "applications"
    apps_dir.mkdir(parents=True)

    icon_installed_path = f"/opt/{vendor_org}/{package_name}/{icon_path.name}"

    # %f - путь к файлу, которым запустили (двойной клик/"Открыть с помощью") -
    # без него файловый менеджер звал бы Exec БЕЗ аргумента вовсе, тем же путём,
    # что и голый запуск из меню; см. _file_association_mime_type/MimeType= ниже
    exec_line = f"Exec=/usr/bin/{package_name} %f\n" if mime_type else f"Exec=/usr/bin/{package_name}\n"
    mime_line = f"MimeType={mime_type};\n" if mime_type else ""

    content = (
        "[Desktop Entry]\n"
        "Type=Application\n"
        f"Name={homename}\n"
        f"Comment={proj_conf.get('description') or ''}\n"
        + exec_line
        + f"Icon={icon_installed_path}\n"
        "Terminal=false\n"
        "Categories=Utility;\n"
        + mime_line
    )
    (apps_dir / f"{package_name}.desktop").write_text(content, encoding="utf-8")


def _write_mime_package_xml(staging: Path, package_name: str, mime_type: str):
    """shared-mime-info XML (/usr/share/mime/packages/<пакет>.xml) - объявляет
    свой MIME-тип (см. _file_association_mime_type) и его glob (*<file_extension>).
    Добавляет ТИП в систему - не переопределяет вес/приоритет уже
    существующего типа с тем же glob'ом (см. её докстринг про application/
    vnd.sqlite3 у ".db") - на practике это значит "приложение теперь можно
    выбрать в Открыть с помощью", не "стало обработчиком по умолчанию" """

    mime_dir = staging / "usr" / "share" / "mime" / "packages"
    mime_dir.mkdir(parents=True)

    file_extension = proj_conf["installer"]["file_extension"]
    file_type_name = proj_conf["installer"].get("file_type_name") or proj_conf["homename"]

    content = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<mime-info xmlns="http://www.freedesktop.org/standards/shared-mime-info">\n'
        f'  <mime-type type="{mime_type}">\n'
        f"    <comment>{html.escape(str(file_type_name))}</comment>\n"
        f'    <glob pattern="*{file_extension}"/>\n'
        "  </mime-type>\n"
        "</mime-info>\n"
    )
    (mime_dir / f"{package_name}.xml").write_text(content, encoding="utf-8")


_MAINTAINER_SCRIPT = """#!/bin/sh
set -e

if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database -q /usr/share/applications || true
fi

if command -v update-mime-database >/dev/null 2>&1; then
    update-mime-database /usr/share/mime || true
fi
"""
"""postinst/postrm - ОДИН и тот же скрипт годится для обоих: и после установки, и
после удаления пакета нужно одно и то же - перестроить кэши desktop-database/
mime-database под текущий (уже изменившийся) набор .desktop/mime-XML файлов.
`|| true` - не валить установку/удаление пакета целиком, если эти утилиты
(shared-mime-info/desktop-file-utils) на голой системе не стоят вовсе - тогда
ассоциация просто не подхватится сама, не более того"""


def _write_maintainer_scripts(debian_dir: Path):
    "postinst/postrm - см. _MAINTAINER_SCRIPT. dpkg-deb требует их исполняемыми (0755)"

    for name in ("postinst", "postrm"):
        script_path = debian_dir / name
        script_path.write_text(_MAINTAINER_SCRIPT, encoding="utf-8")
        script_path.chmod(0o755)


def _control_file(package_name: str, version: str, arch: str) -> str:
    maintainer = (proj_conf.get("author_bio") or "unknown").splitlines()[0] or "unknown"

    return (
        f"Package: {package_name}\n"
        f"Version: {version}\n"
        "Section: utils\n"
        "Priority: optional\n"
        f"Architecture: {arch}\n"
        "Depends: libc6 (>= 2.31)\n"
        # Nuitka --standalone тащит зависимости (например PySide6/Qt) с собой
        # (rpath на свои .so рядом с бинарником) - системе не нужны ни python3, ни
        # системные копии этих библиотек. Минимальный базовый Depends без
        # dpkg-shlibdeps - можно уточнить точнее позже, если на совсем голой
        # системе не хватит какой-то низкоуровневой библиотеки
        f"Maintainer: {maintainer}\n"
        f"Description: {proj_conf.get('description') or homename}\n"
    )


def _run_dpkg_deb(staging: Path, deb_path: Path):
    try:
        run(
            ["dpkg-deb", "--build", "--root-owner-group", str(staging), str(deb_path)],
            check=True,
        )
    except FileNotFoundError as exc:
        raise FileNotFoundError(
            "dpkg-deb не найден - .deb можно собрать только на Debian-based "
            "дистрибутиве (Ubuntu/Debian/Mint/...)"
        ) from exc


def _stable_app_id_guid(homename: str) -> str:
    """GUID для Inno Setup AppId, если он не задан явно в pyproject.toml
    ([tool.pyencase.installer].app_id_guid) - детерминированный (uuid5 от
    homename), поэтому одинаковый между сборками ОДНОГО проекта без необходимости
    вручную генерировать его и хардкодить в конфиге самостоятельно. По этому GUID
    Windows/Inno Setup узнаёт "это обновление уже стоящего приложения", а не
    отдельное новое - если у проекта уже есть более ранние инсталляции со СВОИМ
    ранее захардкоженным GUID, задайте его явно через app_id_guid, иначе апдейт
    сломается у тех, кто уже поставил сборку до перехода на pyencase."""

    return str(uuid.uuid5(uuid.NAMESPACE_DNS, f"pyencase-installer-{homename}")).upper()


def _build_windows_installer(dist_dir: Path, output_dir: Path) -> Path:
    """Собрать setup.exe через Inno Setup (ISCC.exe). vendor_data_dirs (кроме
    vendor_exclude/.git) кладём read-only рядом с бинарником ({app}\\<имя_папки>) -
    как и на Linux, сам процесс досеет per-user app_config_dir() из них при первом
    старте. Никакого копирования в {userappdata} самим инсталлятором не делаем -
    та же логика, что и на Linux, где инсталлятор ставится от root'а и понятия не
    имеет, под каким пользователем приложение потом реально запустят.

    Апдейт по версии (см. AppId/CloseApplications/[InstallDelete] внутри
    _iss_script) - при повторном запуске инсталлятора новой версии: закрывает уже
    запущенную старую, стирает весь старый каталог установки, кладёт новую версию
    набело. Без этого пользователь мог бы годами гонять старый .exe, даже поставив
    поверх "обновление"."""

    iscc = _find_iscc()
    homename = str(proj_conf["homename"])
    version = str(proj_conf["version"])

    versioned_exe = find_executable(dist_dir, homename, "exe")
    stable_exe_name = f"{homename}.exe"
    # стабильное имя (НЕ меняется от версии к версии, в отличие от файла, который
    # реально кладёт Nuitka) - критично для апдейта: именно по совпадению ПУТИ
    # Windows Restart Manager понимает, что запущенный процесс держит файл,
    # который сейчас будет перезаписан, и CloseApplications успевает его закрыть
    # ДО того, как копирование файлов упрётся в "файл занят другим процессом"

    output_dir.mkdir(parents=True, exist_ok=True)
    script_path = output_dir / "installer.iss"
    script_path.write_text(
        _iss_script(dist_dir, output_dir, versioned_exe.name, stable_exe_name),
        encoding="utf-8",
    )

    run([str(iscc), str(script_path)], check=True)

    return output_dir / f"{homename}_{version}_setup.exe"


def _find_iscc() -> Path:
    "ISCC.exe - на PATH или в стандартном месте установки Inno Setup"

    on_path = shutil.which("ISCC") or shutil.which("ISCC.exe")
    if on_path:
        return Path(on_path)

    for env_var, subpath in (
        ("ProgramFiles(x86)", "Inno Setup 6"),
        ("ProgramFiles", "Inno Setup 6"),
        # `winget install JRSoftware.InnoSetup` (без прав администратора) ставит
        # именно сюда, а не в Program Files - реально проверено на боевой машине
        ("LocalAppData", "Programs\\Inno Setup 6"),
    ):
        base = os.environ.get(env_var)
        if not base:
            continue

        candidate = Path(base) / subpath / "ISCC.exe"
        if candidate.exists():
            return candidate

    raise FileNotFoundError(
        "ISCC.exe (Inno Setup) не найден - установите https://jrsoftware.org/isdl.php "
        "или добавьте ISCC.exe в PATH"
    )


def _iss_script(
    dist_dir: Path, output_dir: Path, versioned_exe_name: str, stable_exe_name: str
) -> str:
    installer_conf = proj_conf["installer"]
    homename = str(proj_conf["homename"])
    version = str(proj_conf["version"])
    vendor_org = _vendor_org()
    app_id_guid = installer_conf.get("app_id_guid") or _stable_app_id_guid(homename)

    icon = Path(proj_conf["icon"]).resolve()
    dist_dir = dist_dir.resolve()

    app_id_line = "AppId={{" + app_id_guid + "}}\n"
    # Inno Setup читает одиночные {...} как ссылку на константу ({app}, {group}...) -
    # чтобы получить буквальную фигурную скобку, её нужно удвоить: {{ и }} в
    # исходнике .iss дают на выходе один буквальный "{" и "}" вокруг GUID. Собираем
    # строку отдельно от f-строк ниже, чтобы не путаться в двойном экранировании

    excludes = ",".join([*_vendor_excludes(), ".git"])
    vendor_lines = "".join(
        f'Source: "{Path(dirname).resolve()}\\*"; DestDir: "{{app}}\\{dirname}"; '
        f'Excludes: "{excludes}"; Flags: recursesubdirs ignoreversion\n'
        for dirname in installer_conf.get("vendor_data_dirs") or []
        if Path(dirname).is_dir()
    )
    # каждая vendor_data_dirs (например settings/ у Barriator) едет СВОЕЙ строкой
    # под своим же именем рядом с бинарником - симметрично _copy_vendor_data() на
    # стороне .deb выше

    changes_associations_line, registry_section = _file_association_iss(
        installer_conf, homename, stable_exe_name
    )

    return (
        "[Setup]\n"
        + app_id_line
        + f"AppName={homename}\n"
        f"AppVersion={version}\n"
        f"DefaultDirName={{autopf}}\\{vendor_org}\\{homename}\n"
        f"DefaultGroupName={homename}\n"
        f"OutputDir={output_dir.resolve()}\n"
        f"OutputBaseFilename={homename}_{version}_setup\n"
        f"SetupIconFile={icon}\n"
        "Compression=lzma2\n"
        "SolidCompression=yes\n"
        "ArchitecturesInstallIn64BitMode=x64compatible\n"
        f"UninstallDisplayIcon={{app}}\\{stable_exe_name}\n"
        "DisableProgramGroupPage=yes\n"
        "CloseApplications=yes\n"
        "RestartApplications=no\n"
        # апдейт "поверх работающей" версии: если приложение сейчас запущено,
        # Setup сам закроет его перед заменой файлов (не молча падает на "файл
        # занят") - но не перезапускает автоматически, пользователь откроет
        # новую версию сам
        + changes_associations_line
        + "\n"
        "[Languages]\n"
        'Name: "russian"; MessagesFile: "compiler:Languages\\Russian.isl"\n'
        # захардкожено под текущего единственного потребителя (Barriator,
        # русскоязычный интерфейс) - при желании вынести под ещё один ключ
        # [tool.pyencase.installer].inno_languages, когда появится реальный
        # проект-потребитель с другой локалью
        "\n"
        "[InstallDelete]\n"
        'Type: filesandordirs; Name: "{app}"\n'
        # стереть ВЕСЬ старый каталог установки перед копированием новых файлов -
        # гарантирует, что после обновления не останется ни старых .dll/.pyd
        # предыдущей сборки, ни устаревших vendor-данных
        "\n"
        "[Tasks]\n"
        'Name: "desktopicon"; Description: "Создать значок на рабочем столе"; '
        'GroupDescription: "Дополнительные значки:"\n'
        "\n"
        "[Files]\n"
        f'Source: "{dist_dir}\\{versioned_exe_name}"; DestDir: "{{app}}"; '
        f'DestName: "{stable_exe_name}"; Flags: ignoreversion\n'
        f'Source: "{dist_dir}\\*"; DestDir: "{{app}}"; '
        f'Excludes: "{versioned_exe_name}"; Flags: recursesubdirs ignoreversion\n'
        + vendor_lines
        + "\n"
        "[Icons]\n"
        f'Name: "{{group}}\\{homename}"; Filename: "{{app}}\\{stable_exe_name}"\n'
        f'Name: "{{autodesktop}}\\{homename}"; Filename: "{{app}}\\{stable_exe_name}"; '
        "Tasks: desktopicon\n"
        + registry_section
    )


def _file_association_iss(installer_conf: dict, homename: str, stable_exe_name: str) -> tuple[str, str]:
    """(строка "ChangesAssociations=yes" для [Setup], секция [Registry]) - оба
    пустые, если [tool.pyencase.installer].file_extension не задан (см. её
    докстринг у _file_association_mime_type - тот же ключ, общий на обе
    платформы). ProgID - "Открыть с помощью" (OpenWithProgids), НЕ обработчик по
    умолчанию: ".db" (типичный пример) уже общее, занятое расширение - отбирать
    его у уже установленного обработчика (обычно СУБД-инструмента) не наше дело,
    просто добавляем это приложение в список выбора. HKA - "auto" root (HKLM при
    установке для всех пользователей, HKCU иначе) - тот же режим, что и у
    DefaultDirName={autopf} выше, чтобы ветка реестра совпадала с реальными
    правами установки"""

    file_extension = installer_conf.get("file_extension")
    if not file_extension:
        return "", ""

    file_type_name = installer_conf.get("file_type_name") or homename
    progid = homename.replace(" ", "") + file_extension.replace(".", "_")

    registry_section = (
        "\n[Registry]\n"
        f'Root: HKA; Subkey: "Software\\Classes\\{file_extension}\\OpenWithProgids"; '
        f'ValueType: string; ValueName: "{progid}"; ValueData: ""; Flags: uninsdeletevalue\n'
        f'Root: HKA; Subkey: "Software\\Classes\\{progid}"; ValueType: string; '
        f'ValueName: ""; ValueData: "{file_type_name}"; Flags: uninsdeletekey\n'
        f'Root: HKA; Subkey: "Software\\Classes\\{progid}\\DefaultIcon"; ValueType: string; '
        f'ValueName: ""; ValueData: "{{app}}\\{stable_exe_name},0"\n'
        f'Root: HKA; Subkey: "Software\\Classes\\{progid}\\shell\\open\\command"; ValueType: string; '
        f'ValueName: ""; ValueData: """{{app}}\\{stable_exe_name}"" ""%1"""\n'
    )

    return "ChangesAssociations=yes\n", registry_section


############ ======================== INSTALLER END ======================== ############

############ ======================== SUBMODULES START ======================== ############

_SPINNER_SHADES = " .:-=+*#%@"
"градиент яркости ASCII-заставки - от фона (пробел) до самого яркого символа"


class AsciiSpinner:
    """Анимированная ASCII-заставка (концентрические волны из центра, тот же
    приём, что у пиксельного Sonar в самом Barriator) - показывается на время
    долгой ТИХОЙ операции (без параллельного вывода в тот же терминал - иначе
    кадры будут наезжать на чужие строки). Размер - около четверти терминала.

        with AsciiSpinner("Качаем сабмодуль..."):
            do_slow_silent_thing()
    """

    def __init__(self, text: str = "", frame_delay: float = 0.08):
        self.text = text
        self.frame_delay = frame_delay
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

        cols, rows = shutil.get_terminal_size(fallback=(80, 24))
        self.width = max(12, cols // 4)
        self.height = max(6, rows // 4)

    def frame(self, phase: float) -> list[str]:
        "один кадр анимации - список строк длиной self.width, длина списка self.height"

        cx, cy = self.width / 2, self.height / 2
        max_dist = (cx**2 + cy**2) ** 0.5

        lines = []
        for y in range(self.height):
            row = []
            for x in range(self.width):
                # символ терминала выше, чем широкий - *0.55 по x, чтобы волны
                # выглядели круглыми, а не вытянутым эллипсом
                dist = (((x - cx) * 0.55) ** 2 + (y - cy) ** 2) ** 0.5
                wave = (math.sin((dist - phase) * 1.3) + 1) / 2
                fade = max(0.0, 1 - dist / max_dist)
                intensity = wave * fade
                shade_i = min(len(_SPINNER_SHADES) - 1, int(intensity * len(_SPINNER_SHADES)))
                row.append(_SPINNER_SHADES[shade_i])
            lines.append("".join(row))

        return lines

    def __enter__(self):
        self._thread = threading.Thread(target=self.__animate, daemon=True)
        self._thread.start()
        return self

    def __exit__(self, exc_type, exc, tb):
        self._stop.set()
        if self._thread is not None:
            self._thread.join()

        print(f"\033[{self.height + 1}A" + ("\033[K\n" * (self.height + 1)), end="")
        # стираем за собой все нарисованные строки

    def __animate(self):
        phase = 0.0

        print(shell.palette.ICyan + self.text)
        print("\n" * (self.height - 1), end="")

        while not self._stop.is_set():
            print(f"\033[{self.height}A", end="")
            for line in self.frame(phase):
                print("\033[K" + line)
            phase += 0.35
            time.sleep(self.frame_delay)

        print(shell.palette.NC, end="", flush=True)


@print_doc_and_result
def sync_submodules():
    """Обновить и докачать git-сабмодули проекта (.gitmodules) - если найден
    системный git, используем "git submodule update --init --recursive" (сам
    докачивает недостающее/недокачанное), иначе (git не установлен нигде в PATH) -
    то же самое через dulwich, чистый Python, внешнего git не требует (см.
    "pip install pyencase[nogit]")"""

    project_dir = Path(str(proj_conf.get("project_dir") or "."))

    if not (project_dir / ".gitmodules").exists():
        return True
        # нет сабмодулей у проекта - нечего синхронизировать

    if shutil.which("git"):
        return run_bash(f'git -C "{project_dir}" submodule update --init --recursive')

    return _sync_submodules_with_dulwich(project_dir)


def _sync_submodules_with_dulwich(project_dir: Path) -> bool:
    "то же самое, что sync_submodules, но без системного git - см. её докстринг"

    try:
        from dulwich import porcelain
    except ImportError:
        shell.print(
            "В проекте есть сабмодули, а git не найден в PATH - для скачивания без "
            'git нужен пакет dulwich: "pip install pyencase[nogit]" (или поставьте git)',
            shell.palette.BIRed,
            shell.fillers.warning,
        )
        return False

    with AsciiSpinner("Качаем сабмодули (dulwich, без системного git)..."):
        porcelain.submodule_update(str(project_dir), init=True, force=True, recursive=True)

    return True


############ ======================== SUBMODULES END ======================== ############

############ ======================== INVENV START ======================== ############


def upgrade():
    """освежить зависимости до НОВЕЙШИХ допустимых версий (uv lock --upgrade) и
    поставить их (uv sync --all-extras) - и сам pyencase, и хозяйский проект разом,
    см. _uv_sync/[tool.uv.workspace]. Для просто "поставить то, что уже
    зафиксировано в uv.lock" (без обновления версий) - см. _uv_sync(upgrade=False),
    им пользуются make/build/installer перед сборкой"""

    sync_submodules()

    shell.print("Обоновляем пакеты", shell.palette.Cyan, shell.fillers.caption)

    _uv_sync(upgrade=True)

    convert_ui()
    # ДО сборки, а не отдельным ручным шагом перед ней: забыли позвать convert_ui
    # перед make/build - и собранное приложение молча, без единой ошибки, получает
    # УСТАРЕВШИЕ или вовсе отсутствующие ui_*.py/resources_rc.py (это сгенерированные
    # артефакты, не под git - см. .gitignore) - просто кусок интерфейса (например
    # иконки из .qrc) тихо не работает как надо, и понять почему - не с первого раза

    shell.print("Обоновили пакеты", shell.palette.Cyan, shell.fillers.caption)

    # ======================== разобрались с окружением ========================


############ ======================== INVENV END ======================== ############

############ ======================== UI START ======================== ############


def do_switch_term(
    filename: str, search_term: str, switch_term: str, max_area: int = 50
):
    """Замена (всей) строки в файле
    меняет строку с search_term на switch_term"""

    with open(filename, "r", encoding="utf-8") as file:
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

    proj_conf = proj_conf_init()

    file_dict: str | dict[str, str] | None = proj_conf.get("convert_ui")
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

    src_path = str(Path(proj_conf.get("src_path", "")).absolute())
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


############ ======================== UI END ======================== ############
############ ======================== FLASHUPLD START ======================== ############


def flash_upload(src: Path, dest: Path):
    "скинуть на флешку"

    import shutil

    _ = shutil.copy(src.absolute(), (Path(dest / src.absolute().name)))


def my_flash_upload():
    "скинуть на мою флешку"
    flash_upload(
        Path(f"output/{proj_conf['homename']}_{proj_conf['version']}"),
        Path("/media/user/purple/"),
    )
    shell.print("Скинулось", shell.palette.BIYellow, shell.fillers.caption)


############ ======================== FLASHUPLD END ======================== ############
############ ======================== VSIX ======================== ############


def gen_url_vsix():
    "Генерация ссылки на загрузку расширения visualstudio"

    # Binary type           targetPlatform
    # Alpine Linux 64 bit   alpine-x64
    # Alpine Linux ARM64    alpine-arm64
    # Linux ARM32           linux-armhf
    # Linux ARM64           linux-arm64
    # Linux x64             linux-x64
    # Windows ARM           win32-arm64
    # Windows x64           win32-x64
    # macOS Apple Silicon   darwin-arm64
    # macOS Intel           darwin-x64

    unique_identifier = input(
        "Введите уникальный индефикатор расширения Н.: ms-python.vscode-pylance\n"
    )
    version = "2025.8.2"
    target_platform = None  #'universal'

    publisher, package = unique_identifier.split(".")
    url = (
        f"https://marketplace.visualstudio.com/_apis/public/gallery/publishers/{publisher}/vsextensions/{package}/{version}/vspackage"
        + (f"?targetPlatform={target_platform}" if target_platform else "")
    )
    print(url)


############ ======================== VSIX END ======================== ############
############ ======================== CODEFORM TOOLS START ======================== ############

# === НАСТРОЙКИ ===

# Бинарные расширения, которые точно не нужны в текстовом дампе
BINARY_EXTENSIONS = {
    # Изображения
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".bmp",
    ".svg",
    ".ico",
    ".webp",
    # Шрифты
    ".ttf",
    ".ttc",
    ".otf",
    ".woff",
    ".woff2",
    # Документы (бинарные)
    ".pdf",
    ".docx",
    ".xlsx",
    ".xls",
    ".ods",
    ".odt",
    ".pptx",
    # Прочие бинарники
    ".exe",
    ".dll",
    ".so",
    ".dylib",
    ".pyc",
    ".pyo",
    ".class",
    ".zip",
    ".tar",
    ".gz",
    ".7z",
    ".rar",
    ".drawio",  # хотя это XML, но обычно большой и не нужен
    ".old",  # бэкапы
}

# Папки, которые всегда исключаем (даже если нет в .gitignore)
ALWAYS_EXCLUDE_DIRS = {
    ".git",
    "__pycache__",
    ".venv",
    "venv",
    "env",
    "node_modules",
    ".mypy_cache",
    ".pytest_cache",
    "build",
    "dist",
    ".tox",
    "eggs",
    ".eggs",
}

# Выходной файл
OUTPUT_FILE = "project_dump.txt"

# Маркеры для формата дампа (используются и в pack, и в unpack)
_FILE_SEP = "=" * 80
_FILE_PREFIX = "FILE: "


# === ПАРСЕР .gitignore ===


def load_gitignore(root_path: Path) -> list:
    """Загружает паттерны из .gitignore"""
    patterns = []
    gitignore_path = root_path / ".gitignore"

    if not gitignore_path.exists():
        print(f"[!] .gitignore не найден в {root_path}")
        return patterns

    with open(gitignore_path, "r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            line = line.strip()
            # Пропускаем пустые строки и комментарии
            if not line or line.startswith("#"):
                continue
            patterns.append(line)

    print(f"[+] Загружено {len(patterns)} паттернов из .gitignore")
    return patterns


def is_ignored_by_gitignore(rel_path: Path, patterns: list) -> bool:
    """Проверяет, попадает ли путь под паттерны .gitignore"""

    import fnmatch

    path_str = str(rel_path)

    for pattern in patterns:
        # Убираем ведущий /
        pattern_clean = pattern.lstrip("/")

        # Если паттерн заканчивается на / — это директория
        if pattern_clean.endswith("/"):
            pattern_clean = pattern_clean.rstrip("/")
            # Проверяем, является ли любая часть пути этой директорией
            for part in rel_path.parts:
                if fnmatch.fnmatch(part, pattern_clean):
                    return True
            continue

        # Проверяем полное совпадение пути
        if fnmatch.fnmatch(path_str, pattern_clean):
            return True

        # Проверяем только имя файла
        if fnmatch.fnmatch(rel_path.name, pattern_clean):
            return True

        # Проверяем с ** (рекурсивный матч)
        if "**" in pattern_clean:
            regex = pattern_clean.replace("**/", "(.*/)?").replace("**", ".*")
            regex = regex.replace("*", "[^/]*")
            if re.match(f"^{regex}$", path_str):
                return True

    return False


# === ОСНОВНАЯ ЛОГИКА PACK ===


def is_binary_file(file_path: Path) -> bool:
    """Определяет, является ли файл бинарным (сначала по расширению, потом по содержимому)"""
    # По расширению — быстрая проверка, без чтения диска
    if file_path.suffix.lower() in BINARY_EXTENSIONS:
        return True
    # По содержимому (проверяем первые байты на нулевые)
    try:
        with open(file_path, "rb") as f:
            chunk = f.read(8192)
            if b"\x00" in chunk:
                return True
    except Exception:
        return True
    return False


def collect_files(root_path: Path, gitignore_patterns: list):
    """Собирает все текстовые файлы проекта"""
    files = []
    excluded_count = 0
    binary_count = 0

    for dirpath, dirnames, filenames in os.walk(root_path):
        dir_path = Path(dirpath)
        rel_dir = dir_path.relative_to(root_path)

        # Исключаем директории
        dirnames[:] = [
            d
            for d in dirnames
            if d not in ALWAYS_EXCLUDE_DIRS
            and not is_ignored_by_gitignore(rel_dir / d, gitignore_patterns)
        ]

        for filename in filenames:
            file_path = dir_path / filename
            rel_path = file_path.relative_to(root_path)

            # Пропускаем сам дамп
            if filename == OUTPUT_FILE:
                continue

            # Проверяем gitignore
            if is_ignored_by_gitignore(rel_path, gitignore_patterns):
                excluded_count += 1
                continue

            # Пропускаем бинарники
            if is_binary_file(file_path):
                binary_count += 1
                continue

            files.append((rel_path, file_path))

    print(f"[+] Найдено файлов: {len(files)}")
    print(f"[!] Исключено по .gitignore: {excluded_count}")
    print(f"[!] Пропущено бинарников: {binary_count}")

    return sorted(files, key=lambda x: x[0])


def generate_tree(files: list) -> str:
    """Генерирует красивое дерево из списка файлов"""
    # Строим вложенный словарь
    tree = {}
    for rel_path, _ in files:
        parts = rel_path.parts
        current = tree
        for part in parts:
            if part not in current:
                current[part] = {}
            current = current[part]

    lines = ["."]

    def render(node, prefix=""):
        items = sorted(node.items())
        for i, (name, subtree) in enumerate(items):
            is_last_item = i == len(items) - 1
            connector = "└── " if is_last_item else "├── "
            lines.append(f"{prefix}{connector}{name}")
            if subtree:
                extension = "    " if is_last_item else "│   "
                render(subtree, prefix + extension)

    render(tree)
    return "\n".join(lines)


def pack_code(root_path: Path, output_path: Path):
    """
    Упаковывает весь проект в один текстовый файл (project_dump.txt).
    Формат позволяет однозначно распаковать обратно через unpack_code().
    """
    print(f"[*] Упаковка проекта: {root_path}")

    # Загружаем .gitignore
    gitignore_patterns = load_gitignore(root_path)
    # Исключаем сам выходной файл
    try:
        gitignore_patterns.append(str(output_path.relative_to(root_path)))
    except ValueError:
        pass

    # Собираем файлы
    files = collect_files(root_path, gitignore_patterns)

    if not files:
        print("[!] Не найдено ни одного файла для упаковки")
        return

    # Генерируем tree
    tree_str = generate_tree(files)

    # Пишем дамп
    with open(output_path, "w", encoding="utf-8") as out:
        # Заголовок
        out.write(f"{_FILE_SEP}\n")
        out.write(f"ДАМП ПРОЕКТА: {root_path.name}\n")
        out.write(f"Дата: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
        out.write(f"Всего файлов: {len(files)}\n")
        out.write(f"{_FILE_SEP}\n\n")

        # Дерево
        out.write("=== СТРУКТУРА ПРОЕКТА ===\n")
        out.write(tree_str)
        out.write("\n\n")

        # Разделитель перед содержимым
        out.write(f"{_FILE_SEP}\n")
        out.write("=== СОДЕРЖИМОЕ ФАЙЛОВ ===\n")
        out.write(f"{_FILE_SEP}\n")

        # Содержимое файлов
        for rel_path, abs_path in files:
            out.write(f"\n{_FILE_SEP}\n")
            out.write(f"{_FILE_PREFIX}{rel_path}\n")
            out.write(f"{_FILE_SEP}\n")

            try:
                with open(abs_path, "r", encoding="utf-8", errors="replace") as f:
                    content = f.read()
                out.write(content)
                # Гарантируем что каждый файл заканчивается \n
                # чтобы следующий маркер FILE: был на новой строке
                if not content.endswith("\n"):
                    out.write("\n")
            except Exception as e:
                out.write(f"[ОШИБКА ЧТЕНИЯ: {e}]\n")

    # Размер выходного файла
    size_mb = output_path.stat().st_size / (1024 * 1024)
    print(f"\n[✓] Готово! Файл: {output_path}")
    print(f"[✓] Размер: {size_mb:.2f} MB")
    print(f"[✓] Файлов в дампе: {len(files)}")


# === ОСНОВНАЯ ЛОГИКА UNPACK ===


def unpack_code(dump_path: Path | str, dest_path: Path | str = "."):
    """
    Распаковывает project_dump.txt обратно в структуру папок и файлов.

    dump_path: путь к project_dump.txt
    dest_path: куда распаковывать (по умолчанию — текущая директория)

    Пример:
        unpack_code("project_dump.txt", "/tmp/restored_project")
    """
    dump_path = Path(dump_path)
    dest_path = Path(dest_path)

    print(f"[*] Распаковка: {dump_path} -> {dest_path}")

    if not dump_path.exists():
        print(f"[!] Файл не найден: {dump_path}")
        return

    with open(dump_path, "r", encoding="utf-8") as f:
        content = f.read()

    # Парсим блоки файлов по маркерам
    # Формат блока:
    #   \n========...========\n
    #   FILE: path/to/file\n
    #   ========...========\n
    #   <содержимое файла>
    sep_escaped = re.escape(_FILE_SEP)
    prefix_escaped = re.escape(_FILE_PREFIX)

    pattern = re.compile(
        rf"\n{sep_escaped}\n"  # верхний разделитель
        rf"{prefix_escaped}(.+?)\n"  # FILE: путь
        rf"{sep_escaped}\n"  # нижний разделитель
        rf"(.*?)"  # содержимое (лениво)
        rf"(?=\n{sep_escaped}\n{prefix_escaped}|\Z)",  # до следующего FILE: или конца
        re.DOTALL,
    )

    matches = pattern.findall(content)

    if not matches:
        print("[!] Не найдено ни одного файла в дампе (возможно, неверный формат)")
        return

    dest_path.mkdir(parents=True, exist_ok=True)

    created_files = 0
    created_dirs = set()
    errors = 0

    for rel_path_str, file_content in matches:
        rel_path = Path(rel_path_str.strip())

        # Защита от path traversal (../../etc/passwd)
        if ".." in rel_path.parts:
            print(f"[!] Пропущен подозрительный путь: {rel_path}")
            errors += 1
            continue

        abs_path = dest_path / rel_path

        # Создаём папки (кэшируем чтобы не дергать mkdir каждый раз)
        parent_dir = abs_path.parent
        if parent_dir not in created_dirs:
            parent_dir.mkdir(parents=True, exist_ok=True)
            created_dirs.add(parent_dir)

        # Убираем trailing newline, который pack_code добавлял для выравнивания маркеров
        if file_content.endswith("\n"):
            file_content = file_content[:-1]

        # Пишем файл
        try:
            with open(abs_path, "w", encoding="utf-8") as f:
                f.write(file_content)
            created_files += 1
        except Exception as e:
            print(f"[!] Ошибка записи {rel_path}: {e}")
            errors += 1

    print(f"\n[✓] Распаковано {created_files} файлов в {dest_path}")
    if errors:
        print(f"[!] Ошибок: {errors}")


############ ======================== CODEFORM TOOLS END ======================== ############
######################## ======================== инициализация инструментов END ======================== ########################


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


def _build_arg_parser() -> argparse.ArgumentParser:
    "argparse не трогает ANSI-коды внутри строк - раскрашенное описание почти бесплатно, без кастомного HelpFormatter"

    usage_note = (
        f"{shell.palette.BIWhite}pyencase [аргумент]\n"
        "  - если pyencase установлен через pip (pip install pyencase)\n"
        "python3 -m tools.pyencase [аргумент]\n"
        "  - если подключён сабмодулем внутри проекта (более общий случай)\n"
        "python ./tools/pyencase/__main__.py [аргумент]\n"
        f"  - более удобный (не везде получится){shell.palette.NC}"
    )

    parser = argparse.ArgumentParser(
        prog="pyencase",
        description=usage_note,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    subparsers = parser.add_subparsers(dest="command")
    deploy_parent = _deploy_confirm_parent()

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
        "make", parents=[deploy_parent],
        help="залпом: build + installer (готовый пакет за 1 команду)",
    )
    subparsers.add_parser(
        "build", aliases=["make_nuitka"], parents=[deploy_parent],
        help="только сборка проекта nuitka'й, без упаковки",
    )
    subparsers.add_parser(
        "make_nuitka_debug", help="сборка проекта nuitka'й для отладки в 1 файл"
    )
    subparsers.add_parser("make_pyinstaller", help="сборка проекта pyinstaller'ом")
    subparsers.add_parser(
        "make_pyinstaller_onefile", help="сборка проекта pyinstaller'ом в 1 файл"
    )
    subparsers.add_parser("convert_ui", help="конвертировать qt-шные .ui в .py файлы")
    subparsers.add_parser(
        "installer", parents=[deploy_parent],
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

    global proj_conf

    proj_conf = proj_conf_init()
    # Читаем toml с параметрами проекта (в стандартной библиотеке, ставить нечего)

    if proj_conf == {}:
        shell.print(
            "Не найден файл конфигурации проекта pyproject.toml ([project]/[tool.pyencase])",
            shell.palette.BIRed,
            shell.fillers.warning,
        )
        return 1

    force = True if getattr(args, "yes", False) else (False if getattr(args, "no", False) else None)
    "готовый ответ на deploy_package/deploy_dist_dir - см. _deploy_confirm_parent; None - спросить как обычно"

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
            # тормознуть между ними (проверить сборку до упаковки и т.п.)
            _uv_sync()
            set_mod_meta()
            if not pack_from_nuitka():
                # раньше шли в install_package() и при упавшей компиляции - тот
                # пытался упаковать частично собранный (или вовсе пустой) .dist,
                # падал своей отдельной непонятной ошибкой (Inno Setup "No files
                # found..."), а настоящая причина (сама Nuitka упала) терялась
                return 1
            return install_package(force=force)

        case "build" | "make_nuitka":
            # только компиляция - без упаковки в системный пакет (см. "make" выше
            # и "installer" ниже). make_nuitka - прежнее имя, оставлено синонимом.
            # Упаковки тут нет, поэтому "отправить" - сама папка сборки целиком
            # (см. deploy_dist_dir), а не готовый .deb/.exe
            _uv_sync()
            set_mod_meta()
            if not pack_from_nuitka():
                return 1
            deploy_dist_dir(force=force)
            return 0

        case "make_nuitka_debug":
            _uv_sync()
            set_mod_meta()
            return 0 if pack_from_nuitka(True) else 1

        case "make_pyinstaller":
            _uv_sync()
            set_mod_meta()
            pack_from_pyinstaller_dir()

        case "make_pyinstaller_onefile":
            _uv_sync()
            set_mod_meta()
            pack_from_pyinstaller_onefile()

        case "convert_ui":
            convert_ui()

        case "installer":
            return install_package(force=force)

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
        venv_python = _find_project_venv_python()
        if venv_python is not None:
            result = run([str(venv_python), str(Path(__file__).absolute()), *argv[1:]])
            return result.returncode

        uv_path = _ensure_uv_available()
        # --all-packages/--all-extras ОБЯЗАТЕЛЬНЫ уже на этом, самом первом sync'е
        # (не только в _uv_sync) - без них uv run по умолчанию ставит только
        # корневой проект (Barriator), пропуская зависимости pyencase (nuitka/
        # pyinstaller/qrcode) - проверено эмпирически, см. докстринг _uv_sync
        result = run(
            [uv_path, "run", "--all-packages", "--all-extras", "python",
             str(Path(__file__).absolute()), *argv[1:]]
        )
        return result.returncode

    return _dispatch(argv[1:])


def cli_entrypoint():
    "точка входа консольного скрипта pyencase (см. [project.scripts] в pyproject.toml) - main() ждёт argv руками, а не через параметры"

    sys.exit(main(sys.argv))


if __name__ == "__main__":
    cli_entrypoint()

######################## ======================== MAIN END ======================== ########################
