#!/usr/bin/env python3
"""Набор частоиспользуеммых функций для инструментов (скриптов) разработки"""

__version__ = "0.1.1"
__author__ = "@dimkvin <dimkvin@ya.ru>"

## суповой набор
import importlib.util
import os
import platform
import re
import shutil
import sys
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

proj_conf: dict = {}
"""конфигурация текущего проекта из pyproject.toml - заполняется ОДИН раз, при
разборе команды (см. __main__._dispatch), и читается всеми модулями пакета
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
        # пустой не бывает, так что пустота и есть признак "надо читать".
        # РАНЬШЕ признаком было "имени proj_conf нет в globals() вовсе" -
        # держалось на том, что модуль объявлял его голой аннотацией без
        # значения; теперь у него честный пустой дефолт (см. его докстринг)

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
        "__last_buld_datetime__",
        f'__last_buld_datetime__ = "{datetime.now()}"',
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


def _output_dir() -> Path:
    "куда класть всё, что pyencase собирает - output_dir в [tool.pyencase] (по умолчанию 'output')"

    return Path(str(proj_conf.get("output_dir") or "output"))


def _dist_dir() -> Path:
    "Nuitka --standalone сложила сюда сборку (см. pack_from_nuitka) - <output_dir>/<имя_пакета>.dist"

    return _output_dir() / f"{proj_conf['modname']}.dist"
