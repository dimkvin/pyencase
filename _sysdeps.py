"""
Системные (не Python) зависимости сборки: компилятор, patchelf, заголовки Python,
dpkg-deb, git... - чем их ставить в ЭТОМ дистрибутиве и как предложить поставить
(offer_install). Python-зависимости (uv, venv, PySide6, Nuitka) сюда не относятся -
их pyencase ставит сам, без sudo, см. _env.

Как и _console/_diag - только синтаксис, понятный Python 3.8.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from typing import Dict, List, Optional

from ._console import run_tee, shell
from ._diag import HealFailed, classify, last_lines


def read_os_release() -> Dict[str, str]:
    "поля /etc/os-release (ID, ID_LIKE, PRETTY_NAME...) - пустой словарь, если файла нет (не Linux)"

    result = {}

    for path in ("/etc/os-release", "/usr/lib/os-release"):
        try:
            with open(path, "r", encoding="utf-8") as file:
                lines = file.read().splitlines()
        except OSError:
            continue

        for line in lines:
            key, separator, value = line.partition("=")
            if separator and key.strip():
                result[key.strip()] = value.strip().strip('"').strip("'")

        break

    return result


_MANAGER_BY_FAMILY = (
    ("apt", ("debian", "ubuntu", "linuxmint", "raspbian", "pop", "kali", "astra")),
    ("dnf", ("fedora", "rhel", "centos", "rocky", "almalinux", "ol", "amzn")),
    ("pacman", ("arch", "manjaro", "endeavouros")),
    ("zypper", ("opensuse", "suse", "sles")),
    ("apk", ("alpine",)),
)


def package_manager() -> Optional[str]:
    """каким менеджером пакетов ставить системные пакеты: по ID/ID_LIKE из
    os-release, а если дистрибутив незнакомый - по тому, какой менеджер вообще
    есть в PATH. None - не Linux или менеджер не определился"""

    if sys.platform != "linux":
        return None

    release = read_os_release()
    families = [release.get("ID", "").lower()] + release.get("ID_LIKE", "").lower().split()

    for manager, names in _MANAGER_BY_FAMILY:
        if any(family in names for family in families) and shutil.which(_manager_binary(manager)):
            return manager

    for manager, _names in _MANAGER_BY_FAMILY:
        if shutil.which(_manager_binary(manager)):
            return manager

    return None


def _manager_binary(manager: str) -> str:
    return "apt-get" if manager == "apt" else manager


PACKAGES: Dict[str, Dict[str, List[str]]] = {
    "compiler": {
        "apt": ["build-essential"],
        "dnf": ["gcc", "gcc-c++", "make"],
        "pacman": ["base-devel"],
        "zypper": ["gcc", "gcc-c++", "make"],
        "apk": ["build-base"],
    },
    "patchelf": {m: ["patchelf"] for m in ("apt", "dnf", "pacman", "zypper", "apk")},
    "python-headers": {
        "apt": ["python3-dev"],
        "dnf": ["python3-devel"],
        "pacman": [],
        "zypper": ["python3-devel"],
        "apk": ["python3-dev"],
    },
    "dpkg-deb": {m: ["dpkg"] for m in ("apt", "dnf", "pacman", "zypper", "apk")},
    "git": {m: ["git"] for m in ("apt", "dnf", "pacman", "zypper", "apk")},
}
"логическое имя того, чего не хватает -> имена пакетов по менеджерам (пустой список - отдельного пакета нет)"


def packages_for(missing: List[str], manager: Optional[str]) -> List[str]:
    "имена пакетов ЭТОГО менеджера под список логических имён, без повторов, в порядке списка"

    result = []

    for name in missing:
        for package in PACKAGES.get(name, {}).get(manager or "", []):
            if package not in result:
                result.append(package)

    return result


def install_command(manager: str, packages: List[str]) -> List[str]:
    "полная команда установки (с sudo, если мы не root и sudo есть) - как есть, для запуска и для показа человеку"

    prefix = []
    is_root = hasattr(os, "geteuid") and os.geteuid() == 0
    if not is_root and shutil.which("sudo"):
        prefix = ["sudo"]

    tail = {
        "apt": ["apt-get", "install", "-y"],
        "dnf": ["dnf", "install", "-y"],
        "pacman": ["pacman", "-S", "--needed", "--noconfirm"],
        "zypper": ["zypper", "--non-interactive", "install"],
        "apk": ["apk", "add"],
    }[manager]

    return prefix + tail + packages


def is_interactive() -> bool:
    "есть ли живой человек, которого можно спросить (stdin и stdout - терминал)"

    return sys.stdin is not None and sys.stdin.isatty() and sys.stdout.isatty()


def ask_yes_no(question: str, *, default: bool = False) -> bool:
    "вопрос [y/N] в терминале; пустой ответ - default. Без терминала спрашивать некого - всегда default"

    if not is_interactive():
        return default

    suffix = " [Y/n] " if default else " [y/N] "
    try:
        answer = input(shell.palette.BIWhite + question + suffix + shell.palette.NC).strip().lower()
    except EOFError:
        return default

    if not answer:
        return default

    return answer in ("y", "yes", "д", "да")


def offer_install(missing: List[str], *, why: str = "") -> bool:
    """Предложить поставить недостающие системные пакеты (логические имена - см.
    PACKAGES): напечатать точную команду, спросить [y/N] и выполнить. True - всё
    поставилось (вызывающий перезапускает pyencase и перепроверяет). Иначе бросает
    HealFailed с готовыми советами (в т.ч. командой для копирования) - вызывающий
    показывает их в общем отчёте. Никогда не ставит молча: это sudo и пакеты ОС,
    а не пакеты внутри проекта"""

    manager = package_manager()
    packages = packages_for(missing, manager)
    names = ", ".join(missing)

    if manager is None or not packages:
        raise HealFailed(
            f"Не хватает: {names} - а поставить автоматически нечем (не определился менеджер пакетов "
            "дистрибутива, или для него нет известного имени пакета)",
            [
                f"Поставь вручную то, чего не хватает: {names} (в Debian/Ubuntu: build-essential, patchelf, "
                "python3-dev, dpkg, git - соответственно)"
            ],
        )

    command = install_command(manager, packages)
    text = " ".join(command)

    if why:
        shell.print(why, shell.palette.Yellow)
    shell.print(f"Нужно поставить системные пакеты: {text}", shell.palette.BIWhite, shell.fillers.caption)

    if not is_interactive():
        raise HealFailed(
            "Запуск без терминала - системные пакеты сам не ставлю (нужен sudo и явное согласие)",
            [f"Выполни: {text}"],
        )

    if not ask_yes_no("Поставить сейчас (потребуется пароль sudo)?"):
        raise HealFailed(
            "Установка системных пакетов отклонена",
            [f"Выполни: {text}"],
        )

    result = run_tee(command, env=_install_env())

    if result.returncode != 0 and manager == "apt" and _index_looks_stale(result.output):
        shell.print("Индекс пакетов устарел - обновляю (apt-get update) и повторяю", shell.palette.Yellow)
        refresh_prefix = command[: command.index("apt-get")]
        run_tee(refresh_prefix + ["apt-get", "update"], env=_install_env())
        result = run_tee(command, env=_install_env())

    if result.returncode != 0:
        raise HealFailed(
            last_lines(result.output),
            [f"Выполни: {text}", f"Установка не прошла (код {result.returncode}) - посмотри её вывод выше"]
            + (["Нет места на диске (df -h)"] if "disk" in classify(result.output) else []),
        )

    return True


def _install_env() -> Dict[str, str]:
    env = dict(os.environ)
    env["DEBIAN_FRONTEND"] = "noninteractive"
    return env


def _index_looks_stale(output: str) -> bool:
    lowered = output.lower()
    return "unable to locate package" in lowered or "404" in lowered or "failed to fetch" in lowered


def which_any(*names: str) -> Optional[str]:
    "первый найденный в PATH из перечисленных бинарников, либо None"

    for name in names:
        found = shutil.which(name)
        if found:
            return found

    return None


def run_quiet(command: List[str], timeout: float = 20) -> Optional[subprocess.CompletedProcess]:
    "запустить команду тихо, с захватом вывода; None - не запустилась (нет бинарника/таймаут)"

    try:
        return subprocess.run(
            command,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=timeout,
            universal_newlines=True,
            errors="replace",
        )
    except (OSError, subprocess.SubprocessError):
        return None
