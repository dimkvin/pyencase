#!/bin/python3
"Делаем/ищем moscontrol, .venv и запускаем скрипт 1"

import os
import platform
from datetime import datetime
from pathlib import Path
from subprocess import CompletedProcess, run

__author__ = """
Дмитрий (@DimeLight)
mail: <dimkvin@ya.ru>
telegram: @DimeLight
"""

__version__ = "0.3D"


class shell:
    "строковые терминальные юниты"

    class palette:
        "палитра цветов терминала"

        # Regular Colors
        Black = "\033[0;30m"  # Black
        Red = "\033[0;31m"  # Red
        Green = "\033[0;32m"  # Green
        Yellow = "\033[0;33m"  # Yellow
        Blue = "\033[0;34m"  # Blue
        Purple = "\033[0;35m"  # Purple
        Cyan = "\033[0;36m"  # Cyan
        White = "\033[0;37m"  # White
        # Bold
        BBlack = "\033[1;30m"  # Black
        BRed = "\033[1;31m"  # Red
        BGreen = "\033[1;32m"  # Green
        BYellow = "\033[1;33m"  # Yellow
        BBlue = "\033[1;34m"  # Blue
        BPurple = "\033[1;35m"  # Purple
        BCyan = "\033[1;36m"  # Cyan
        BWhite = "\033[1;37m"  # White
        # Underline
        UBlack = "\033[4;30m"  # Black
        URed = "\033[4;31m"  # Red
        UGreen = "\033[4;32m"  # Green
        UYellow = "\033[4;33m"  # Yellow
        UBlue = "\033[4;34m"  # Blue
        UPurple = "\033[4;35m"  # Purple
        UCyan = "\033[4;36m"  # Cyan
        UWhite = "\033[4;37m"  # White
        # Background
        On_Black = "\033[40m"  # Black
        On_Red = "\033[41m"  # Red
        On_Green = "\033[42m"  # Green
        On_Yellow = "\033[43m"  # Yellow
        On_Blue = "\033[44m"  # Blue
        On_Purple = "\033[45m"  # Purple
        On_Cyan = "\033[46m"  # Cyan
        On_White = "\033[47m"  # White
        # High Intensity
        IBlack = "\033[0;90m"  # Black
        IRed = "\033[0;91m"  # Red
        IGreen = "\033[0;92m"  # Green
        IYellow = "\033[0;93m"  # Yellow
        IBlue = "\033[0;94m"  # Blue
        IPurple = "\033[0;95m"  # Purple
        ICyan = "\033[0;96m"  # Cyan
        IWhite = "\033[0;97m"  # White
        # Bold High Intensity
        BIBlack = "\033[1;90m"  # Black
        BIRed = "\033[1;91m"  # Red
        BIGreen = "\033[1;92m"  # Green
        BIYellow = "\033[1;93m"  # Yellow
        BIBlue = "\033[1;94m"  # Blue
        BIPurple = "\033[1;95m"  # Purple
        BICyan = "\033[1;96m"  # Cyan
        BIWhite = "\033[1;97m"  # White
        # High Intensity backgrounds
        On_IBlack = "\033[0;100m"  # Black
        On_IRed = "\033[0;101m"  # Red
        On_IGreen = "\033[0;102m"  # Green
        On_IYellow = "\033[0;103m"  # Yellow
        On_IBlue = "\033[0;104m"  # Blue
        On_IPurple = "\033[0;105m"  # Purple
        On_ICyan = "\033[0;106m"  # Cyan
        On_IWhite = "\033[0;107m"  # White
        NC = "\033[0m"  # No Color

    class fillers:
        "заполнители для терминала"

        caption = "\t======\t"
        warning = "\t!!!!!!\t"

    def print(text: str, color: str, fillers: str = ""):
        "Красивая печать в коммандной строке"
        for sto4ka in str(text).splitlines():
            print(
                f"{color}{datetime.now()}|{fillers}{sto4ka}{color}{fillers}{shell.palette.NC}"
            )


_print_doc_and_result_tabs = 0


def print_doc_and_result(func):
    """Декоратор, печатающий __doc__ и bool результат"""

    def print_doc_and_result_wrapper(*args, **kwargs):

        if func.__doc__ is not None:
            # если есть доки

            global _print_doc_and_result_tabs

            _print_doc_and_result_tabs += 1

            shell.print(
                "\t" * _print_doc_and_result_tabs + func.__doc__.splitlines()[0],
                shell.palette.IBlue,
            )
            # Печатаем docstring

        result = func(*args, **kwargs)

        match result:
            case bool():
                shell.print(
                    "\t" * _print_doc_and_result_tabs + f"Результат: {result}",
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
                    else None if result.returncode > 1 else shell.palette.BIRed
                )
                comm_colr = shell.palette.BIPurple
                txt_colr = shell.palette.IBlue

                shell.print(
                    "\t" * _print_doc_and_result_tabs
                    + f"Результат (код) {comm_colr}{command}{txt_colr} : {ret_code_color}{result.returncode}",
                    txt_colr,
                )

        _print_doc_and_result_tabs -= 1

        return result

    return print_doc_and_result_wrapper


@print_doc_and_result
def search_folder(folder_name, search_folder_name: Path):
    "Рекурсивный поиск папки..."

    for root, dirs, files in os.walk(search_folder_name):
        if folder_name in dirs:
            return Path(root + "/" + folder_name)

    return None


@print_doc_and_result
def run_bash(
    command: str | list[str], capture: bool = False
) -> None | CompletedProcess:
    """Запуск команды в терминале
    Аргументы:
      command: строка или список строк - bash-команда
      capture:
        True - захватывать вывод в CompletedProcess,
        Fasle (default) - вывод в терминал
    """

    if platform.system().lower() == 'linux':
        cmd_name = "/bin/bash"
    else:
        cmd_name = None

    if capture is False:
        capture = None

    return run(
        command,
        shell=True,
        executable=cmd_name,
        capture_output=capture,
        text=capture,
    )


@print_doc_and_result
def run_in_venv(
    command: str, venv_dir: Path = Path(".venv"), capture: bool = False
) -> None | CompletedProcess:
    """Запуск bash-команды в окружении
    Аргументы:
      command: строка или список строк - bash-команда
      venv_dir: путь к окружению
      capture:
        True - захватывать вывод в CompletedProcess,
        Fasle (default) - вывод в терминал
    """
    
    if platform.system().lower() == 'linux':
        source_name = f'source {str(Path(venv_dir).absolute() / "bin" / "activate")}'
    else:
        source_name = str(Path(venv_dir).absolute() / "Scripts" / "activate")

    return run_bash(
        f"{source_name} && {str(command)}",
        capture,
    )


@print_doc_and_result
def run_code_in_venv(
    script_str: str, venv_dir: Path | str = Path(".venv"), capture: bool = False
) -> None | CompletedProcess:
    "Запуск python-скрипта в окружении"
    """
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
def test_mod_exist(module_name: str, venv_dir: Path = None) -> bool:
    "Проверка наличия модуля..."

    imprt_code = f'"import {module_name};print(True)"'

    if venv_dir is None:
        is_exist = run_bash(f'python -c {imprt_code}',True)
    else:
        is_exist = run_code_in_venv(imprt_code, venv_dir, True)
    
    if is_exist.stderr is not None:
        shell.print(is_exist.stderr,shell.palette.BIRed,shell.fillers.warning)
        
    return is_exist.stdout.strip() == "True"


@print_doc_and_result
def sys_install_python3_mod(pkg_manager: str, mod_name: str, venv_dir: Path = None) -> bool:
    "Установка модуля python3 через системный пакетный менеджер, venv_dir для проверки"

    run_bash(
        f"sudo {pkg_manager} update && sudo {pkg_manager} install -y python3-{mod_name}"
    )
    # обновляем список пакетов и пускаем установку

    return test_mod_exist(mod_name, venv_dir)


@print_doc_and_result
def pip_install_mod(
    mod_name: str,
    venv_dir: Path = None,
) -> bool:
    "Установка/обновление модуля python"

    cmd = f"pip install --no-cache-dir -U {mod_name}"

    #print(shell.palette.BBlack)

    if venv_dir is None:

        run_bash(cmd)
        
    else:
        
        run_in_venv(cmd, venv_dir)

    #print(shell.palette.NC)

    return test_mod_exist(mod_name, venv_dir)


@print_doc_and_result
def install_mod(mod_name: str, venv_dir: Path = None) -> bool:
    "Устанавливается (пытается) модуль python3"

    if test_mod_exist(mod_name, venv_dir):

        shell.print(
            f"Модуль {mod_name} обнаружен",
            shell.palette.Yellow,
            shell.fillers.caption,
        )

        return True

    else:

        shell.print(
            f"Не получилось найти python модуль {mod_name}",
            shell.palette.On_Red,
            shell.fillers.warning,
        )

        if pip_install_mod(mod_name, venv_dir):
            # ставим в venv

            return True

        match platform.system():
            # импортируем mod

            case "windows":
                # тут ничё не сделать

                shell.print(
                    f"Можно попробовать установить python модуль {mod_name} ручками...",
                    shell.palette.BIRed,
                    shell.fillers.warning,
                )

                return False

            case "linux":
                # на линуксе можно установить

                # if os.getuid() == 0:
                #     # мы root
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

                    case "debian" | "ubuntu":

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

                # else:
                #     # мы не root!!!

                #     cl_print(
                #         """Нужно запустить от root`а\nили можно установить python модуль {mod_name} ручками...""",
                #         shell.palette.BIRed,
                #         shell.fillers.warning,
                #     )

                #     return False


def get_git_callbacks():
    "Получить гитовский callback"

    import pygit2 as git

    credentials = git.UserPass(
        "bb5cb805fbf9f294eec6b30b3ffdceb3400ee1d5", ""
    )  # Пароль не нужен, если используется токен
    callbacks_with_no_tls = git.RemoteCallbacks(credentials=credentials)
    callbacks_with_no_tls.certificate_check = lambda *_: True
    # Отключаем SSL (небезопасно!)

    return callbacks_with_no_tls


def download_proj_pygit(moscontrol_home: str):
    "Загрузка проекта с гита"

    import pygit2 as git

    # if git.discover_repository(moscontrol_home) is None:
    #     # если гит не нашёл репоз

    if git.clone_repository(
        "https://git.valcom.ru:3000/DimeLight/MOSControl.git",
        moscontrol_home,
        callbacks=get_git_callbacks(),
        depth=1,
    ):
        return True

    else:
        return False


class dummy:
    pass


@print_doc_and_result
def download_proj(
    script_self_name: str, moscontrol_home: Path, venv_dir: Path = Path(".venv")
):
    "Этап загрузки проекта"

    result = dummy()
    result.a: bool  # answer | ответ
    result.b: str  # because | почему

    if install_mod("pygit2", venv_dir):
        # установка модуля pygit2

        shell.print(
            "Сейчас будет качаться, оно не зависло, просто долго качает...",
            shell.palette.IGreen,
            shell.fillers.caption,
        )

        downl_result = (
            run_code_in_venv(
                rf"from {script_self_name.replace('/','.')} import download_proj_pygit; print(download_proj_pygit('{str(moscontrol_home)}'))",
                venv_dir,
                True,
            ).stdout.strip()
            == "True"
        )
        # запускаем код из строчки, вывод (.stdout) чистим от пробелов, сравниваем с True, сохраняем что получилось

        # cl_print(a.stderr + "\n" + a.stdout, shell.palette.BIRed, shell.fillers.warning)  # debug

        if downl_result:

            shell.print(
                "Оно наконец-то скачалось",
                shell.palette.Yellow,
                shell.fillers.caption,
            )

            result.a = True
            result.b = "оно, вообще-то, вроде как, скачалось"

            return result

        else:

            shell.print(
                "Самое время писать автору, скажите: токен valkom`а помер",
                shell.palette.BIRed,
                shell.fillers.warning,
            )

            result.a = False
            result.b = "токен valkom`а помер"

            return result

    else:
        # модуль pygit2 не установился

        result.a = False
        result.b = "модуль pygit2 не установился"

        return result


@print_doc_and_result
def create_venv(venv_folder: Path = Path(".venv")) -> int:
    """Создание .venv"""

    if venv_folder.exists():

        shell.print(".venv уже существует", shell.palette.Yellow, shell.fillers.caption)

        return True

    else:

        venv_folder.mkdir()
        # создаём

        if install_mod("venv"):

            import venv

            venv.create(venv_folder, with_pip=True, clear=True)

            return True

        else:

            return False


@print_doc_and_result
def pip_install_requiments(
    path_to_requirements: Path = Path("requirements.txt"),
    venv_dir: Path = Path(".venv"),
):
    "Установка/обновление всего из requirements.txt"

    # print(shell.palette.BBlack)

    run_in_venv(
        f"pip install --no-cache-dir -Ur {str(path_to_requirements.absolute())}",
        venv_dir,
    )

    # print(shell.palette.NC)


@print_doc_and_result
def rmdir_r(del_dir: Path):
    "Удаление папки со всем содержимым"
    # работоспособность под вопросом

    for root, dirs, files in del_dir.walk(False):

        for file in files:
            (root / file).unlink(True)
        for dir in dirs:
            (root / dir).rmdir()

    if del_dir.is_file():
        del_dir.unlink(True)
    elif del_dir.is_dir():
        del_dir.rmdir()


def main():

    # ======================== переменные (ENV так сказать) ========================

    moscontrol_home_name = "MOSControl"
    venv_name = ".venv"
    venv_dir = Path(venv_name)
    tmp_dir_name = "tmp"
    script_self_name = "tools/pytools/get_and_build.py"
    script_start_path = Path("tools/01_Обновить и собрать.py")

    shell.print(
        f"""Выполняется автоматическая установка и сборка проекта {moscontrol_home_name}\nЕсли что-то не так - пишите автору{__author__}""",
        shell.palette.BIWhite,
        shell.fillers.caption,
    )

    if tmp_dir := search_folder(tmp_dir_name, Path().absolute().parent):
        pass
    else:
        tmp_dir = Path(tmp_dir_name).absolute()

    temp_venv_dir = tmp_dir / venv_name
    # делаем путь к tmp venv

    # ======================== старт ========================

    if (
        moscontrol_home := search_folder(moscontrol_home_name, Path().absolute().parent)
    ) is None:
        # ======================== не скачано ========================

        shell.print(
            "Корня проекта рядом нет :( , поэтому создам его в этой папке",
            shell.palette.Green,
            shell.fillers.caption,
        )

        moscontrol_home = Path(moscontrol_home_name).absolute()
        # создаём путь (пока что несуществующий)

        tmp_dir.mkdir(0o777, True, True)
        # делаем временную папочку

        create_venv(temp_venv_dir)
        # создаём временный venv

        download_check = download_proj(script_self_name, moscontrol_home, temp_venv_dir)
        # загрузка проекта

        if download_check.a:
            # гит поставился и проект скачался

            shell.print(
                "Корень проекта теперь есть :)",
                shell.palette.Yellow,
                shell.fillers.caption,
            )
            # корень проекта теперь есть :)

            os.chdir(moscontrol_home)
            # перешли в корень проекта

            shell.print(
                f"Запускается скрипт {script_self_name} из проекта",
                shell.palette.On_IPurple,
                shell.fillers.caption,
            )

            run("./" + script_self_name + ".py")
            # ======================== передача процесса свежескаченному скрипту ========================
            #                     перешли из ветки "не скачано" в новую ветку "скачано"

            rmdir_r(Path(script_self_name))

        else:
            # гит не поставился или проект не скачался

            shell.print(
                f"Блинб блинский, дело труба, {download_check.b}\nПридётся качать ручками Н.:{shell.palette.BIPurple} git clone https://git.valcom.ru:3000/DimeLight/MOSControl.git",
                shell.palette.BIRed,
                shell.fillers.warning,
            )

            return
            # ======================== смерть, you loose ========================

    else:
        # ======================== скачано ========================

        moscontrol_home = moscontrol_home.absolute()

        shell.print(
            f"Папка проекта найдена: {moscontrol_home}",
            shell.palette.Yellow,
            shell.fillers.caption,
        )

        os.chdir(moscontrol_home)
        # перешли в корень проекта

        # ======================== разобрались с коренем проекта ========================

        if not venv_dir.exists():
            # если папки .venv не существует

            if (tmp_dir / venv_name).exists():
                # если создавали .venv
                (tmp_dir / venv_name).replace(venv_dir)
                # переезжаем

            else:
                # если не создавали .venv
                create_venv(venv_dir)
                # создаём venv

        # ======================== разобрались с существованием окружения ========================

        shell.print(
            "Обоновляем пакеты",
            shell.palette.Cyan,
            shell.fillers.caption,
        )

        pip_install_requiments(venv_dir=venv_dir)
        # обновили его, скачали что нужно

        shell.print(
            "Обоновили пакеты",
            shell.palette.Cyan,
            shell.fillers.caption,
        )

        # ======================== поставили всё ========================

        shell.print("Обоновляем код", shell.palette.Cyan, shell.fillers.caption)

        import pygit2 as git

        try:
            repos = git.Repository(moscontrol_home)
            shell.print(
                "Сейчас будет качаться", shell.palette.Green, shell.fillers.caption
            )
            repos.remotes["origin"].fetch(callbacks=get_git_callbacks())
            repos.merge(
                repos.lookup_reference("refs/remotes/origin/master").target,
                git.enums.MergeFavor.THEIRS,
            )
            # это git pull если что XD

        except Exception as e:

            shell.print(
                f"Что-то с репозиториями:\n{e}",
                shell.palette.BIRed,
                shell.fillers.warning,
            )

        else:

            shell.print("Обоновили код", shell.palette.Cyan, shell.fillers.caption)

        # ======================== разобрались с гитом ========================

        if tmp_dir.exists():
            # убираемся за собой
            try:
                rmdir_r(tmp_dir.rmdir)
            except Exception:
                tmp_dir.replace(moscontrol_home / tmp_dir_name)

        shell.print(
            f"Запускается скрипт {shell.palette.BIPurple}{script_start_path.absolute()}",
            shell.palette.BGreen,
            shell.fillers.caption,
        )

        run_in_venv(f'"{script_start_path.absolute()}"', venv_dir)


if __name__ == "__main__":
    main()
