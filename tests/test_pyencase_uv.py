"""
_uv.py - поиск uv и его установка с PyPI БЕЗ pip (см. докстринг модуля).

Сеть в тестах не трогаем: PyPI подменяется через _http_get, а "скачанный" uv -
крошечный shell-скрипт, который печатает версию (этого хватает: uv_version только
запускает `uv --version`).
"""

import hashlib
import io
import json
import socket
import stat
import sys
import urllib.error
import zipfile
from pathlib import Path

import pytest

from pyencase import _uv
from pyencase._diag import HealFailed

posix_only = pytest.mark.skipif(sys.platform == "win32", reason="fake uv - shell-скрипт")

WHEELS = [
    "uv-0.12.18-py3-none-manylinux_2_17_x86_64.manylinux2014_x86_64.whl",
    "uv-0.12.18-py3-none-manylinux_2_17_aarch64.manylinux2014_aarch64.whl",
    "uv-0.12.18-py3-none-manylinux_2_17_armv7l.manylinux2014_armv7l.whl",
    "uv-0.12.18-py3-none-manylinux_2_17_i686.manylinux2014_i686.whl",
    "uv-0.12.18-py3-none-musllinux_1_1_x86_64.whl",
    "uv-0.12.18-py3-none-macosx_10_12_x86_64.whl",
    "uv-0.12.18-py3-none-macosx_11_0_arm64.whl",
    "uv-0.12.18-py3-none-win_amd64.whl",
    "uv-0.12.18-py3-none-win32.whl",
    "uv-0.12.18-py3-none-win_arm64.whl",
]
FILES = [{"filename": name, "packagetype": "bdist_wheel", "url": "https://x/" + name} for name in WHEELS] + [
    {"filename": "uv-0.12.18.tar.gz", "packagetype": "sdist", "url": "https://x/uv.tar.gz"}
]


def picked(target: _uv.Platform):
    wheel = _uv.pick_wheel(FILES, target)
    return wheel["filename"] if wheel else None


def test_wheel_for_glibc_linux_is_manylinux_of_the_same_arch():
    assert "manylinux_2_17_x86_64" in picked(_uv.Platform("linux", "x86_64", "glibc", (2, 36)))
    assert "manylinux_2_17_aarch64" in picked(_uv.Platform("linux", "aarch64", "glibc", (2, 36)))
    assert "armv7l" in picked(_uv.Platform("linux", "armv7l", "glibc", (2, 31)))
    assert "i686" in picked(_uv.Platform("linux", "i686", "glibc", (2, 31)))


def test_wheel_for_too_old_glibc_is_rejected_not_guessed():
    "система старше glibc 2.17 - manylinux-колесо на ней не запустится, лучше честное 'нет', чем битый бинарник"

    assert picked(_uv.Platform("linux", "x86_64", "glibc", (2, 12))) is None


def test_wheel_for_musl_linux_is_musllinux():
    assert picked(_uv.Platform("linux", "x86_64", "musl", (1, 1))) == "uv-0.12.18-py3-none-musllinux_1_1_x86_64.whl"


def test_wheel_for_macos_respects_arch_and_version():
    assert "macosx_11_0_arm64" in picked(_uv.Platform("macos", "aarch64", mac_version=(14, 2)))
    assert "macosx_10_12_x86_64" in picked(_uv.Platform("macos", "x86_64", mac_version=(10, 15)))
    assert picked(_uv.Platform("macos", "aarch64", mac_version=(10, 15))) is None


def test_wheel_for_windows_by_arch():
    assert picked(_uv.Platform("windows", "x86_64")).endswith("win_amd64.whl")
    assert picked(_uv.Platform("windows", "i686")).endswith("win32.whl")
    assert picked(_uv.Platform("windows", "aarch64")).endswith("win_arm64.whl")


def test_sdist_is_never_chosen():
    assert _uv.pick_wheel([FILES[-1]], _uv.Platform("linux", "x86_64", "glibc", (2, 36))) is None


def _wheel_bytes(uv_script: str = '#!/bin/sh\necho "uv 0.0.1"\n') -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("uv-0.0.1.data/scripts/uv", uv_script)
        archive.writestr("uv-0.0.1.data/scripts/uvx", "#!/bin/sh\n")
        archive.writestr("uv-0.0.1.dist-info/METADATA", "Name: uv\n")
    return buffer.getvalue()


@posix_only
def test_extract_takes_the_binaries_out_of_the_wheel_and_makes_them_executable(tmp_path):
    _uv._extract_binaries(_wheel_bytes(), tmp_path / "out")

    assert (tmp_path / "out" / "uv").stat().st_mode & stat.S_IXUSR
    assert (tmp_path / "out" / "uvx").exists()
    assert not (tmp_path / "out" / "METADATA").exists()


def test_extract_without_the_uv_binary_is_an_error(tmp_path):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("uv-0.0.1.dist-info/METADATA", "x")

    with pytest.raises(HealFailed):
        _uv._extract_binaries(buffer.getvalue(), tmp_path / "out")


def _fake_pypi(monkeypatch, wheel: bytes, *, sha256: str | None = None):
    "PyPI, у которого один релиз 0.0.1 с колесом под 'любую' платформу теста"

    monkeypatch.setattr(_uv, "detect_platform", lambda: _uv.Platform("linux", "x86_64", "glibc", (2, 36)))
    name = "uv-0.0.1-py3-none-manylinux_2_17_x86_64.whl"
    meta = {
        "info": {"version": "0.0.1"},
        "urls": [
            {
                "filename": name,
                "packagetype": "bdist_wheel",
                "url": "https://files/" + name,
                "size": len(wheel),
                "digests": {"sha256": sha256 or hashlib.sha256(wheel).hexdigest()},
            }
        ],
    }

    def http_get(url, timeout=60):
        return json.dumps(meta).encode() if url.endswith("/json") else wheel

    monkeypatch.setattr(_uv, "_http_get", http_get)


@posix_only
def test_install_puts_a_working_uv_into_the_user_cache(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.delenv(_uv.VERSION_ENV, raising=False)
    _fake_pypi(monkeypatch, _wheel_bytes())

    path = _uv.install_uv()

    assert Path(path) == tmp_path / "cache" / "pyencase" / "uv" / "0.0.1" / "uv"
    assert _uv.uv_version(path) == "0.0.1"


@posix_only
def test_install_rejects_a_wheel_whose_checksum_does_not_match(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    _fake_pypi(monkeypatch, _wheel_bytes(), sha256="0" * 64)

    with pytest.raises(HealFailed, match="Контрольная сумма"):
        _uv.install_uv()

    assert not (tmp_path / "cache").exists(), "подозрительный файл не должен оседать в кэше"


@posix_only
def test_install_reports_a_downloaded_binary_that_does_not_run(tmp_path, monkeypatch):
    "чужая архитектура/libc: файл скачан, но не запускается - это надо назвать, а не вернуть путь"

    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    _fake_pypi(monkeypatch, _wheel_bytes("#!/bin/sh\nexit 3\n"))

    with pytest.raises(HealFailed, match="не запускается"):
        _uv.install_uv()


def test_install_explains_dns_failure_with_hints(monkeypatch):
    def http_get(url, timeout=60):
        raise urllib.error.URLError(socket.gaierror(-2, "Name or service not known"))

    monkeypatch.setattr(_uv, "_http_get", http_get)

    with pytest.raises(HealFailed) as caught:
        _uv.install_uv()

    text = "\n".join(caught.value.hints)
    assert "DNS" in text and _uv.PATH_ENV in text


def test_install_without_a_matching_wheel_says_which_platform(monkeypatch):
    monkeypatch.setattr(_uv, "detect_platform", lambda: _uv.Platform("linux", "riscv64", "glibc", (2, 36)))
    monkeypatch.setattr(
        _uv, "_http_get", lambda url, timeout=60: json.dumps({"info": {"version": "1"}, "urls": FILES}).encode()
    )

    with pytest.raises(HealFailed, match="riscv64"):
        _uv.install_uv()


@posix_only
def test_find_uv_prefers_explicit_path_and_ignores_broken_binaries(tmp_path, monkeypatch):
    good = tmp_path / "good-uv"
    good.write_text('#!/bin/sh\necho "uv 9.9.9"\n')
    good.chmod(0o755)
    broken = tmp_path / "broken-uv"
    broken.write_text("#!/bin/sh\nexit 1\n")
    broken.chmod(0o755)

    monkeypatch.setenv(_uv.PATH_ENV, str(good))
    assert _uv.find_uv() == str(good)

    monkeypatch.setenv(_uv.PATH_ENV, str(broken))
    assert _uv.find_uv() is None, "явно указанный, но нерабочий uv не должен подменяться молча другим"


@posix_only
def test_find_uv_uses_our_cache_when_nothing_is_on_path(tmp_path, monkeypatch):
    monkeypatch.delenv(_uv.PATH_ENV, raising=False)
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))

    assert _uv.find_uv() is None

    for version in ("0.9.0", "0.10.2"):
        folder = tmp_path / "cache" / "pyencase" / "uv" / version
        folder.mkdir(parents=True)
        (folder / "uv").write_text(f'#!/bin/sh\necho "uv {version}"\n')
        (folder / "uv").chmod(0o755)

    found = _uv.find_uv()
    assert found is not None and "0.10.2" in found, "версии сравниваются числами (0.10 новее 0.9), не строками"
