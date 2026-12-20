"""
uv: найти на машине или поставить самим - БЕЗ pip, без sudo, без curl|sh.

Зачем не pip. Живой сбой на свежем Debian 13: у системного python нет ни pip, ни
ensurepip (пакет python3-venv не стоит), а `pip install uv` в системный python и
вовсе запрещён PEP 668 - все прежние обходные пути упирались в отсутствие
пакетов ОС. Но uv не нужен ни pip, ни venv: он сам создаёт venv и сам ставит
Python-зависимости. Единственное, что нужно - сам исполняемый файл uv, а он
публикуется на PyPI как обычное колесо (.whl - это zip с готовым бинарником
внутри). Поэтому: спрашиваем PyPI по HTTPS стандартной библиотекой, берём колесо
под эту платформу, сверяем sha256 с тем, что отдал PyPI, вынимаем бинарник в
пользовательский кэш (переживает повторный клон проекта). Та же цепочка
доверия, что и у `pip install uv`, только без самого pip.

Как и остальные модули лончера - только синтаксис Python 3.8 (см. _console).
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import platform
import re
import shutil
import socket
import ssl
import struct
import subprocess
import sys
import zipfile
from pathlib import Path
from typing import List, NamedTuple, Optional, Tuple
from urllib import error, request

from ._console import shell
from ._diag import HealFailed, network_hints

PATH_ENV = "PYENCASE_UV"
"явный путь к uv (если задан - используется в первую очередь, без проверки других мест)"

VERSION_ENV = "PYENCASE_UV_VERSION"
"зафиксировать версию uv для скачивания вместо 'последней' (воспроизводимая сборка на CI)"

PYPI_URL = "https://pypi.org/pypi/uv/json"


def _exe_name(name: str = "uv") -> str:
    return f"{name}.exe" if os.name == "nt" else name


def cache_root() -> Path:
    """где хранить скачанный uv: пользовательский кэш ОС, а не папку проекта -
    свежий клон (git clone / git clean -xfd) не должен качать его заново"""

    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    elif sys.platform == "darwin":
        base = str(Path.home() / "Library" / "Caches")
    else:
        base = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")

    return Path(base) / "pyencase" / "uv"


def uv_version(path: str) -> Optional[str]:
    "версия uv по пути (`uv --version`), None - это не рабочий uv (нет файла, чужая архитектура, ошибка запуска)"

    try:
        result = subprocess.run(
            [path, "--version"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=20,
            universal_newlines=True,
        )
    except (OSError, subprocess.SubprocessError):
        return None

    match = re.match(r"uv (\d+\.\d+\.\d+\S*)", result.stdout or "")
    return match.group(1) if result.returncode == 0 and match else None


def _version_key(text: str) -> Tuple[int, ...]:
    return tuple(int(part) for part in re.findall(r"\d+", text)[:4])


def _cached_uvs(root: Optional[Path] = None) -> List[Path]:
    "скачанные нами ранее uv в кэше, самые новые версии первыми"

    root = root or cache_root()
    if not root.is_dir():
        return []

    versions = sorted(
        (entry for entry in root.iterdir() if entry.is_dir()), key=lambda e: _version_key(e.name), reverse=True
    )
    return [entry / _exe_name() for entry in versions]


def find_uv(project_root: Optional[Path] = None) -> Optional[str]:
    """Найти РАБОЧИЙ uv: явный PYENCASE_UV, PATH, обычные места установки
    (pipx/официальный установщик/cargo), наш кэш, uv внутри .venv проекта (его
    клали прежние версии pyencase). Файл, который не запускается, не считается
    найденным. None - нигде нет"""

    explicit = os.environ.get(PATH_ENV)
    if explicit:
        return explicit if uv_version(explicit) else None

    home = Path.home()
    candidates = [shutil.which("uv")]
    candidates += [str(home / ".local" / "bin" / _exe_name()), str(home / ".cargo" / "bin" / _exe_name())]
    candidates += [str(path) for path in _cached_uvs()]

    if project_root is not None:
        # install_uv использует этот каталог, если пользовательский кэш недоступен.
        candidates += [str(path) for path in _cached_uvs(project_root / "output" / ".pyencase" / "uv")]
        venv_bin = project_root / ".venv" / ("Scripts" if os.name == "nt" else "bin")
        candidates.append(str(venv_bin / _exe_name()))

    for candidate in candidates:
        if candidate and os.path.isfile(candidate) and uv_version(candidate):
            return candidate

    return None


######################## ======================== выбор колеса под платформу ======================== ########################


class Platform(NamedTuple):
    "что нужно знать о машине, чтобы выбрать колесо uv"

    system: str
    "linux / macos / windows"
    arch: str
    "x86_64 / aarch64 / armv7l / i686 / ppc64le / s390x / riscv64"
    libc: str = "glibc"
    "glibc / musl (только linux)"
    libc_version: Tuple[int, int] = (2, 17)
    "версия glibc (только linux, glibc); для неопределившейся - консервативно 2.17 (manylinux2014)"
    mac_version: Tuple[int, int] = (10, 12)


def _linux_libc() -> Tuple[str, Tuple[int, int]]:
    """какая libc у этой машины (musl у Alpine, glibc почти везде) и её версия.
    Сначала спрашиваем сам запущенный python (libc_ver читает его бинарник) - наличие
    файла ld-musl-* на диске ничего не значит: на обычном Debian он может лежать
    от посторонней установки musl-tools, а система при этом на glibc (проверено
    на живой машине - по одному лишь файлу её принимало за Alpine)"""

    name, version = platform.libc_ver()
    match = re.match(r"(\d+)\.(\d+)", version or "")
    if name == "glibc" and match:
        return "glibc", (int(match.group(1)), int(match.group(2)))

    if any(list(Path(folder).glob("ld-musl-*")) for folder in ("/lib", "/usr/lib")):
        return "musl", (1, 1)

    return "glibc", (2, 17)


def detect_platform() -> Platform:
    machine = platform.machine().lower()
    arch = {
        "x86_64": "x86_64",
        "amd64": "x86_64",
        "aarch64": "aarch64",
        "arm64": "aarch64",
        "armv7l": "armv7l",
        "armv8l": "armv7l",
        "i386": "i686",
        "i686": "i686",
        "x86": "i686",
    }.get(machine, machine)

    if struct.calcsize("P") == 4:
        # 32-битный python на 64-битной ОС - подходит только колесо под 32 бита
        arch = {"x86_64": "i686", "aarch64": "armv7l"}.get(arch, arch)

    if sys.platform.startswith("linux"):
        libc, libc_version = _linux_libc()
        return Platform("linux", arch, libc, libc_version)

    if sys.platform == "darwin":
        version = platform.mac_ver()[0]
        match = re.match(r"(\d+)\.(\d+)", version)
        return Platform("macos", arch, mac_version=(int(match.group(1)), int(match.group(2))) if match else (10, 12))

    return Platform("windows", arch)


_LEGACY_MANYLINUX = {"manylinux1": (2, 5), "manylinux2010": (2, 12), "manylinux2014": (2, 17)}


def tag_score(tag: str, target: Platform) -> Optional[Tuple[int, int]]:
    """Подходит ли платформенный тег колеса ('manylinux_2_17_x86_64', 'win_amd64'...)
    этой машине. None - нет; иначе оценка "чем новее требуемая libc/ОС, тем лучше"
    (колесо под самую свежую поддерживаемую машиной libc собрано под неё точнее)"""

    if target.system == "linux":
        if target.libc == "musl":
            match = re.fullmatch(r"musllinux_(\d+)_(\d+)_(.+)", tag)
            return (int(match.group(1)), int(match.group(2))) if match and match.group(3) == target.arch else None

        match = re.fullmatch(r"manylinux_(\d+)_(\d+)_(.+)", tag)
        if match:
            required = (int(match.group(1)), int(match.group(2)))
            return required if match.group(3) == target.arch and required <= target.libc_version else None

        match = re.fullmatch(r"(manylinux1|manylinux2010|manylinux2014)_(.+)", tag)
        if match:
            required = _LEGACY_MANYLINUX[match.group(1)]
            return required if match.group(2) == target.arch and required <= target.libc_version else None

        return None

    if target.system == "macos":
        match = re.fullmatch(r"macosx_(\d+)_(\d+)_(.+)", tag)
        if not match:
            return None
        required = (int(match.group(1)), int(match.group(2)))
        wanted = "arm64" if target.arch == "aarch64" else target.arch
        arch_ok = match.group(3) in (wanted, "universal2")
        return required if arch_ok and required <= target.mac_version else None

    windows_tag = {"x86_64": "win_amd64", "i686": "win32", "aarch64": "win_arm64"}.get(target.arch)
    return (0, 0) if windows_tag == tag else None


def pick_wheel(files: List[dict], target: Platform) -> Optional[dict]:
    "лучшее колесо из списка файлов релиза PyPI (поле urls JSON API) под платформу, None - нет подходящего"

    best = None
    best_score = None

    for entry in files:
        name = str(entry.get("filename", ""))
        if entry.get("packagetype") != "bdist_wheel" or not name.endswith(".whl"):
            continue

        for tag in name[: -len(".whl")].split("-")[-1].split("."):
            score = tag_score(tag, target)
            if score is not None and (best_score is None or score > best_score):
                best, best_score = entry, score

    return best


######################## ======================== скачивание ======================== ########################


def _explain_network_error(exc: BaseException, what: str) -> HealFailed:
    "превратить исключение urllib/ssl/socket в понятный HealFailed с советами"

    reason = getattr(exc, "reason", exc)
    tags = []

    if isinstance(reason, ssl.SSLError) or "CERTIFICATE_VERIFY_FAILED" in str(reason):
        tags.append("ssl")
    elif isinstance(reason, socket.gaierror):
        tags.append("dns")
    elif isinstance(reason, (socket.timeout, TimeoutError)):
        tags.append("timeout")
    elif isinstance(reason, ConnectionRefusedError):
        tags.append("refused")
    else:
        tags.append("network")

    hints = network_hints(tags)
    hints.append(
        "Если интернета на этой машине нет или PyPI закрыт - поставь uv любым другим способом "
        "(pipx install uv, пакет дистрибутива, https://docs.astral.sh/uv/getting-started/installation/) "
        f"или укажи готовый бинарник: export {PATH_ENV}=/путь/к/uv"
    )

    return HealFailed(f"{what}: {reason}", hints)


def _http_get(url: str, timeout: float = 60) -> bytes:
    "GET по HTTPS стандартной библиотекой (уважает HTTPS_PROXY/SSL_CERT_FILE) - отдельная функция ради подмены в тестах"

    with request.urlopen(request.Request(url, headers={"User-Agent": "pyencase"}), timeout=timeout) as response:
        return response.read()


def _release_files() -> Tuple[str, List[dict]]:
    "версия и список файлов релиза uv на PyPI (последнего, либо зафиксированного PYENCASE_UV_VERSION)"

    pinned = os.environ.get(VERSION_ENV)
    url = f"https://pypi.org/pypi/uv/{pinned}/json" if pinned else PYPI_URL

    try:
        meta = json.loads(_http_get(url).decode("utf-8"))
    except (error.URLError, OSError, socket.timeout, ssl.SSLError) as exc:
        if isinstance(exc, error.HTTPError) and exc.code == 404 and pinned:
            raise HealFailed(
                f"На PyPI нет uv версии {pinned} ({VERSION_ENV})", [f"Поправь или убери {VERSION_ENV}"]
            ) from exc
        raise _explain_network_error(exc, f"Не удалось получить список версий uv с {url}") from exc
    except ValueError as exc:
        raise HealFailed(
            f"PyPI вернул не JSON ({exc}) - похоже, прокси подменяет ответ", network_hints(["network"])
        ) from exc

    return str(meta["info"]["version"]), list(meta.get("urls") or [])


def _extract_binaries(wheel: bytes, destination: Path) -> None:
    "вынуть uv/uvx из колеса (лежат в <имя>.data/scripts/) в папку destination и сделать исполняемыми"

    destination.mkdir(parents=True, exist_ok=True)
    found = False

    with zipfile.ZipFile(io.BytesIO(wheel)) as archive:
        for member in archive.namelist():
            base = member.rsplit("/", 1)[-1]
            if "/scripts/" not in member or base not in (_exe_name("uv"), _exe_name("uvx")):
                continue

            target = destination / base
            target.write_bytes(archive.read(member))
            target.chmod(0o755)
            found = base == _exe_name("uv") or found

    if not found:
        raise HealFailed("В скачанном колесе uv нет исполняемого файла uv", ["Повтори позже или поставь uv вручную"])


def install_uv(project_root: Optional[Path] = None) -> str:
    """Скачать uv с PyPI и положить в кэш (см. cache_root). Возвращает путь к
    рабочему бинарнику. Все сбои - HealFailed с понятным текстом и советами"""

    version, files = _release_files()
    wheel = pick_wheel(files, detect_platform())

    if wheel is None:
        target = detect_platform()
        raise HealFailed(
            f"Для этой платформы ({target.system}/{target.arch}/{target.libc}) на PyPI нет готового uv {version}",
            [
                f"Поставь uv любым другим способом и укажи путь: export {PATH_ENV}=/путь/к/uv "
                "(https://docs.astral.sh/uv/getting-started/installation/)"
            ],
        )

    size_mb = int(wheel.get("size", 0)) / 1_048_576
    shell.print(
        f"uv не найден - скачиваю uv {version} с PyPI ({size_mb:.0f} МБ, {wheel['filename']})",
        shell.palette.Yellow,
        shell.fillers.caption,
    )

    try:
        data = _http_get(str(wheel["url"]), timeout=120)
    except (error.URLError, OSError, socket.timeout, ssl.SSLError) as exc:
        raise _explain_network_error(exc, f"Не удалось скачать {wheel['url']}") from exc

    expected = str(wheel.get("digests", {}).get("sha256", ""))
    actual = hashlib.sha256(data).hexdigest()
    if expected and actual != expected:
        raise HealFailed(
            f"Контрольная сумма скачанного uv не совпала (ждали {expected[:16]}..., получили {actual[:16]}...)",
            [
                "Файл пришёл повреждённым или подменён по дороге (прокси?) - повтори; если повторяется - поставь uv вручную"
            ],
        )

    folders = [cache_root() / version]
    if project_root is not None:
        folders.append(project_root / "output" / ".pyencase" / "uv" / version)
        # запасное место, если пользовательский кэш недоступен на запись (HOME только для чтения, CI-песочница)

    problem = ""
    for folder in folders:
        try:
            _extract_binaries(data, folder)
        except OSError as exc:
            problem = f"{folder}: {exc}"
            continue

        path = str(folder / _exe_name())
        if uv_version(path):
            shell.print(f"uv {version} установлен: {path}", shell.palette.BIGreen, shell.fillers.caption)
            return path

        problem = f"{path} скачан, но не запускается ({platform.machine()}, libc: {detect_platform().libc})"

    raise HealFailed(problem or "не удалось разместить uv", ["Поставь uv вручную или укажи путь через " + PATH_ENV])
