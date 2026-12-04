"""
_platform.py - всё, чем сборка на Linux, Windows и macOS отличается,
одним объектом на ОС. Раньше развилки были "Linux или иначе Windows" (is_linux()) -
macOS попадал в ветку Windows: имена .exe, установщик Inno Setup.

Плюс сборка .dmg (_installer._build_dmg): на Linux её можно проверить целиком,
подменив запуск codesign/hdiutil - раскладка образа и порядок шагов важнее самих
инструментов.
"""

import sys
from pathlib import Path

import pytest

from pyencase import _core, _installer, _platform


@pytest.fixture
def conf(monkeypatch):
    conf = {
        "homename": "my-app",
        "modname": "my_app",
        "version": "1.2.3",
        "icon": "design/resources/icon.ico",
        "display_name": "Моё приложение",
        "installer": {"vendor_data_dirs": []},
    }
    monkeypatch.setattr(_core, "proj_conf", conf)
    return conf


@pytest.mark.parametrize(
    "platform_name, expected",
    [("linux", _platform.LinuxPlatform), ("win32", _platform.WindowsPlatform), ("darwin", _platform.MacPlatform)],
)
def test_current_platform_follows_sys_platform(monkeypatch, platform_name, expected):
    monkeypatch.setattr(sys, "platform", platform_name)

    assert type(_platform.current_platform()) is expected


def test_executable_names_per_platform():
    assert _platform.LinuxPlatform().build_executable_name("app", "1.0") == "app_1.0.bin"
    assert _platform.WindowsPlatform().build_executable_name("app", "1.0") == "app_1.0.exe"
    assert _platform.MacPlatform().build_executable_name("app", "1.0") == "app", (
        "в бандле имя исполняемого файла записано в Info.plist - стабильное, без версии"
    )


def test_macos_build_is_an_app_bundle_not_a_dist_folder():
    output = Path("output")

    assert _platform.LinuxPlatform().dist_dir(output, "pkg") == output / "pkg.dist"
    assert _platform.WindowsPlatform().dist_dir(output, "pkg") == output / "pkg.dist"
    assert _platform.MacPlatform().dist_dir(output, "pkg") == output / "pkg.app"


def test_nuitka_options_per_platform(conf):
    linux = _platform.LinuxPlatform().nuitka_options(conf, debug=False)
    windows = _platform.WindowsPlatform().nuitka_options(conf, debug=False)
    mac = _platform.MacPlatform().nuitka_options(conf, debug=False)

    assert "--standalone" in linux and any(option.startswith("--linux-icon=") for option in linux)
    assert "--standalone" in windows and "--windows-console-mode=disable" in windows
    assert "--mode=app-dist" in mac and "--standalone" not in mac
    assert f"--macos-app-name={conf['display_name']}" in mac
    assert "--macos-app-version=1.2.3" in mac
    assert not any("windows" in option for option in linux + mac), "чужие флаги ОС не передаются"


def test_debug_build_leaves_the_mode_to_the_caller(conf):
    "отладочная сборка - однофайловая (--onefile добавляет сама pack_from_nuitka)"

    for build_platform in (_platform.LinuxPlatform(), _platform.WindowsPlatform(), _platform.MacPlatform()):
        options = build_platform.nuitka_options(conf, debug=True)
        assert "--standalone" not in options and "--mode=app-dist" not in options


def test_packaging_tool_check_per_platform(monkeypatch):
    from pyencase import _preflight

    monkeypatch.setattr(_platform.shutil, "which", lambda name: None)

    monkeypatch.setattr(sys, "platform", "darwin")
    mac_item = _preflight.check_packaging_tool()
    assert not mac_item.ok and "hdiutil" in mac_item.detail and mac_item.hint == "xcode-select --install"

    monkeypatch.setattr(sys, "platform", "linux")
    assert "dpkg-deb" in _preflight.check_packaging_tool().name


def test_macos_compiler_hint_is_command_line_tools_not_a_package(monkeypatch):
    from pyencase import _preflight, _sysdeps

    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(_sysdeps, "which_any", lambda *names: None)

    item = _preflight.check_compiler()

    assert not item.ok and item.hint == "xcode-select --install" and item.system_package == ""


def test_dmg_contains_the_signed_bundle_the_applications_link_and_a_first_launch_note(conf, tmp_path, monkeypatch):
    app = tmp_path / "output" / "my_app.app"
    macos_dir = app / "Contents" / "MacOS"
    macos_dir.mkdir(parents=True)
    (macos_dir / "my-app").write_bytes(b"\xcf\xfa\xed\xfe")
    (app / "Contents" / "Frameworks").mkdir()
    (app / "Contents" / "Frameworks" / "Current").symlink_to("A")

    settings = tmp_path / "settings" / "configs"
    settings.mkdir(parents=True)
    (settings / "Стандартная.db").write_bytes(b"db")
    conf["installer"]["vendor_data_dirs"] = ["settings"]
    monkeypatch.chdir(tmp_path)
    # как в pyproject: путь относительно корня проекта

    commands = []

    def fake_run(command, check):
        commands.append(command)
        if command[0] == "hdiutil":
            Path(command[-1]).write_bytes(b"dmg")

    monkeypatch.setattr(_installer, "run", fake_run)
    monkeypatch.setattr(_installer.platform, "machine", lambda: "arm64")

    dmg = _installer._build_dmg(app, tmp_path / "output")

    assert dmg.name == "my-app_1.2.3_arm64.dmg"
    staging = tmp_path / "output" / "dmg" / "my-app_1.2.3"
    bundle = staging / "Моё приложение.app"
    assert (bundle / "Contents" / "MacOS" / "my-app").is_file()
    assert (bundle / "Contents" / "Frameworks" / "Current").is_symlink(), "символические ссылки фреймворков - как есть"
    assert (staging / "Applications").is_symlink()
    assert "правой кнопкой" in (staging / "Первый запуск.txt").read_text(encoding="utf-8")

    vendor_copy = bundle / "Contents" / "MacOS" / "settings" / "configs" / "Стандартная.db"
    assert vendor_copy.read_bytes() == b"db", "заводские данные - рядом с исполняемым файлом, где их ищет приложение"

    assert [command[0] for command in commands] == ["codesign", "hdiutil"], (
        "переподпись - ПОСЛЕ добавления файлов в бандл и ДО упаковки в образ"
    )
    assert commands[0][:5] == ["codesign", "--force", "--deep", "--sign", "-"]
