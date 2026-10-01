"""
_installer.py - выкладка готового пакета/папки сборки в deploy_dir.
Живой сбой 2026-09-30 (Windows, Python 3.14): shutil.copyfile на сетевую шару упал
посреди файла OSError: [Errno 22] Invalid argument - трейсбеком на всю команду и с
обрубком setup.exe под настоящим именем на шаре. Теперь - копия под временным
именем, сверка, переименование; при ошибке - сообщение, остатков нет.
"""

import errno
import shutil

import pytest

from pyencase import _core, _installer


@pytest.fixture
def deploy_dir(monkeypatch, tmp_path):
    target = tmp_path / "share"
    target.mkdir()
    monkeypatch.setattr(_core, "proj_conf", {"deploy_dir": str(target)})
    return target


@pytest.fixture
def package(tmp_path):
    path = tmp_path / "output" / "my-app_1.0.2_setup.exe"
    path.parent.mkdir()
    path.write_bytes(b"MZ" + bytes(4096))
    return path


def test_package_lands_under_its_own_name_without_leftovers(deploy_dir, package):
    _installer.deploy_package(package, force=True)

    assert (deploy_dir / package.name).read_bytes() == package.read_bytes()
    assert sorted(p.name for p in deploy_dir.iterdir()) == [package.name]


def test_redeploy_replaces_the_previous_copy(deploy_dir, package):
    (deploy_dir / package.name).write_bytes(b"old")

    _installer.deploy_package(package, force=True)

    assert (deploy_dir / package.name).read_bytes() == package.read_bytes()


def test_failed_copy_leaves_no_stub_on_the_share_and_does_not_raise(deploy_dir, package, monkeypatch, capsys):
    def broken_copy(source, target):
        with open(target, "wb") as stub:
            stub.write(b"MZ")  # обрубок, как на живой шаре
        raise OSError(errno.EINVAL, "Invalid argument")

    monkeypatch.setattr(shutil, "copy2", broken_copy)

    _installer.deploy_package(package, force=True)

    assert list(deploy_dir.iterdir()) == [], "ни обрубка под настоящим именем, ни .part"
    output = capsys.readouterr().out
    assert "Не удалось скопировать" in output and "Invalid argument" in output
    assert str(package.parent) in output, "где лежит целый пакет"


def test_truncated_copy_is_detected_by_size(deploy_dir, package, monkeypatch, capsys):
    def short_copy(source, target):
        with open(target, "wb") as stub:
            stub.write(b"MZ")

    monkeypatch.setattr(shutil, "copy2", short_copy)

    _installer.deploy_package(package, force=True)

    assert list(deploy_dir.iterdir()) == []
    assert "скопировалось 2 байт из" in capsys.readouterr().out


def test_dist_dir_is_published_as_a_whole(deploy_dir, tmp_path, monkeypatch):
    dist = tmp_path / "output" / "app.dist"
    (dist / "lib").mkdir(parents=True)
    (dist / "app.bin").write_bytes(b"bin")
    (dist / "lib" / "x.so").write_bytes(b"so")
    (deploy_dir / "app.dist").mkdir()
    (deploy_dir / "app.dist" / "stale.txt").write_text("от прошлой сборки")
    monkeypatch.setattr(_installer, "_dist_dir", lambda: dist)

    _installer.deploy_dist_dir(force=True)

    published = deploy_dir / "app.dist"
    assert sorted(p.name for p in deploy_dir.iterdir()) == ["app.dist"]
    assert (published / "app.bin").read_bytes() == b"bin"
    assert (published / "lib" / "x.so").read_bytes() == b"so"
    assert not (published / "stale.txt").exists(), "папка заменена целиком, не слита со старой"
