"""
Проверка "всё ли есть для сборки" ДО долгой работы, разбор упавшей сборки и команда
doctor.

Зачем ДО. Nuitka с LTO собирает десятки минут - обнаружить в конце, что нет
patchelf или dpkg-deb, значит потерять всё это время (а Inno Setup/dpkg-deb нужны
только на последнем шаге упаковки). Поэтому всё, что команде понадобится, проверяем
сразу и, если чего-то нет, не начинаем: ставим (system-пакеты - только с
согласия, см. _sysdeps.offer_install) или объясняем, что не так.

Работает уже внутри .venv (Python 3.11+), в отличие от лончера (_bootstrap/_env).
"""

import importlib.util
import os
import platform
import re
import shutil
import socket
import sys
import sysconfig
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

from . import _core, _env, _sysdeps, _uv
from ._console import EXIT_RESTART, RestartRequested, mask_secrets, shell, strip_ansi
from ._diag import Problem, classify, handle_problem, last_lines, network_hints

GIB = 1024**3
MIN_FREE_GIB = 1
"меньше - сборка гарантированно не поместится (Nuitka + PySide6 даёт гигабайты промежуточных файлов)"
COMFORT_FREE_GIB = 5


@dataclass
class Item:
    "результат одной проверки"

    name: str
    ok: bool
    detail: str = ""
    system_package: str = ""
    "логическое имя системного пакета (см. _sysdeps.PACKAGES), которого не хватает; пусто - чинится не через ОС"
    hint: str = ""
    warn: bool = False
    "не блокирует сборку (место на диске впритык и т.п.) - только предупреждение"
    resync: bool = False
    "лечится пересинхронизацией окружения (.venv неполный), а не системным пакетом"


######################## ======================== отдельные проверки ======================== ########################


def _project_conf(confs: list[dict]) -> dict:
    return confs[0] if confs else _core.proj_conf


def check_compiler() -> Item:
    if sys.platform == "win32":
        return Item("компилятор C", True, "Nuitka найдёт MSVC или скачает MinGW сама (--assume-yes-for-downloads)")

    found = _sysdeps.which_any(os.environ.get("CC") or "gcc", "gcc", "cc", "clang")
    if found:
        return Item("компилятор C", True, found)

    return Item(
        "компилятор C",
        False,
        "не найден (gcc/cc/clang)",
        system_package="compiler",
        hint="macOS: xcode-select --install" if sys.platform == "darwin" else "",
    )


def check_patchelf() -> Item:
    if not sys.platform.startswith("linux"):
        return Item("patchelf", True, "нужен только на Linux")

    found = shutil.which("patchelf")
    return Item(
        "patchelf",
        bool(found),
        found or "не найден (Nuitka standalone на Linux без него не соберёт)",
        system_package="" if found else "patchelf",
    )


def check_python_headers() -> Item:
    include = Path(sysconfig.get_paths().get("include") or "")
    header = include / "Python.h"

    if header.is_file():
        return Item("заголовки Python (Python.h)", True, str(header))

    return Item("заголовки Python (Python.h)", False, f"нет {header}", system_package="python-headers")


def check_packaging_tool() -> Item:
    "dpkg-deb (Linux: .deb) или Inno Setup (Windows: .exe) - нужны только на шаге упаковки, но проверяем до компиляции"

    if sys.platform.startswith("linux"):
        found = shutil.which("dpkg-deb")
        return Item(
            "dpkg-deb (сборка .deb)", bool(found), found or "не найден", system_package="" if found else "dpkg-deb"
        )

    if sys.platform == "win32":
        from ._installer import _find_iscc

        try:
            return Item("Inno Setup (ISCC.exe)", True, str(_find_iscc()))
        except FileNotFoundError as exc:
            return Item(
                "Inno Setup (ISCC.exe)",
                False,
                str(exc),
                hint="winget install JRSoftware.InnoSetup - и повтори",
            )

    return Item("упаковщик", False, "автоматической упаковки для этой ОС нет (только .deb и Inno Setup)")


def check_module(module: str, purpose: str) -> Item:
    "установлен ли Python-пакет в ЭТОМ окружении - нет: окружение неполное, лечится пересинхронизацией"

    if importlib.util.find_spec(module) is not None:
        return Item(f"пакет {module}", True, purpose)

    return Item(f"пакет {module}", False, f"не установлен в {sys.prefix} ({purpose})", resync=True)


def check_ui_tools(conf: dict, *, designer: bool = False) -> list[Item]:
    "pyside6-uic/rcc (и designer) - есть, только если в проекте настроена конвертация .ui"

    if not isinstance(conf.get("convert_ui"), dict) and not designer:
        return []

    items = []
    for tool in ("pyside6-uic", "pyside6-rcc", *(["pyside6-designer"] if designer else [])):
        found = _core._find_console_script(tool)
        items.append(
            Item(
                tool, bool(found), found or "не найден в окружении (PySide6 установлен не полностью)", resync=not found
            )
        )

    return items


def check_disk(path: Path) -> Item:
    "место на диске под сборку - критично мало блокирует, впритык предупреждает"

    try:
        free = shutil.disk_usage(path if path.exists() else path.parent).free
    except OSError as exc:
        return Item("место на диске", True, f"не удалось узнать ({exc})", warn=True)

    detail = f"свободно {free / GIB:.1f} ГБ в {path}"
    if free < MIN_FREE_GIB * GIB:
        return Item("место на диске", False, detail + f" - нужно хотя бы {MIN_FREE_GIB} ГБ (лучше {COMFORT_FREE_GIB}+)")
    if free < COMFORT_FREE_GIB * GIB:
        return Item(
            "место на диске", True, detail + f" - впритык, Nuitka с LTO любит {COMFORT_FREE_GIB}+ ГБ", warn=True
        )

    return Item("место на диске", True, detail)


def items_for(command: str, confs: list[dict]) -> list[Item]:
    "что проверять перед данной командой (см. _cli)"

    conf = _project_conf(confs)
    items: list[Item] = []

    compiles = command in ("make", "build", "make_nuitka", "make_nuitka_debug")
    packs = command in ("make", "installer") and any("installer" in target for target in confs)

    if compiles:
        items += [
            check_compiler(),
            check_patchelf(),
            check_python_headers(),
            check_module("nuitka", "компилятор Python -> C"),
        ]
    if command.startswith("make_pyinstaller"):
        items.append(check_module("PyInstaller", "сборка PyInstaller"))
    if packs:
        items.append(check_packaging_tool())
    if compiles or command.startswith("make_pyinstaller"):
        items.append(check_disk(_core._output_dir().absolute()))
    if compiles or command in ("convert_ui", "designer") or command.startswith("make_pyinstaller"):
        items += check_ui_tools(conf, designer=command == "designer")

    return items


######################## ======================== предсборочная проверка ======================== ########################


def _problems_from(items: list[Item]) -> list[Problem]:
    "превратить провалившиеся проверки в проблемы с лечением: системные пакеты - одной пачкой, окружение - одной"

    failed = [item for item in items if not item.ok]
    problems = []

    system = [item for item in failed if item.system_package]
    if system:
        names = [item.system_package for item in system]
        manager = _sysdeps.package_manager()
        packages = _sysdeps.packages_for(names, manager)
        command = " ".join(_sysdeps.install_command(manager, packages)) if manager and packages else ""

        problems.append(
            Problem(
                key="sysdeps:" + ",".join(sorted(names)),
                title="Для сборки не хватает системных пакетов: " + ", ".join(item.name for item in system),
                details="\n".join(f"{item.name}: {item.detail}" for item in system),
                hints=[f"Выполни: {command}" if command else "Поставь недостающее средствами дистрибутива"]
                + [item.hint for item in system if item.hint],
                heal=lambda: _sysdeps.offer_install(names, why="Без них сборка упадёт посреди компиляции"),
            )
        )

    resync = [item for item in failed if item.resync]
    if resync:
        root = Path(str(_core.proj_conf.get("project_dir") or "."))

        def invalidate() -> bool:
            _env.invalidate_stamp(root)
            return True

        problems.append(
            Problem(
                key="resync-env",
                title="Окружение проекта неполное: " + ", ".join(item.name for item in resync),
                details="\n".join(f"{item.name}: {item.detail}" for item in resync),
                hints=["Удали .venv и повтори (rm -rf .venv && make) - если повторяется, сообщи разработчику pyencase"],
                heal=invalidate,
                heal_note="Пометил окружение устаревшим - при перезапуске uv sync доустановит недостающее",
            )
        )

    others = [item for item in failed if not item.system_package and not item.resync]
    for item in others:
        problems.append(
            Problem(
                key=f"preflight:{item.name}",
                title=f"{item.name}: {item.detail}",
                hints=[item.hint] if item.hint else [],
            )
        )

    return problems


def preflight(command: str, confs: list[dict]) -> int | None:
    """Проверить всё, что понадобится команде. None - можно начинать; иначе код,
    с которым завершаться (EXIT_RESTART - что-то поставили/починили, нужен перезапуск;
    1 - упёрлись, диагноз уже напечатан)"""

    items = items_for(command, confs)

    for item in items:
        if item.ok and item.warn:
            shell.print(f"{item.name}: {item.detail}", shell.palette.BIYellow, shell.fillers.warning)

    problems = _problems_from(items)
    if not problems:
        return None

    codes = [handle_problem(problem) for problem in problems]
    # каждую проблему лечим/показываем независимо - иначе после первой неисправимой
    # остальные остались бы неназванными. Хоть одна не вылечилась - код 1 (диагноз
    # уже напечатан); все вылечились - просим перезапуск и всё проверится заново
    return 1 if 1 in codes else EXIT_RESTART


######################## ======================== разбор упавшей сборки ======================== ########################

_BUILD_SIGNS = (
    (
        "compiler",
        r"cannot locate suitable C compiler|No C compiler found|scons: \*\*\*.*No such file.*'(?:gcc|cc)'|"
        r"(?:gcc|g\+\+|cc1?|c\+\+|clang)\S*: (?:command )?not found|error trying to exec 'cc1|"
        r"scons: \*\*\* \[[^\]]*\] Error 127",
    ),
    # Error 127 - оболочка не нашла запускаемую команду: на этапе компиляции Nuitka это всегда
    # компилятор/линкер (сломанная установка gcc, битый симлинк, PATH подменён)
    ("patchelf", r"patchelf.{0,80}(?:not found|required|install)|(?:not found|required).{0,80}patchelf"),
    ("python-headers", r"Python\.h: No such file|fatal error: Python\.h"),
    ("nuitka-missing", r"No module named ['\"]?nuitka"),
)


def diagnose_build_failure(output: str, what: str = "Nuitka") -> bool:
    """Поставить диагноз упавшей сборке по хвосту её вывода и по возможности исправить.
    Возвращает False (диагноз напечатан, продолжать нечем) либо бросает
    RestartRequested (что-то исправили - начнём сборку заново)"""

    text = strip_ansi(output)
    tags = classify(text)
    signs = [name for name, pattern in _BUILD_SIGNS if re.search(pattern, text)]

    missing: list[str] = [name for name in ("compiler", "patchelf", "python-headers") if name in signs]
    problem: Problem

    if missing:
        manager = _sysdeps.package_manager()
        command = (
            " ".join(_sysdeps.install_command(manager, _sysdeps.packages_for(missing, manager))) if manager else ""
        )
        problem = Problem(
            key="sysdeps-after-build:" + ",".join(missing),
            title=f"{what} не смогла собрать: не хватает системных пакетов ({', '.join(missing)})",
            details=last_lines(output),
            hints=[f"Выполни: {command}" if command else "Поставь недостающее средствами дистрибутива"],
            heal=lambda: _sysdeps.offer_install(missing),
        )
    elif "nuitka-missing" in signs:
        root = Path(str(_core.proj_conf.get("project_dir") or "."))

        def invalidate() -> bool:
            _env.invalidate_stamp(root)
            return True

        problem = Problem(
            key="resync-env-after-build",
            title=f"{what} не найдена в окружении - оно повреждено",
            details=last_lines(output),
            hints=["Удали .venv и повтори (rm -rf .venv && make)"],
            heal=invalidate,
        )
    else:
        hints = network_hints([tag for tag in tags if tag in ("ssl", "dns", "timeout", "network", "auth")])
        if "disk" in tags:
            hints.append("Кончилось место на диске: освободи (df -h; можно удалить output/*.build) и повтори")
        if "oom" in tags:
            hints.append(
                "Не хватило памяти при компиляции: закрой тяжёлые программы, добавь swap, "
                "или ограничь число параллельных задач компилятора (Nuitka --jobs=N вместо всех ядер)"
            )
        if "permission" in tags:
            hints += network_hints(["permission"])
        if not hints:
            hints.append(
                f"Причина не опознана автоматически - смотри последние строки {what} выше и полный лог output/pyencase.log"
            )

        problem = Problem(
            key="build-failed:unknown",
            title=f"{what} завершилась с ошибкой",
            details=last_lines(output, 20),
            hints=hints,
        )

    code = handle_problem(problem)
    if code == EXIT_RESTART:
        raise RestartRequested(problem.title)

    return False


######################## ======================== doctor ======================== ########################


def _network_targets(root: Path) -> list[tuple[str, int]]:
    "куда проверять доступность: PyPI (uv, зависимости) и хосты git-сабмодулей проекта"

    targets = [("pypi.org", 443), ("files.pythonhosted.org", 443)]

    for _path, url in _env.read_gitmodules(root):
        parsed = urlparse(url)
        if parsed.hostname:
            targets.append((parsed.hostname, parsed.port or (22 if parsed.scheme == "ssh" else 443)))
        elif "@" in url and ":" in url:
            targets.append((url.split("@", 1)[1].split(":", 1)[0], 22))

    return list(dict.fromkeys(targets))


def _reachable(host: str, port: int) -> str:
    try:
        with socket.create_connection((host, port), timeout=5):
            return ""
    except OSError as exc:
        return str(exc)


def run_doctor(confs: list[dict]) -> int:
    """Полный отчёт о готовности машины к сборке - ничего не меняет, только
    показывает: что стоит, чего не хватает и чем это ставится. 0 - всё в порядке"""

    root = Path(str(_core.proj_conf.get("project_dir") or ".")).resolve()
    package_dir = Path(__file__).resolve().parent
    release = _sysdeps.read_os_release()
    problems = 0

    def line(ok: bool, name: str, detail: str = "", warn: bool = False):
        nonlocal problems
        mark, color = (
            ("✓", shell.palette.BIGreen)
            if ok and not warn
            else (("!", shell.palette.BIYellow) if ok else ("✗", shell.palette.BIRed))
        )
        if not ok:
            problems += 1
        shell.print(f"{mark} {name}: {detail}" if detail else f"{mark} {name}", color)

    shell.print("Готовность к сборке", shell.palette.BIWhite, shell.fillers.caption)
    line(True, "ОС", f"{release.get('PRETTY_NAME') or platform.platform()} ({platform.machine()})")
    line(True, "пакетный менеджер", _sysdeps.package_manager() or "не определён")
    line(True, "Python", f"{sys.version.split()[0]} ({sys.executable})")
    line(True, "корень проекта", str(root))

    uv = _uv.find_uv(root)
    line(
        bool(uv),
        "uv",
        f"{uv} ({_uv.uv_version(uv)})" if uv else f"не найден (pyencase скачает сам в {_uv.cache_root()})",
    )

    state = _env.env_state(root, package_dir)
    line(not state, "окружение (.venv)", f"{_env.venv_dir(root)} - актуально" if not state else state)

    missing_modules = _env.uninitialized_submodules(root)
    line(
        not missing_modules,
        "git-сабмодули",
        "все на месте" if not missing_modules else "не скачаны: " + ", ".join(missing_modules),
    )

    for item in items_for("make", confs):
        line(item.ok, item.name, item.detail, warn=item.warn)
        if not item.ok and item.system_package:
            manager = _sysdeps.package_manager()
            packages = _sysdeps.packages_for([item.system_package], manager)
            if manager and packages:
                shell.print(
                    f"    поставить: {' '.join(_sysdeps.install_command(manager, packages))}", shell.palette.IYellow
                )

    shell.print("Сеть", shell.palette.BIWhite, shell.fillers.caption)
    for host, port in _network_targets(root):
        error = _reachable(host, port)
        line(True, f"{host}:{port}", mask_secrets(error) if error else "доступен", warn=bool(error))
        # недоступность - только предупреждение: полностью установленное окружение
        # собирается и без сети, она нужна лишь для скачивания (uv, пакеты, сабмодули)

    shell.print(
        "Всё готово к сборке" if not problems else f"Проблем: {problems} - см. отметки ✗ выше",
        shell.palette.BIGreen if not problems else shell.palette.BIRed,
        shell.fillers.caption,
    )

    return 0 if not problems else 1
