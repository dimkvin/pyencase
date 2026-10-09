"""
Данные пользователя при удалении ([tool.pyencase.installer].user_data): Windows -
вопрос деинсталлятора, Linux - debconf при apt remove, apt purge - без вопроса.
Установщики здесь не запускаются; postrm .deb - настоящий, на временных папках.
"""

import os
import subprocess

import pytest

from pyencase import _core, _installer


@pytest.fixture
def conf(monkeypatch, tmp_path):
    config = {
        "homename": "my-app",
        "display_name": "Моё приложение",
        "modname": "my_app",
        "src_path": "src",
        "version": "1.2.3",
        "icon": str(tmp_path / "icon.ico"),
        "installer": {
            "vendor_org": "MyCompany",
            "app_id_guid": "19BF03D0-B9B3-4C90-8509-FE4E0AA7B82F",
            "user_data": {"organization": "MyOrg", "application": "my_app"},
        },
    }
    monkeypatch.setattr(_core, "proj_conf", config)
    return config


def test_without_user_data_the_installers_leave_the_users_alone(conf, tmp_path):
    del conf["installer"]["user_data"]

    assert _installer.user_data() is None
    assert _installer._user_data_iss() == ""
    assert "debconf" not in _installer._control_file("my-app", "1.2.3", "amd64")


def test_windows_uninstaller_asks_and_removes_the_qt_folders_and_registry_key(conf):
    iss = _installer._user_data_iss()

    assert "[Code]" in iss and "usPostUninstall" in iss and "not UninstallSilent" in iss
    assert "MB_DEFBUTTON2" in iss, "по умолчанию - нет"
    assert r"DelTree(ExpandConstant('{localappdata}\MyOrg\my_app')" in iss
    assert r"DelTree(ExpandConstant('{userappdata}\MyOrg\my_app')" in iss
    assert r"RegDeleteKeyIncludingSubkeys(HKCU, 'Software\MyOrg\my_app')" in iss
    assert "RemoveUserData=Удалить также настройки и данные программы?" in iss


def test_deb_asks_through_debconf_and_depends_on_it(conf):
    templates = _installer._user_data_templates("my-app", _installer.user_data())

    assert templates.startswith("Template: my-app/remove-user-data\nType: boolean\nDefault: false\n")
    assert "Description-ru.UTF-8: Удалить также настройки и данные программы?" in templates
    assert "debconf (>= 0.5) | debconf-2.0" in _installer._control_file("my-app", "1.2.3", "amd64")


def _homes(tmp_path):
    "двое пользователей и системный, у каждого - данные приложения и чужие файлы рядом"

    homes = {}
    for name, uid in (("ivan", 1000), ("olga", 1001), ("daemon", 2)):
        home = tmp_path / "home" / name
        (home / ".config" / "MyOrg" / "my_app").mkdir(parents=True)
        (home / ".config" / "MyOrg" / "my_app" / "devices.toml").write_text("x")
        (home / ".config" / "MyOrg" / "my_app.conf").write_text("x")
        (home / ".config" / "Other").mkdir(parents=True)
        homes[name] = (uid, home)
    return homes


def _run_postrm(tmp_path, homes, action):
    "настоящий postrm пакета, getent - подставной (свои пользователи), debconf - нет"

    debian = tmp_path / "DEBIAN"
    debian.mkdir(exist_ok=True)
    _installer._write_maintainer_scripts(debian, "my-app", _installer.user_data())

    stubs = tmp_path / "bin"
    stubs.mkdir(exist_ok=True)
    passwd = "".join(f"{name}:x:{uid}:{uid}::{home}:/bin/sh\n" for name, (uid, home) in homes.items())
    (stubs / "getent").write_text(f"#!/bin/sh\ncat <<'END'\n{passwd}END\n")
    (stubs / "getent").chmod(0o755)

    env = {**os.environ, "PATH": f"{stubs}:{os.environ['PATH']}", "DEBCONF_CONFMODULE": str(tmp_path / "нет")}
    subprocess.run(["sh", str(debian / "postrm"), action], check=True, env=env)


def test_purge_removes_the_data_of_every_user_but_not_their_other_files(conf, tmp_path):
    homes = _homes(tmp_path)

    _run_postrm(tmp_path, homes, "purge")

    for name in ("ivan", "olga"):
        home = homes[name][1]
        assert not (home / ".config" / "MyOrg").exists(), "данные и опустевшая папка организации"
        assert (home / ".config" / "Other").is_dir(), "чужое не трогаем"
    assert (homes["daemon"][1] / ".config" / "MyOrg" / "my_app").is_dir(), "системных пользователей не трогаем"


@pytest.mark.parametrize("action", ["remove", "upgrade"])
def test_remove_without_an_answer_and_upgrade_keep_the_data(conf, tmp_path, action):
    "remove без ответа debconf (нет терминала, нет debconf) - ответ по умолчанию: оставить; обновление - не трогает"

    homes = _homes(tmp_path)

    _run_postrm(tmp_path, homes, action)

    assert (homes["ivan"][1] / ".config" / "MyOrg" / "my_app" / "devices.toml").exists()
