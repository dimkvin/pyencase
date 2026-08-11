#!/usr/bin/env python3
"""Набор частоиспользуеммых функций для инструментов (скриптов) разработки"""

__version__ = "1.0.1"
__author__ = "@dimkvin <dimkvin@ya.ru>"

## суповой набор
import os
import platform
import re
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from subprocess import CompletedProcess, run


def is_linux() -> bool:
    "Это линукс?"
    return platform.system().lower() == "linux"


######################## ======================== инициализация инструментов ======================== ########################

proj_conf: dict


def proj_conf_init():
    """Инициализация конфигурации проекта
    хаваем параметры из ./.pyencase_conf.toml"""

    global proj_conf

    if globals().get("proj_conf", None) is None:
        # если proj_conf нет

        name_file = ".pyencase_conf.toml"

        if not (file_toml := Path(name_file).absolute()).exists():
            # если рядом нет то выше где-то
            if not (file_toml := Path(f"../{name_file}").absolute()).exists():
                # даже выше нету
                proj_conf = {}
                return proj_conf

        shell.print(
            f"Обнаружена конфигурация проекта: {file_toml}",
            shell.palette.Yellow,
            shell.fillers.caption,
        )

        import tomllib
        # в стандартной библиотеке с Python 3.11 - отдельный пакет не нужен

        with open(str(file_toml), "rb") as file:
            # грузим в proj (tomllib читает только байты, не текст)
            proj_conf = tomllib.load(file)

        if proj_conf is None:
            proj_conf = {}
        else:
            global __author__
            __author__ = str(proj_conf["__author__"])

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

    @staticmethod
    def print(text: str, color: str = "", fillers: str = ""):
        "Красивая печать в коммандной строке"
        for sto4ka in str(text).splitlines():
            print(
                f"{color}{datetime.now()}|{fillers}{sto4ka}{color}{fillers}{shell.palette.NC}"
            )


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


@print_doc_and_result
def run_in_venv(
    command: str, venv_dir: Path | str | None = None, capture: bool = False
) -> CompletedProcess[str]:
    """Запуск bash-команды в окружении
    Аргументы:
    command: строка или список строк - bash-команда
    venv_dir: путь к окружению
    capture:
        True - захватывать вывод в CompletedProcess,
        Fasle (default) - вывод в терминал
    """

    if venv_dir is None:
        venv_dir = ".venv"

    if is_linux():
        source_name = (
            f"source {str(Path(venv_dir).absolute() / 'bin' / 'activate')} && "
        )
    else:
        # source_name = str(Path(venv_dir).absolute() / "Scripts" / "activate")
        source_name = ""

    return run_bash(
        f"{source_name}{str(command)}",
        capture,
    )


@print_doc_and_result
def run_code_in_venv(
    script_str: str, venv_dir: Path | str = Path(".venv"), capture: bool = False
) -> CompletedProcess[str]:
    """Запуск строкового python-скрипта в окружении
    Аргументы:
    script_str: строка - python-код
    venv_dir: путь к окружению
    capture:
        True - захватывать вывод в CompletedProcess,
        Fasle (default) - вывод в терминал
    """

    return run_in_venv(
        f"python -c {script_str}",
        venv_dir,
        capture,
    )


@print_doc_and_result
def test_mod_exist(module_name: str, venv_dir: Path | None = None) -> bool | None:
    "Проверка наличия модуля..."

    if module_name == "pyyaml":
        module_name = "yaml"

    imprt_code = f'"import {module_name};print(True)"'

    if venv_dir is None or not is_linux():
        is_exist: CompletedProcess[str] | None = run_bash(
            f"python -c {imprt_code}", True
        )
    else:
        is_exist = run_code_in_venv(imprt_code, venv_dir, True)

    if is_exist is None:
        return None
    else:
        if is_exist.stderr != "":
            shell.print(is_exist.stderr, shell.palette.BIRed, shell.fillers.warning)

        return is_exist.stdout.strip() == "True"


@print_doc_and_result
def sys_install_python3_mod(
    pkg_manager: str, mod_name: str, venv_dir: Path | None = None
) -> bool | None:
    "Установка модуля python3 через системный пакетный менеджер, venv_dir для проверки"

    run_bash(
        f"sudo {pkg_manager} update && sudo {pkg_manager} install -y python3-{mod_name}"
    )
    # обновляем список пакетов и пускаем установку

    return test_mod_exist(mod_name, venv_dir)


@print_doc_and_result
def pip_install_mod(
    mod_name: str,
    venv_dir: Path | None = None,
) -> bool | None:
    "Установка/обновление модуля python"

    cmd = f"pip install --no-cache-dir -U {mod_name}"

    # print(shell.palette.BBlack)

    if venv_dir is None or not is_linux():
        run_bash(cmd)

    else:
        run_in_venv(cmd, venv_dir)

    # print(shell.palette.NC)

    result = test_mod_exist(mod_name, venv_dir)

    if not result:
        shell.print(
            f"""Что-то предовратило установку {mod_name} в окружение...\n{
                f"Следует активировать окружение {venv_dir} и попробовать установить самостоятельно:\n\t\tpip install {mod_name}"
                if is_linux()
                else f"Следует попробовать установить самостоятельно, через терминал:\n\t\tpip install {mod_name}"
            }""",
            shell.palette.BIRed,
            shell.fillers.warning,
        )

    return result


@print_doc_and_result
def ensure_mod(
    mod_name: str, venv_dir: Path | None = None, foolhardy: bool = None
) -> bool:
    "Устанавливается (пытается) модуль python3"

    if test_mod_exist(mod_name, venv_dir):
        # модуль есть

        shell.print(
            f"Модуль {mod_name} обнаружен",
            shell.palette.Yellow,
            shell.fillers.caption,
        )

        return True

    else:
        shell.print(
            f"Не получилось найти python модуль {mod_name}",
            shell.palette.On_IPurple,
            shell.fillers.warning,
        )

        if pip_install_mod(mod_name, venv_dir):
            # ставим в venv

            return True

        elif foolhardy and is_linux():
            # импортируем mod
            # на линуксе можно установить
            # НОНЕНУЖНО!

            match platform.freedesktop_os_release()["ID"]:
                case "redos":
                    if sys_install_python3_mod(
                        "dnf",
                        mod_name,
                        venv_dir,
                    ):
                        # ставим в систему

                        return True

                    else:
                        shell.print(
                            f"""\nНе получилось установить python модуль {mod_name}\nМожно попробовать ручками в терминале:{shell.palette.BIPurple}sudo dnf install python3-{mod_name}""",
                            shell.palette.BIRed,
                            shell.fillers.warning,
                        )

                        return False

                case "debian" | "ubuntu" | _:
                    if sys_install_python3_mod("apt-get", mod_name, venv_dir):
                        # ставим в систему

                        return True

                    else:
                        shell.print(
                            f"""\nНе получилось установить python модуль {mod_name}\nМожно попробовать ручками в терминале:{shell.palette.BIPurple}sudo apt install python3-{mod_name}""",
                            shell.palette.BIRed,
                            shell.fillers.warning,
                        )

                        return False
        else:
            # тут ничё не сделать

            return False


@print_doc_and_result
def ensure_venv(venv_folder: Path = Path(".venv")) -> bool:
    """Создание venv"""

    if not is_linux():
        # на винде будем использовать системное окружение
        return True

    if venv_folder.exists():
        shell.print("venv уже существует", shell.palette.Yellow, shell.fillers.caption)

        return True

    else:
        venv_folder.mkdir(parents=True)
        # создаём

        if ensure_mod("venv"):
            import venv

            venv.create(venv_folder, with_pip=True, clear=True)

            return True

        else:
            return False


def get_git_callbacks(token):
    "Получить гитовский callback"

    import pygit2 as git

    credentials = git.UserPass(token, token)  # Пароль не нужен, если используется токен
    callbacks_with_no_tls = git.RemoteCallbacks(credentials=credentials)
    callbacks_with_no_tls.certificate_check = lambda *_: True
    # Отключаем SSL (небезопасно!)

    return callbacks_with_no_tls


@print_doc_and_result
def pip_install_requiments(
    path_to_requirements: Path = Path("requirements.txt"),
    venv_dir: Path = Path(".venv"),
):
    "Установка/обновление всего из requirements.txt"

    print(shell.palette.BBlack)

    run_in_venv(
        f"python -m pip install --no-cache-dir -Ur {str(path_to_requirements.absolute())}",
        venv_dir,
    )

    print(shell.palette.NC)


@print_doc_and_result
def pip_install_pyproject(
    path_to_pyproject: Path = Path("pyproject.toml"),
    venv_dir: Path = Path(".venv"),
):
    """Установка/обновление всего из pyproject.toml - [project.dependencies] +
    все группы [project.optional-dependencies] (у нас пока только "dev").
    Пришло на смену requirements.txt/requirements-dev.txt - формат, который
    понимают и pip (напрямую как список пакетов), и uv."""

    import tomllib

    with open(str(path_to_pyproject.absolute()), "rb") as file:
        pyproject = tomllib.load(file)

    project = pyproject.get("project", {})

    deps: list[str] = list(project.get("dependencies", []))
    for extra_deps in project.get("optional-dependencies", {}).values():
        deps.extend(extra_deps)

    if not deps:
        return

    print(shell.palette.BBlack)

    run_in_venv(
        f"python -m pip install --no-cache-dir -U {' '.join(deps)}",
        venv_dir,
    )

    print(shell.palette.NC)


@print_doc_and_result
def rmdir_r(del_dir: Path):
    "Удаление папки со всем содержимым"
    # работоспособность под вопросом

    for root, dirs, files in del_dir.walk(False):
        for dir in dirs:
            rmdir_r(Path(root / dir))
        for file in files:
            (root / file).unlink(True)

    if del_dir.is_file():
        del_dir.unlink(True)
    elif del_dir.is_dir():
        del_dir.rmdir()


def parent_dir_search(dir: Path, parent_name: str):
    "поиск директории по имени в родительских каталогах"

    parent_path = None

    for parent in dir.absolute().parents:
        if parent.name == parent_name:
            parent_path = parent

    return parent_path  # next(dir.parent.rglob(parent_name), None)


def print_author_info(author_info: str | None = None, author_src: str | None = None):
    "Напечатать всё контактики"

    proj_conf = proj_conf_init()

    if author_src is None:
        author_src = str(proj_conf["author_src"])
    if author_info is None:
        author_info = str(proj_conf["__author__"])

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


@print_doc_and_result
def run_proc_unitools(proc_name: str, *args, capture: bool = False, **kwargs):
    """Запуск процедуры из unitools в ../.venv
    Здесь буду считать что уже есть .venv и мы во внутренней папке."""

    proj_conf = proj_conf_init()

    for i in range(3):
        # ладно 3 раза повторим, т.е. до 3-х папок вглубь
        if Path().absolute().name != proj_conf["homename"]:
            # если мы не прям в коре по скрипту запустили, то идём выше
            os.chdir("..")

    args_str = ""
    "строка аргументов"

    for i in args[1:]:
        if type(i) is str:
            # если аргумент - строка
            i = f'"{i}"'
            # то нужно обволакивать

        args_str += f"{i},"

    for name, i in kwargs.items():
        if type(i) is str:
            # если аргумент - строка
            i = f'"{i}"'
            # то нужно обволакивать

        args_str += f"{name}={i},"

    args_str = args_str.removesuffix(",")

    my_modname = dir_to_modname(
        __file__
    )  # заменить на sys.argv[0] при сворачивании в 1 прогу

    _ = run_code_in_venv(
        f'"from {my_modname} import print_author_info; print_author_info()"'
    )

    func_stdout = run_code_in_venv(
        f'"from {my_modname} import {proc_name}; print({proc_name}({args_str}))"',
        capture=capture,
    ).stdout

    if capture:
        return func_stdout


def fix_windows_env():
    """Автоматическое добавление путей Python Scripts и PySide6 в PATH для Windows"""

    import site

    # Список возможных папок, где pip оставляет исполняемые .exe файлы
    candidate_paths = [
        Path(sys.executable).parent,  # Если используется venv или Portable Python
        Path(sys.executable).parent / "Scripts",  # Стандартная папка Scripts
        Path(site.getuserbase())
        / "Scripts",  # Пользовательская папка (AppData/Local/Python/.../Scripts)
    ]

    current_paths = os.environ.get("PATH", "").split(os.path.pathsep)
    updated = False

    for p in candidate_paths:
        if p.exists():
            p_str = str(p.absolute())
            if p_str not in current_paths:
                current_paths.insert(0, p_str)
                updated = True

    if updated:
        os.environ["PATH"] = os.path.pathsep.join(current_paths)

    # Добавляем DLL PySide6 (если нужно)
    pyside_dir = Path(sys.executable).parent / "Lib" / "site-packages" / "PySide6"
    if pyside_dir.exists():  # and hasattr(os, "add_dll_directory"):
        try:
            os.add_dll_directory(str(pyside_dir))
        except Exception:
            pass
    # 1 # стандартный "воркэраунд" (обходной путь), который заставляет
    # Windows и Python увидеть скрытые внутри пакета файлы Qt
    # и успешно их подгрузить.


############ ======================== COMPILE START ======================== ############


def pack_from_pyinstaller_onefile():
    """Упаковка в exe
    вызов настроенного pyinstaller`а"""

    proj_conf = proj_conf_init()

    if proj_conf["convert_ui"] is not None:
        convert_ui()
        # обновляем ui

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

    if proj_conf["convert_ui"] is not None:
        convert_ui()
        # обновляем ui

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


def nuitka_interpret_and_compile(path_to_py: Path | str, *args: str):
    "Интерпретация и компиляция Nuitka`ой"

    command = ["python", "-m", "nuitka", *args, str(path_to_py)]

    if run(command).returncode == 0:
        shell.print("Собралось", shell.palette.BIYellow, shell.fillers.caption)


def pack_from_nuitka(debug=False):
    "Интерпретировать и скомпилировать Nuitka`ой с моими аргументами"

    if proj_conf["convert_ui"] is not None:
        convert_ui()
        # обновляем ui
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
        "--output-dir=output",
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

    import multiprocessing

    compile_args = [
        "--follow-imports",
        "--python-flag=-O",
        "--assume-yes-for-downloads",
        f"--output-filename={proj_conf['homename']}_{proj_conf['version']}."
        + ("bin" if is_linux() else "exe"),
        "--output-dir=output",
        f"--windows-icon-from-ico={proj_conf['icon']}",
        f"--linux-icon={proj_conf['icon']}",
        # "--company-name=VALCOM",
        f"--product-name={str(proj_conf['modname']).rsplit(' ')[0]}",
        # f"--copyright={© 2024 МояКомпания}"
        "--enable-plugins=pyside6",
        "--lto=yes",
        # Лучшая оптимизация
        f"--jobs={multiprocessing.cpu_count()}",
        # Ускоряем сборку (подставь число ядер)
        ## Оптимизация размера
        "--noinclude-default-mode=error",
        "--noinclude-pytest-mode=nofollow",
        "--noinclude-setuptools-mode=nofollow",
        "--noinclude-unittest-mode=nofollow",
    ]

    for module_name in proj_conf.get("nofollow_import_to") or []:
        # тяжёлые/неиспользуемые в рантайме зависимости - см. коммент к ключу
        # nofollow_import_to в .pyencase_conf.toml (например openpyxl - MSVC
        # давится компиляцией сгенерированного openpyxl.chart.axis.c, "out of
        # heap space in pass 2", а сам пакет нигде реально не используется)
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
        compile_args.extend(
            [
                f"--product-version={str(proj_conf['version']).rsplit(' ')[0]}",
                "--standalone",
                "--windows-console-mode=disable",
                "--deployment",
            ]
        )

    nuitka_interpret_and_compile(
        Path(f"{proj_conf['src_path']}/{proj_conf['modname']}"), *compile_args
    )


############ ======================== COMPILE END ======================== ############

############ ======================== INVENV START ======================== ############


def upgrade():
    "освежить/установить зависимости, подготовится"

    shell.print("Обоновляем пакеты", shell.palette.Cyan, shell.fillers.caption)

    # псевдо опасная операция, обновляем пакеты
    pip_install_requiments(
        a := next(Path(__file__).absolute().parent.rglob("requirements.txt")).absolute()
    )
    print(f"найденый req = {a}")
    # мои реки (requirements.txt самого pyencase - отдельный git-сабмодуль, не трогаем)
    pip_install_pyproject()
    # проекта реки (pyproject.toml - dependencies + все optional-dependencies)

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


def dir_to_modname(moddir: str | Path) -> str:
    "Превратить путь к модулю в питоновский импорт"

    p = Path().absolute()

    try:
        moddir: str = str(Path(moddir).absolute().relative_to(p))
        # делаем путь относительным к нам
    except ValueError:
        shell.print(
            f"Тут, оказывается папочка неудобно расположена\nНадо чтобы {moddir} лежал где-то в {p}",
            shell.palette.BIRed,
            shell.fillers.warning,
        )
        return None  # pyright: ignore[reportReturnType]

    # отрываем .py и заменяем все / и \ на точки
    return (moddir[: moddir.rindex(".")]).replace("/", ".").replace("\\", ".")


def pyside6_rcc(
    qrc: Path,
    rc_py: Path,
):
    """Запуск pyside6-rcc

    qrc - входной .qrc файл
    rc_py - выходной .py файл
    """

    command = [
        "pyside6-rcc",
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
        "pyside6-uic",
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

    file_dict: str | dict[str, str] = proj_conf["convert_ui"]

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
    "Команда для запуска designer"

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
    run_bash("pyside6-designer")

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
def main(args: list[str]):
    # ======================== переменные (ENV так сказать) ========================

    self = Path(__file__).absolute()
    pseudo_home = Path()

    ## venv надо?
    if is_linux():
        # если это линукс
        venv_name = ".venv"
        if (venv_dir := next(pseudo_home.rglob(venv_name), None)) is None:
            # если не нашли папку .venv
            venv_dir = pseudo_home / venv_name
    else:
        # винда без виенва будет
        venv_dir = None
        args.insert(1, "invenv")

        # 1 #
        fix_windows_env()
        # если проклятая винда - то чинимся сразу

    if args[1] != "invenv":
        # если не в окружении <===
        _ = ensure_venv(venv_dir)
        # Сразу создаём окружение
        return run_in_venv(f"python {self} invenv {' '.join(args[1:])}", venv_dir)
        # пускаем себя

    _ = ensure_mod("pyyaml", venv_dir)
    # ставим читалку

    global proj_conf

    proj_conf = proj_conf_init()
    # Читаем toml с параметрами проекта

    if proj_conf == {}:
        shell.print(
            "Не найден файл конфигурации проекта .pyencase_conf.toml",
            shell.palette.BIRed,
            shell.fillers.warning,
        )

        return 1

    __author__ = proj_conf["__author__"]

    home_dir = parent_dir_search(self, proj_conf["homename"])

    if len(args) < 3:
        # если не дали аргументы
        args.append("make_full")

    # ======================== старт ========================

    match args[2]:
        # берём аргумент командной строки

        case "upgrade":
            upgrade()

        case "make" | "make_nuitka":
            upgrade()
            set_mod_meta()
            pack_from_nuitka()

        case "make_nuitka_debug":
            upgrade()
            set_mod_meta()
            pack_from_nuitka(True)

        case "make_pyinstaller":
            upgrade()
            set_mod_meta()
            pack_from_pyinstaller_dir()

        case "make_pyinstaller_onefile":
            upgrade()
            set_mod_meta()
            pack_from_pyinstaller_onefile()

        case "convert_ui":
            convert_ui()

        case "designer":
            run_designer()
            convert_ui()

        case "make_full":
            # сделали venv / нашли

            shell.print(
                f"""Выполняется автоматическая загрузка исходников и сборка проекта {proj_conf["modname"]}\nЕсли что-то не так - пишите автору:\n{__author__}""",
                shell.palette.BIWhite,
                shell.fillers.caption,
            )

            if home_dir:
                # ======================== скачано ========================

                shell.print(
                    f"Папка проекта найдена: {home_dir}",
                    shell.palette.Yellow,
                    shell.fillers.caption,
                )

                os.chdir(home_dir)

                # если гит нашёл репоз!

                pip_install_requiments(
                    next(
                        Path(__file__).absolute().parent.rglob("requirements.txt")
                    ).absolute()
                )

                # перешли в корень проекта

                if is_linux():
                    import pygit2 as git

                    repos = git.Repository(Path("."))

                    shell.print(
                        "Обновляем код", shell.palette.Cyan, shell.fillers.caption
                    )

                    try:
                        shell.print(
                            "Сейчас будет качаться",
                            shell.palette.Green,
                            shell.fillers.caption,
                        )

                        _ = repos.remotes["origin"].fetch(
                            callbacks=get_git_callbacks(proj_conf["git_token"])
                        )

                        remote = repos.remotes["origin"]
                        remote.fetch(
                            callbacks=get_git_callbacks(proj_conf["git_token"])
                        )

                        # remote ref
                        remote_ref = repos.lookup_reference(
                            "refs/remotes/origin/master"
                        )
                        commit = repos.get(remote_ref.target)

                        # если локальной ветки master нет — создаём
                        try:
                            local_ref = repos.lookup_reference("refs/heads/master")
                        except KeyError:
                            local_ref = repos.create_branch("master", commit)

                        # переключаемся на master
                        repos.checkout(local_ref)
                        repos.set_head(local_ref.name)

                        # жёстко синкаемся с origin/master
                        repos.reset(commit.id, git.enums.ResetMode.HARD)
                        repos.submodules.update(
                            init=True,
                            callbacks=get_git_callbacks(proj_conf["git_token"]),
                            depth=1,
                        )
                    except Exception as e:
                        shell.print(
                            f"Что-то с репозиториями:\n{e}",
                            shell.palette.BIRed,
                            shell.fillers.warning,
                        )

                    else:
                        shell.print(
                            "Обоновили код",
                            shell.palette.Cyan,
                            shell.fillers.caption,
                        )

                # ======================== Переместились в корень проекта ========================

            else:
                # ======================== не скачано ========================

                shell.print(
                    "Корня проекта рядом нет :( , поэтому создам его в этой папке",
                    shell.palette.Green,
                    shell.fillers.caption,
                )

                return run_in_venv(f"python {self} download", venv_dir)
                # пуск download: загружаем проект

            # ======================== разобрались с существованием окружения ========================
            # дальше 01

            return run_in_venv(f"python {self} invenv make", venv_dir)
            # пуск 01

        case "download":
            # ======================== загрузка проекта с гита ========================

            if ensure_mod("pygit2", Path(".venv")):
                # установка модуля pygit2
                import pygit2 as git

                if home_dir is None:
                    # если её не существует то надо создать
                    home_dir = Path(proj_conf["home_dir"])

                if git.discover_repository(home_dir) is None:
                    # если гит не нашёл репоз

                    if home_dir.exists():
                        # делитим папку
                        rmdir_r(home_dir)

                    shell.print(
                        "Сейчас будет качаться, оно не зависло, просто долго качает...",
                        shell.palette.IGreen,
                        shell.fillers.caption,
                    )

                    git.clone_repository(
                        proj_conf["git_url"],
                        str(home_dir),
                        callbacks=get_git_callbacks(proj_conf["git_token"]),
                        depth=1,
                    ).submodules.update(
                        init=True,
                        callbacks=get_git_callbacks(proj_conf["git_token"]),
                        depth=1,
                    )

                    shell.print(
                        "Оно наконец-то скачалось",
                        shell.palette.Yellow,
                        shell.fillers.caption,
                    )

                    shell.print(
                        "Корень проекта теперь есть :)",
                        shell.palette.Yellow,
                        shell.fillers.caption,
                    )
                    # корень проекта теперь есть :)

                    # rmdir_r(venv_dir)
                    # почистили .venv # UPD сами почистят

                    os.chdir(home_dir)
                    # перешли в корень проекта

                    return run_bash(
                        f"python {next(Path().rglob('pyencase.py'), self)}",
                    )
                    # перезапуск в новом окружении

                    # ======================== поставили всё ========================

                # else:
                # # если гит нашёл репоз

                # os.chdir(repos)
                # # перешли в корень проекта

                # repos = git.Repository(Path('.'))

                # shell.print(
                #     "Обоновляем код", shell.palette.Cyan, shell.fillers.caption
                # )

                # try:

                #     shell.print(
                #         "Сейчас будет качаться",
                #         shell.palette.Green,
                #         shell.fillers.caption,
                #     )

                #     _ = repos.remotes["origin"].fetch(callbacks=get_git_callbacks())

                #     repos.merge(
                #         repos.lookup_reference(
                #             "refs/remotes/origin/master"
                #         ).target,
                #         git.enums.MergeFavor.THEIRS,
                #     )
                #     # это git pull если что XD

                # except Exception as e:

                #     shell.print(
                #         f"Что-то с репозиториями:\n{e}",
                #         shell.palette.BIRed,
                #         shell.fillers.warning,
                #     )

                # else:

                #     shell.print(
                #         "Обоновили код",
                #         shell.palette.Cyan,
                #         shell.fillers.caption,
                #     )

                # ======================== разобрались с гитом ========================

            else:
                # гит не поставился  проект не скачался

                shell.print(
                    f"Блинб блинский, дело труба\nПридётся качать ручками\n Н.:{shell.palette.BIPurple} git clone {proj_conf['git_url']}",
                    shell.palette.BIRed,
                    shell.fillers.warning,
                )

                return
                # ======================== смерть, you loose ========================

        case "pack_code":
            pack_code(
                Path(args[3]) if len(args) > 3 else Path(),
                Path(args[4]) if len(args) > 4 else Path(OUTPUT_FILE),
            )

        case "unpack_code":
            # unpack_code("project_dump.txt")
            unpack_code(
                Path(args[3]) if len(args) > 3 else Path(OUTPUT_FILE),
                Path(args[4]) if len(args) > 4 else Path(),
            )

        case "help" | "HELP" | "НЕГР" | _:
            shell.print(
                "Использование:\npython3 -m tools.pyencase [аргумент]\t\n\t- более общий случай\t\t\npython ./tools/pyencase/__main__.py [аргумент]\n\t- более удобный (не везде получится)"
                "\nВозможные аргументы:\n"
                "upgrade - обновление пакетов из всех найденых в репозитории\t\n"
                "\t\t(и подрепозиториях) requirements`ов\t\t\n"
                "make / make_nuitka - сборка проекта nuitka`й\t\t\t\n"
                "make_nuitka_debug - сборка проекта nuitka`й для отладки в 1 файл\n"
                "make_pyinstaller - сборка проекта pyinstaller`ом\t\t\n"
                "make_pyinstaller_onefile - сборка проекта pyinstaller`ом в 1 файл\n"
                "convert_ui - конвертировать qt-шные .ui в .py файлы\t\t\n"
                "designer - запустить редактор qt-шных .ui файлов\t\t\n"
                "make_full - полная сборка проекта с докачиванием\t\t\n"
                "\t\tактуальной версии проекта // сыроватое\t\t\n"
                "download - скачать проект по конфигурации\t\t\t\n"
                "pack_code - упаковать весь код в 1 файл для удобной пересылки\t\n"
                "unpack_code - распаковать весь код из 1 файла\t\t\t\n"
                "help - вывод этой справки\t\t\t\t\t\n",
                shell.palette.BIWhite,
                shell.fillers.caption,
            )


if __name__ == "__main__":
    main(sys.argv)

######################## ======================== MAIN END ======================== ########################
