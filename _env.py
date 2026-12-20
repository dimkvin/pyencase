"""
Окружение проекта: корень, git-сабмодули, .venv и штамп его свежести.

Каждая проверка (check_*) возвращает None (всё в порядке) или Problem - с
автоисправлением, если pyencase может починить причину сам (см. _diag). Сама по
себе проверка ничего не меняет: её зовут и лончер (_bootstrap - чинит и
перезапускается), и `doctor` (только показывает).

Как и остальные модули лончера - только синтаксис Python 3.8 (см. _console).
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import List, Optional, Tuple

from . import _sysdeps, _uv
from ._console import run_tee, shell
from ._diag import HealFailed, Problem, classify, last_lines, network_hints

STAMP_NAME = ".pyencase-env"
"файл внутри .venv: хеш того, с чем окружение было синхронизировано (см. compute_stamp)"


######################## ======================== корень проекта ======================== ########################


def find_project_root(start: Path, package_dir: Path) -> Optional[Path]:
    """Корень хозяйского проекта (папка с pyproject.toml): сначала от текущей
    папки и на 1 уровень выше (как всегда искал proj_conf_init), потом от места, где
    лежит сам pyencase (<корень>/tools/pyencase) - чтобы `make -C ...`, запуск из
    подпапки или из IDE с другим cwd не ломали поиск. None - проекта не нашли
    (pyencase вызвали для чего-то вне проекта - pack_code, screenshot...)"""

    candidates = [start, start.parent, package_dir.parent.parent, package_dir.parent]

    for candidate in candidates:
        if (candidate / "pyproject.toml").is_file():
            return candidate.resolve()

    return None


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return ""


def is_uv_managed(root: Path) -> bool:
    """Управляется ли проект через uv (есть uv.lock или [tool.uv] в pyproject.toml).
    Проект без этого (например pip-установленный pyencase на чужом проекте)
    остаётся на прежнем поведении - окружение там не наше дело"""

    return (root / "uv.lock").is_file() or "[tool.uv" in _read_text(root / "pyproject.toml")


def requires_python(root: Path) -> str:
    "requires-python из pyproject.toml (для подсказок) - пустая строка, если не нашли"

    match = re.search(r'^requires-python\s*=\s*"([^"]+)"', _read_text(root / "pyproject.toml"), re.MULTILINE)
    return match.group(1) if match else ""


######################## ======================== git-сабмодули ======================== ########################


def read_gitmodules(root: Path) -> List[Tuple[str, str]]:
    "[(путь, url)] из .gitmodules проекта - пустой список, если файла нет"

    text = _read_text(root / ".gitmodules")
    result = []
    path = url = None

    for line in text.splitlines():
        stripped = line.strip()

        if stripped.startswith("[submodule"):
            if path is not None:
                result.append((path, url or ""))
            path = url = None
        elif stripped.startswith("path") and "=" in stripped:
            path = stripped.split("=", 1)[1].strip()
        elif stripped.startswith("url") and "=" in stripped:
            url = stripped.split("=", 1)[1].strip()

    if path is not None:
        result.append((path, url or ""))

    return result


def uninitialized_submodules(root: Path) -> List[str]:
    """Какие сабмодули из .gitmodules не скачаны: папки нет, она пуста или в ней нет
    .git (недокачанный/прерванный клон). Без запуска git - дёшево, зовётся на
    каждом запуске pyencase"""

    result = []

    for path, _url in read_gitmodules(root):
        folder = root / path
        if not folder.is_dir() or not (folder / ".git").exists() or not any(folder.iterdir()):
            result.append(path)

    return result


def update_submodules(root: Path) -> bool:
    """git submodule update --init --recursive - скачать недостающее и привести
    сабмодули к зафиксированным коммитам. HealFailed с разбором причины (сеть,
    сертификат, токен...), если git не справился"""

    env = dict(os.environ)
    env["GIT_TERMINAL_PROMPT"] = "0"
    # без этого git на отвергнутом токене молча повисает на вопросе "Username:"

    result = run_tee(["git", "-C", str(root), "submodule", "update", "--init", "--recursive"], env=env)
    if result.returncode == 0:
        return True

    tags = classify(result.output)
    hints = network_hints(tags, tool="git")
    if not hints:
        hints.append("Посмотри вывод git выше и повтори: git submodule update --init --recursive")

    raise HealFailed(last_lines(result.output), hints)


def check_submodules(root: Path) -> Optional[Problem]:
    missing = uninitialized_submodules(root)
    if not missing:
        return None

    listing = "\n".join(f"{path}  <-  {_masked(url)}" for path, url in read_gitmodules(root) if path in missing)

    if not (root / ".git").exists():
        return Problem(
            key="submodules:not-a-repo",
            title="Не скачаны git-сабмодули, а проект - не git-репозиторий",
            details=listing,
            hints=[
                "Проект скопирован без .git (архив 'Download ZIP', копия папки) - сабмодули так не приезжают",
                "Клонируй заново: git clone --recurse-submodules <адрес репозитория>",
            ],
        )

    if shutil.which("git") is None:
        return Problem(
            key="git-install",
            title="Не скачаны git-сабмодули, а git не установлен",
            details=listing,
            hints=["Поставь git (Debian/Ubuntu: sudo apt install git) и повтори"],
            heal=lambda: _sysdeps.offer_install(["git"], why="Без git сабмодули не скачать"),
        )

    return Problem(
        key="submodules-init",
        title="Не скачаны git-сабмодули: " + ", ".join(missing),
        details=listing,
        heal=lambda: update_submodules(root),
        heal_note="Качаю: git submodule update --init --recursive",
    )


def _masked(url: str) -> str:
    from ._console import mask_secrets

    return mask_secrets(url)


######################## ======================== .venv и uv ======================== ########################


def venv_dir(root: Path) -> Path:
    "папка окружения: UV_PROJECT_ENVIRONMENT (как у самого uv) или <корень>/.venv"

    custom = os.environ.get("UV_PROJECT_ENVIRONMENT")
    return (root / custom) if custom else (root / ".venv")


def venv_python(venv: Path) -> Path:
    return venv / "Scripts" / "python.exe" if os.name == "nt" else venv / "bin" / "python"


def compute_stamp(root: Path, package_dir: Path) -> str:
    """Хеш всего, от чего зависит содержимое .venv: pyproject.toml проекта, uv.lock и
    pyproject.toml самого pyencase (он тоже член workspace - его зависимости
    Nuitka/PyInstaller ставятся в тот же venv)"""

    digest = hashlib.sha256(b"pyencase-env-1\n")

    for path in (root / "pyproject.toml", root / "uv.lock", package_dir / "pyproject.toml"):
        try:
            digest.update(path.read_bytes())
        except OSError:
            digest.update(b"<missing>")
        digest.update(b"\n--\n")

    return digest.hexdigest()


def _stamp_file(venv: Path) -> Path:
    return venv / STAMP_NAME


def write_stamp(root: Path, package_dir: Path):
    _stamp_file(venv_dir(root)).write_text(compute_stamp(root, package_dir), encoding="utf-8")


def invalidate_stamp(root: Path):
    "объявить окружение устаревшим - следующий запуск пересинхронизирует его (uv sync)"

    try:
        _stamp_file(venv_dir(root)).unlink()
    except OSError:
        pass


def python_runs(python: Path) -> bool:
    "запускается ли этот интерпретатор вообще (не оборванный симлинк на удалённый python)"

    try:
        return (
            subprocess.run(
                [str(python), "-c", "pass"],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=30,
            ).returncode
            == 0
        )
    except (OSError, subprocess.SubprocessError):
        return False


def env_state(root: Path, package_dir: Path) -> str:
    """Готово ли окружение проекта: пустая строка - да; иначе ПОЧЕМУ нет (текст идёт
    прямо в сообщение). Штамп - хеш pyproject.toml+uv.lock на момент последней
    успешной синхронизации: совпал - sync пропускаем (миг), не совпал - значит после
    прошлой синхронизации зависимости правили (git pull, ручная правка)"""

    venv = venv_dir(root)
    python = venv_python(venv)

    if not venv.is_dir():
        return f"нет окружения {venv}"
    if not python.exists() or not python_runs(python):
        return f"{python} не запускается - окружение неполное или сломано"

    stamp = _read_stamp(venv)
    if stamp is None:
        return "окружение создано не pyencase (или прервано на полпути) - нет штампа синхронизации"
    if stamp != compute_stamp(root, package_dir):
        return "pyproject.toml/uv.lock изменились с прошлой синхронизации"

    return ""


def _read_stamp(venv: Path) -> Optional[str]:
    try:
        return _stamp_file(venv).read_text(encoding="utf-8").strip()
    except OSError:
        return None


def check_venv(root: Path, package_dir: Path, *, inexact: bool = False) -> Optional[Problem]:
    reason = env_state(root, package_dir)
    if not reason:
        return None

    uv = _uv.find_uv(root)
    if uv is None and os.environ.get(_uv.PATH_ENV):
        # человек ЯВНО указал, каким uv пользоваться, а он не работает - молча скачивать
        # другой нельзя: он не узнает, что его настройка не действует
        return Problem(
            key="uv-explicit-broken",
            title=f"{_uv.PATH_ENV}={os.environ[_uv.PATH_ENV]} - это не рабочий uv",
            details=f"Причина, по которой окружение нужно: {reason}",
            hints=[f"Поправь путь или убери переменную ({_uv.PATH_ENV}) - тогда pyencase найдёт или скачает uv сам"],
        )

    if uv is None:
        return Problem(
            key="uv-install",
            title="uv не найден - без него не создать окружение проекта",
            details=f"Причина, по которой окружение нужно: {reason}",
            hints=[
                "Поставь uv сам (pipx install uv или https://docs.astral.sh/uv/getting-started/installation/) и повтори",
                f"Или укажи готовый бинарник: export {_uv.PATH_ENV}=/путь/к/uv",
            ],
            heal=lambda: bool(_uv.install_uv(root)),
            heal_note="Ставлю uv сам: скачаю колесо с PyPI стандартной библиотекой (pip и sudo не нужны)",
        )

    return Problem(
        key="venv-sync",
        title=f"Готовлю окружение проекта ({reason})",
        heal=lambda: sync_venv(root, package_dir, uv, inexact=inexact),
        heal_note=f"uv sync --all-extras --all-packages ({uv}) - версии берутся из uv.lock, не поднимаются",
    )


def _remove_venv(root: Path, venv: Path):
    """Удалить окружение, чтобы uv создал его заново. Только если это точно venv (есть
    pyvenv.cfg) и лежит внутри проекта - произвольную папку, подставленную через
    UV_PROJECT_ENVIRONMENT, не трогаем"""

    inside = False
    try:
        venv.resolve().relative_to(root.resolve())
        inside = True
    except ValueError:
        pass

    if not (venv / "pyvenv.cfg").is_file() or not inside:
        raise HealFailed(
            f"Не удаляю {venv}: это не venv внутри проекта",
            [f"Удали или почини {venv} вручную и повтори"],
        )

    shell.print(f"Удаляю сломанное окружение {venv}", shell.palette.Yellow)
    try:
        shutil.rmtree(venv)
    except OSError as exc:
        raise HealFailed(str(exc), network_hints(["permission"]) + [f"Удали {venv} вручную и повтори"]) from exc


def sync_venv(
    root: Path,
    package_dir: Path,
    uv: str,
    *,
    upgrade: bool = False,
    native_tls: bool = False,
    offline: bool = False,
    reset: bool = False,
    inexact: bool = False,
) -> bool:
    """Создать/освежить .venv: `uv sync --all-extras --all-packages` - версии строго
    по uv.lock (новая зависимость в pyproject.toml дополнит lock, существующие НЕ
    поднимаются). upgrade=True (команда upgrade) - сначала `uv lock --upgrade`.

    --all-extras --all-packages обязательны (проверено на живом инциденте 2026-09-05):
    голый `uv sync` ставит только корневой проект и молча сносит из venv всё, что
    нужно сборке (Nuitka, PyInstaller, pytest). Остальные флаги - варианты
    исправления после сбоя (см. _sync_failure): системные сертификаты, только кэш,
    пересоздание окружения с нуля.

    На успехе пишет штамп. HealFailed - с разбором причины и, где есть смысл,
    следующим вариантом лечения"""

    venv = venv_dir(root)
    if reset:
        _remove_venv(root, venv)

    env = dict(os.environ)
    env.setdefault("UV_HTTP_TIMEOUT", "120")
    # по умолчанию 30с - на медленном канале PySide6 (сотни МБ) обрывается на середине
    if native_tls:
        env["UV_NATIVE_TLS"] = "1"

    options = dict(upgrade=upgrade, native_tls=native_tls, offline=offline, reset=reset, inexact=inexact)
    lock_before = _read_bytes(root / "uv.lock")
    offline_flag = ["--offline"] if offline else []

    if upgrade:
        result = run_tee([uv, "lock", "--upgrade", *offline_flag], cwd=str(root), env=env)
        if result.returncode != 0:
            raise _sync_failure(result.output, root, package_dir, uv, options)

    # run не должен удалять установленные вручную пакеты, в том числе сам pyencase.
    sync_flags = ["--inexact"] if inexact else []
    result = run_tee([uv, "sync", "--all-extras", "--all-packages", *sync_flags, *offline_flag], cwd=str(root), env=env)
    if result.returncode != 0:
        raise _sync_failure(result.output, root, package_dir, uv, options)

    python = venv_python(venv)
    if not python_runs(python):
        raise HealFailed(
            f"uv sync завершился успешно, но {python} не запускается",
            ["Удали .venv и повтори (rm -rf .venv) - если повторяется, сообщи разработчику pyencase"],
        )

    write_stamp(root, package_dir)

    if lock_before != _read_bytes(root / "uv.lock"):
        shell.print(
            "uv.lock изменился (новые зависимости из pyproject.toml или первая генерация) - не забудь закоммитить его",
            shell.palette.BIYellow,
            shell.fillers.caption,
        )

    return True


def _read_bytes(path: Path) -> bytes:
    try:
        return path.read_bytes()
    except OSError:
        return b""


def _sync_failure(output: str, root: Path, package_dir: Path, uv: str, options: dict) -> HealFailed:
    """Разбор упавшего uv sync/lock: что видно в выводе, что сделать руками и какое
    исправление попробовать следующим (follow_up). Каждое следующее лечение - со
    своим ключом (см. already_tried): по кругу одно и то же не гоняем"""

    tags = classify(output)
    hints = network_hints(tags)
    venv = venv_dir(root)
    follow_up = None

    def retry(**changes):
        return lambda: sync_venv(root, package_dir, uv, **{**options, **changes})

    if "ssl" in tags and not options["native_tls"]:
        follow_up = Problem(
            key="uv-native-tls",
            title="uv не принял TLS-сертификат - пробую с системными сертификатами (UV_NATIVE_TLS=1)",
            heal=retry(native_tls=True),
        )
    elif {"dns", "timeout", "refused", "network"} & set(tags) and not options["offline"] and venv.is_dir():
        follow_up = Problem(
            key="uv-offline",
            title="Нет связи с сервером пакетов - пробую поставить только из локального кэша uv (--offline)",
            heal=retry(offline=True),
        )
    elif "build_failed" in tags and not options["offline"]:
        follow_up = Problem(
            key="sysdeps-for-sync",
            title="Пакет пришлось собирать из исходников, а компилятора/заголовков Python нет",
            hints=["Поставь build-essential и python3-dev (или их аналоги) и повтори"],
            heal=lambda: _sysdeps.offer_install(["compiler", "python-headers"]),
        )
        hints.append(
            "Для сборки пакета из исходников нужны компилятор и заголовки Python (build-essential, python3-dev)"
        )
    elif "broken_venv" in tags and not options["reset"] and venv.is_dir():
        follow_up = Problem(
            key="venv-reset",
            title="Окружение .venv повреждено - пересоздаю с нуля",
            heal=retry(reset=True),
        )
    elif not tags and not options["reset"] and venv.is_dir() and not python_runs(venv_python(venv)):
        # причина не опознана, а интерпретатор окружения не запускается - начать с нуля.
        # Работающее окружение из-за неопознанной ошибки НЕ сносим: сбой мог быть
        # сетевым или конфликтом зависимостей, и потерянный venv только добавил бы
        # проблем (так было в первой версии - падение при нет сети стирало рабочий .venv)
        follow_up = Problem(
            key="venv-reset",
            title="uv sync упал, а python окружения не запускается - пересоздаю его с нуля",
            heal=retry(reset=True),
        )

    if "no_python" in tags:
        wanted = requires_python(root)
        hints.append(
            f"uv не нашёл подходящий Python{f' (нужен {wanted})' if wanted else ''} и не смог скачать свой: "
            "проверь интернет, либо поставь системный python нужной версии (Debian/Ubuntu: sudo apt install python3.12)"
        )
    if "unresolvable" in tags:
        hints.append(
            "uv не смог подобрать зависимости: нет сети для НОВЫХ пакетов (в локальном кэше их нет) - подключись и "
            "повтори; либо зависимости в pyproject.toml несовместимы или такого пакета нет в индексе - см. текст ошибки uv"
        )
    if "oom" in tags:
        hints.append("Не хватило памяти: закрой тяжёлые программы или добавь swap и повтори")

    if not hints:
        hints.append(f"Повтори вручную и посмотри полный вывод: cd {root} && {uv} sync --all-extras --all-packages")

    return HealFailed(last_lines(output), hints, follow_up)
