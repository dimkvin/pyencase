"""
pyencase для любого проекта: что раньше было зашито под конфигуратор, теперь берётся
из конфигурации проекта - плагины Nuitka (по зависимостям), Python-флаги, LTO, сведения о файле
(продукт/компания/копирайт), язык установщика. Плюс команды flash (готовый пакет на
флешку) и vsix (ссылка на расширение VS Code), одна функция сборки PyInstaller'ом и
общий цикл по целям сборки в _cli.

Сами Nuitka/PyInstaller/Inno Setup здесь не запускаются - проверяются аргументы и
тексты, которые им отдаются.
"""

import sys
from datetime import date
from pathlib import Path

import pytest

from pyencase import _cli, _compile, _core, _installer, _platform, _vsix
from pyencase._console import TeeResult


@pytest.fixture
def conf(monkeypatch, tmp_path):
    config = {
        "homename": "my-app",
        "modname": "my_app",
        "display_name": "Моё приложение",
        "src_path": "src",
        "version": "1.2.3",
        "icon": "design/icon.ico",
        "dependencies": ["PySide6>=6.5", "pyyaml"],
        "author_names": ["Имя Фамилия"],
        "installer": {"vendor_org": "MyCompany"},
    }
    monkeypatch.setattr(_core, "proj_conf", config)
    monkeypatch.chdir(tmp_path)
    return config


######################## ======================== плагины Nuitka ======================== ########################


@pytest.mark.parametrize(
    "dependencies, expected",
    [
        (["PySide6>=6.5", "pyyaml"], ["pyside6"]),
        (["pyside6-essentials; sys_platform != 'win32'"], ["pyside6"]),
        (["PyQt6"], ["pyqt6"]),
        (["requests", "click"], []),
        ([], []),
    ],
)
def test_plugins_follow_the_project_dependencies(conf, dependencies, expected):
    "проект без Qt плагин Qt не получает; с Qt - получает без единой строчки настройки"

    conf["dependencies"] = dependencies

    assert _compile.nuitka_plugins() == expected


def test_explicit_plugins_win_even_when_empty(conf):
    conf["nuitka"] = {"plugins": ["tk-inter"]}
    assert _compile.nuitka_plugins() == ["tk-inter"]

    conf["nuitka"] = {"plugins": []}
    assert _compile.nuitka_plugins() == [], "пустой список - осознанно ни одного плагина"


######################## ======================== сведения о файле ======================== ########################


def test_version_info_comes_from_what_is_already_configured(conf):
    options = _compile.nuitka_version_info()

    assert "--product-name=Моё приложение" in options
    assert "--company-name=MyCompany" in options
    assert f"--copyright=© {date.today().year} Имя Фамилия" in options


def test_version_info_overrides_and_absent_company(conf):
    conf["nuitka"] = {"product_name": "Продукт", "copyright": "© Кто-то"}
    del conf["installer"]

    options = _compile.nuitka_version_info()

    assert options == ["--product-name=Продукт", "--copyright=© Кто-то"], "компании нигде нет - опции нет"


def nuitka_args(monkeypatch, debug=False) -> list[str]:
    seen = []
    monkeypatch.setattr(_compile, "nuitka_interpret_and_compile", lambda path, *args: seen.extend(args) or True)
    monkeypatch.setattr(_platform, "current_platform", lambda: _platform.LinuxPlatform())
    monkeypatch.setattr(_compile, "current_platform", lambda: _platform.LinuxPlatform())
    assert _compile.pack_from_nuitka(debug)
    return seen


def test_nuitka_build_uses_the_derived_plugins_lto_and_version_info(conf, monkeypatch):
    args = nuitka_args(monkeypatch)

    assert "--enable-plugins=pyside6" in args
    assert "--lto=yes" in args, "по умолчанию - как было"
    assert "--product-name=Моё приложение" in args and "--company-name=MyCompany" in args
    assert not any("VALCOM" in arg for arg in args)


def test_nuitka_build_without_qt_and_with_fast_linking(conf, monkeypatch):
    conf["dependencies"] = ["requests"]
    conf["nuitka"] = {"lto": "no"}

    args = nuitka_args(monkeypatch)

    assert not any(arg.startswith("--enable-plugins") for arg in args)
    assert "--lto=no" in args


@pytest.mark.parametrize("debug", [False, True])
def test_nuitka_uses_package_mode_by_default_in_both_build_modes(conf, monkeypatch, debug):
    args = nuitka_args(monkeypatch, debug=debug)

    assert args.count("--python-flag=-m") == 1


@pytest.mark.parametrize("debug", [False, True])
def test_nuitka_forwards_configured_python_flags_in_both_build_modes(conf, monkeypatch, debug):
    conf["nuitka"] = {"python_flags": ["-m", "-u"]}

    args = nuitka_args(monkeypatch, debug=debug)

    assert args.count("--python-flag=-m") == 1
    assert args.count("--python-flag=-u") == 1
    assert "--noinclude-unittest-mode=allow" in args


def test_nuitka_can_disable_package_mode_explicitly(conf, monkeypatch):
    conf["nuitka"] = {"python_flags": []}

    args = nuitka_args(monkeypatch)

    assert "--python-flag=-m" not in args


@pytest.mark.parametrize("onefile_binary_dirs", [{}, {"vendor_tools": "DiskStreamTools"}])
def test_nuitka_onefile_builds_a_portable_executable_and_copies_vendor_data(
    conf, monkeypatch, tmp_path, onefile_binary_dirs,
):
    output = tmp_path / "output"
    vendor = tmp_path / "vendor_tools"
    vendor.mkdir()
    (vendor / "xz.exe").write_bytes(b"vendor-xz")
    (vendor / "dd.exe").write_bytes(b"vendor-dd")
    (vendor / "README.md").write_text("developer instructions", encoding="utf-8")
    conf.update({
        "project_dir": str(tmp_path),
        "output_dir": str(output),
        "installer": {
            "vendor_org": "MyCompany",
            "vendor_data_dirs": ["vendor_tools"],
            "vendor_exclude": ["README.md"],
        },
        "nuitka": {
            "python_flags": ["-m"],
            "plugins": ["pyside6"],
            "lto": "no",
            "onefile_binary_dirs": onefile_binary_dirs,
        },
    })
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(_compile, "_output_dir", lambda: output)
    monkeypatch.setattr(_compile, "current_platform", lambda: _platform.LinuxPlatform())
    seen = {}

    def fake_compile(entrypoint, *args):
        seen["entrypoint"] = Path(entrypoint)
        seen["args"] = list(args)
        output_arg = next(arg.split("=", 1)[1] for arg in args if arg.startswith("--output-dir="))
        filename = next(arg.split("=", 1)[1] for arg in args if arg.startswith("--output-filename="))
        target = Path(output_arg) / filename
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"nuitka-onefile")
        return True

    monkeypatch.setattr(_compile, "nuitka_interpret_and_compile", fake_compile)
    assert _compile.pack_from_nuitka_onefile() is True

    args = seen["args"]
    assert seen["entrypoint"] == Path("src/my_app")
    assert "--onefile" in args
    assert "--noinclude-unittest-mode=allow" in args
    assert "--standalone" not in args
    assert not any(arg.startswith("--user-package-configuration-file=") for arg in args)
    assert "--python-flag=-m" in args
    assert "--enable-plugins=pyside6" in args
    assert "--lto=no" in args
    portable = output / "portable"
    assert (portable / "my-app_1.2.3.bin").read_bytes() == b"nuitka-onefile"
    assert (portable / "vendor_tools" / "xz.exe").read_bytes() == b"vendor-xz"
    assert (portable / "vendor_tools" / "dd.exe").read_bytes() == b"vendor-dd"
    assert not (portable / "vendor_tools" / "README.md").exists()


def test_nuitka_onefile_embeds_configured_binary_dirs_without_sidecar(conf, monkeypatch, tmp_path):
    output = tmp_path / "output"
    vendor = tmp_path / "vendor_tools"
    vendor.mkdir()
    (tmp_path / "src" / "my_app").mkdir(parents=True)
    (vendor / "dd.exe").write_bytes(b"vendor-dd")
    (vendor / "xz.exe").write_bytes(b"vendor-xz")
    (vendor / "libxz.dll").write_bytes(b"vendor-dll")
    conf.update({
        "project_dir": str(tmp_path),
        "output_dir": str(output),
        "installer": {"vendor_data_dirs": ["vendor_tools"]},
        "nuitka": {"python_flags": ["-m"], "onefile_binary_dirs": {"vendor_tools": "DiskStreamTools"}},
    })
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(_compile, "_output_dir", lambda: output)
    monkeypatch.setattr(_compile, "current_platform", lambda: _platform.WindowsPlatform())
    seen = {}

    def fake_compile(entrypoint, *args):
        seen["args"] = list(args)
        config_arg = next(arg.split("=", 1)[1] for arg in args if arg.startswith("--user-package-configuration-file="))
        config_text = Path(config_arg).read_text(encoding="utf-8")
        stage = Path(entrypoint) / "__pyencase_onefile_payload_0"
        assert (stage / "dd.exe").read_bytes() == b"vendor-dd"
        assert (stage / "xz.exe").read_bytes() == b"vendor-xz"
        assert (stage / "libxz.dll").read_bytes() == b"vendor-dll"
        assert "executable: 'yes'" in config_text
        assert "suffixes:" in config_text and "'dll'" in config_text
        assert config_text.count("dest_path: 'DiskStreamTools'") == 2
        output_arg = next(arg.split("=", 1)[1] for arg in args if arg.startswith("--output-dir="))
        filename = next(arg.split("=", 1)[1] for arg in args if arg.startswith("--output-filename="))
        seen["filename"] = filename
        target = Path(output_arg) / filename
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"windows-onefile")
        return True

    monkeypatch.setattr(_compile, "nuitka_interpret_and_compile", fake_compile)
    assert _compile.pack_from_nuitka_onefile() is True
    portable = output / "portable"
    assert (portable / seen["filename"]).is_file()
    assert not (portable / "vendor_tools").exists()
    assert not (tmp_path / "src" / "my_app" / "__pyencase_onefile_payload_0").exists()
    assert not (portable / "pyencase-onefile-binaries.nuitka-package.config.yml").exists()


def test_nuitka_debug_onefile_embeds_configured_binary_dirs(conf, monkeypatch, tmp_path):
    output = tmp_path / "output"
    vendor = tmp_path / "vendor_tools"
    vendor.mkdir()
    (tmp_path / "src" / "my_app").mkdir(parents=True)
    (vendor / "dd.exe").write_bytes(b"vendor-dd")
    (vendor / "xz.exe").write_bytes(b"vendor-xz")
    (vendor / "liblzma.dll").write_bytes(b"vendor-dll")
    conf.update({
        "project_dir": str(tmp_path),
        "output_dir": str(output),
        "nuitka": {"python_flags": ["-m"], "onefile_binary_dirs": {"vendor_tools": "DiskStreamTools"}},
    })
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(_compile, "_output_dir", lambda: output)
    monkeypatch.setattr(_compile, "current_platform", lambda: _platform.WindowsPlatform())
    seen = {}

    def fake_compile(entrypoint, *args):
        config_arg = next(arg.split("=", 1)[1] for arg in args if arg.startswith("--user-package-configuration-file="))
        stage = Path(entrypoint) / "__pyencase_onefile_payload_0"
        seen["stage_files"] = sorted(path.name for path in stage.iterdir())
        seen["config"] = Path(config_arg).read_text(encoding="utf-8")
        return True

    monkeypatch.setattr(_compile, "nuitka_interpret_and_compile", fake_compile)

    assert _compile.pack_from_nuitka(debug=True) is True
    assert seen["stage_files"] == ["dd.exe", "liblzma.dll", "xz.exe"]
    assert "dest_path: 'DiskStreamTools'" in seen["config"]
    assert not (tmp_path / "src" / "my_app" / "__pyencase_onefile_payload_0").exists()
    assert not (output / "pyencase-onefile-binaries.nuitka-package.config.yml").exists()


def test_nuitka_onefile_preserves_windows_icon_and_console_options(conf, monkeypatch, tmp_path):
    conf["output_dir"] = str(tmp_path / "output")
    monkeypatch.setattr(_compile, "current_platform", lambda: _platform.WindowsPlatform())
    seen = {}

    def fake_compile(entrypoint, *args):
        seen["args"] = list(args)
        output_arg = next(arg.split("=", 1)[1] for arg in args if arg.startswith("--output-dir="))
        filename = next(arg.split("=", 1)[1] for arg in args if arg.startswith("--output-filename="))
        target = Path(output_arg) / filename
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"windows-onefile")
        return True

    monkeypatch.setattr(_compile, "nuitka_interpret_and_compile", fake_compile)
    assert _compile.pack_from_nuitka_onefile() is True
    args = seen["args"]
    assert "--onefile" in args
    assert "--standalone" not in args
    assert any(arg.startswith("--windows-icon-from-ico=") for arg in args)
    assert "--windows-console-mode=disable" in args


def test_nuitka_onefile_rejects_macos(conf, monkeypatch):
    class UnsupportedPlatform:
        name = "macos"

    monkeypatch.setattr(_compile, "current_platform", lambda: UnsupportedPlatform())
    monkeypatch.setattr(_compile, "nuitka_interpret_and_compile", lambda *args: pytest.fail("must not compile"))
    assert _compile.pack_from_nuitka_onefile() is False


######################## ======================== PyInstaller ======================== ########################


@pytest.mark.parametrize("onefile, mode", [(True, "--onefile"), (False, "--onedir")])
def test_pyinstaller_builds_the_package_from_src_path(conf, monkeypatch, tmp_path, onefile, mode):
    "оба режима - одна функция: точка входа и пакет из src_path, всё побочное - в output_dir"

    monkeypatch.setattr(_compile, "current_platform", lambda: _platform.LinuxPlatform())
    seen = []
    monkeypatch.setattr(_compile, "run_tee", lambda command: seen.append(command) or TeeResult(0, ""))

    assert _compile.pack_from_pyinstaller(onefile=onefile)

    command = seen[0]
    assert command[:3] == [sys.executable, "-m", "PyInstaller"]
    assert mode in command
    assert f"--paths={tmp_path / 'src'}" in command
    assert "--collect-all=my_app" in command
    assert command[-1] == str(tmp_path / "src" / "my_app" / "__main__.py")
    assert f"--distpath={tmp_path / 'output'}" in command
    assert any(arg.startswith("--name=my-app_1.2.3") for arg in command), "--name=, не -n= (иначе '=' вошло бы в имя)"


def test_failed_pyinstaller_build_is_reported_as_a_failure(conf, monkeypatch):
    monkeypatch.setattr(_compile, "current_platform", lambda: _platform.LinuxPlatform())
    monkeypatch.setattr(_compile, "run_tee", lambda command: TeeResult(1, "boom"))
    monkeypatch.setattr(_compile, "diagnose_build_failure", lambda output, tool: False)

    assert _compile.pack_from_pyinstaller(onefile=False) is False


def test_macos_builders_receive_native_icon(conf, monkeypatch, tmp_path):
    mac = _platform.MacPlatform()
    monkeypatch.setattr(_compile, "current_platform", lambda: mac)
    calls = []

    def convert(args, *, check, **kwargs):
        assert check
        calls.append(args)
        if args[0] == "/usr/bin/sips":
            assert args[-3] == str(tmp_path / conf["icon"])
            Path(args[-1]).write_bytes(b"png")
        else:
            assert args[0] == "/usr/bin/iconutil"
            assert {p.name for p in Path(args[3]).iterdir()} == {
                f"icon_{size}x{size}{suffix}.png"
                for size in (16, 32, 128, 256, 512) for suffix in ("", "@2x")
            }
            Path(args[-1]).write_bytes(b"icns")

    monkeypatch.setattr(_platform.subprocess, "run", convert)
    assert mac.build_icon(Path("original.icns"), tmp_path) == Path("original.icns")
    assert not calls
    seen = []
    monkeypatch.setattr(_compile, "run_tee", lambda command: seen.extend(command) or TeeResult(0, ""))
    monkeypatch.setattr(_compile, "nuitka_interpret_and_compile", lambda path, *args: seen.extend(args) or True)
    assert _compile.pack_from_pyinstaller(onefile=False)
    assert _compile.pack_from_nuitka(debug=True)
    icon = Path("output/pyencase-app.icns")
    assert icon.read_bytes() == b"icns"
    assert f"--macos-app-icon={icon}" in seen
    assert f"--icon={icon.absolute()}" in seen
    assert conf["icon"] == "design/icon.ico"


######################## ======================== язык установщика ======================== ########################


def iss_script(tmp_path) -> str:
    return _installer._iss_script(tmp_path / "dist", tmp_path / "out", "my-app_1.2.3.exe", "my-app.exe")


@pytest.mark.parametrize(
    "language, line",
    [
        (None, 'Name: "russian"; MessagesFile: "compiler:Languages\\Russian.isl"'),
        ("english", 'Name: "english"; MessagesFile: "compiler:Default.isl"'),
        ("german", 'Name: "german"; MessagesFile: "compiler:Languages\\German.isl"'),
        (
            "BrazilianPortuguese",
            'Name: "brazilianportuguese"; MessagesFile: "compiler:Languages\\BrazilianPortuguese.isl"',
        ),
    ],
)
def test_inno_wizard_language_comes_from_the_config(conf, tmp_path, language, line):
    if language:
        conf["installer"]["language"] = language

    assert line in iss_script(tmp_path).splitlines()


def test_wizard_image_is_opt_in(conf, tmp_path):
    assert "WizardImageFile=" not in iss_script(tmp_path)
    conf["installer"]["wizard_image"] = "design/wizard image.bmp"
    script = iss_script(tmp_path)
    assert f"WizardImageFile={tmp_path / 'design/wizard image.bmp'}" in script.splitlines()
    assert "DisableWelcomePage=no" in script.splitlines()


def test_desktop_icon_task_speaks_the_wizard_language(conf, tmp_path):
    "стандартные сообщения Inno Setup, а не русский текст, зашитый в pyencase"

    script = iss_script(tmp_path)

    assert 'Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"' in script
    assert "Создать значок" not in script


######################## ======================== где лежит пакет ======================== ########################


def test_package_path_is_where_the_installer_puts_the_package(conf, monkeypatch, tmp_path):
    "одно место, где пакет получает имя: и сборка, и flash берут его оттуда"

    monkeypatch.setattr(_installer.platform, "machine", lambda: "x86_64")
    output = tmp_path / "output"

    assert _platform.LinuxPlatform().package_path(output) == output / "my-app_1.2.3_amd64.deb"
    assert _platform.WindowsPlatform().package_path(output) == output / "my-app_1.2.3_setup.exe"
    assert _platform.MacPlatform().package_path(output) == output / "my-app_1.2.3_x86_64.dmg"
    assert "OutputBaseFilename=my-app_1.2.3_setup" in iss_script(tmp_path).splitlines()


######################## ======================== flash ======================== ########################


@pytest.fixture
def built_deb(conf, monkeypatch, tmp_path):
    monkeypatch.setattr(_installer, "current_platform", lambda: _platform.LinuxPlatform())
    monkeypatch.setattr(_installer.platform, "machine", lambda: "x86_64")
    package = tmp_path / "output" / "my-app_1.2.3_amd64.deb"
    package.parent.mkdir()
    package.write_bytes(b"!<arch>" + bytes(1024))
    return package


def test_flash_copies_the_built_package(built_deb, tmp_path):
    usb = tmp_path / "usb"
    usb.mkdir()

    assert _installer.copy_package_to(usb) == 0
    assert (usb / built_deb.name).read_bytes() == built_deb.read_bytes()
    assert sorted(path.name for path in usb.iterdir()) == [built_deb.name], "без остатков .part"


def test_flash_without_a_built_package_says_how_to_get_one(conf, monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(_installer, "current_platform", lambda: _platform.LinuxPlatform())
    usb = tmp_path / "usb"
    usb.mkdir()

    assert _installer.copy_package_to(usb) == 1
    assert "сначала соберите пакет" in capsys.readouterr().out
    assert list(usb.iterdir()) == []


def test_flash_to_a_missing_folder_fails_politely(built_deb, tmp_path, capsys):
    assert _installer.copy_package_to(tmp_path / "нет такой") == 1
    assert "флешка не подключена" in capsys.readouterr().out


######################## ======================== vsix ======================== ########################


def test_vsix_url():
    base = "https://marketplace.visualstudio.com/_apis/public/gallery/publishers/ms-python/vsextensions"

    assert _vsix.vsix_url("ms-python.vscode-pylance") == f"{base}/vscode-pylance/latest/vspackage"
    assert (
        _vsix.vsix_url("ms-python.vscode-pylance", "2025.8.2", "linux-x64")
        == f"{base}/vscode-pylance/2025.8.2/vspackage?targetPlatform=linux-x64"
    )


def test_vsix_rejects_an_id_without_publisher():
    with pytest.raises(ValueError, match="издатель.имя"):
        _vsix.vsix_url("pylance")


def test_vsix_command_works_outside_any_project(monkeypatch, tmp_path, capsys):
    "проект ему не нужен - как и справке/скриншоту"

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(_core, "proj_conf", {})

    assert _cli.run_cli(["vsix", "ms-python.python", "--platform", "win32-x64"]) == 0
    assert "vsextensions/python/latest/vspackage?targetPlatform=win32-x64" in capsys.readouterr().out


######################## ======================== цикл по целям ======================== ########################


def test_each_target_runs_with_its_own_config_and_stops_at_the_first_failure(monkeypatch):
    seen = []
    monkeypatch.setattr(_cli, "set_mod_meta", lambda: seen.append(("stamp", _core.proj_conf["homename"])))
    targets = [{"homename": "a"}, {"homename": "b"}, {"homename": "c"}]

    def step():
        seen.append(("step", _core.proj_conf["homename"]))
        return 1 if _core.proj_conf["homename"] == "b" else 0

    assert _cli._for_each_target(targets, step) == 1
    assert seen == [("stamp", "a"), ("step", "a"), ("stamp", "b"), ("step", "b")], "до c дело не дошло"


def test_packaging_steps_do_not_restamp_the_sources(monkeypatch):
    monkeypatch.setattr(_cli, "set_mod_meta", lambda: pytest.fail("installer/flash исходники не трогают"))

    assert _cli._for_each_target([{"homename": "a"}], lambda: 0, stamp=False) == 0


def test_example_config_documents_the_new_keys():
    example = (Path(_compile.__file__).parent / "example_pyproject.toml").read_text(encoding="utf-8")

    for key in ("python_flags", "plugins", "lto", "company_name", "copyright", "language"):
        assert f"# {key} = " in example, key


def test_dmg_first_launch_note_speaks_the_installer_language(conf, monkeypatch, tmp_path):
    conf["installer"]["language"] = "english"
    app = tmp_path / "output" / "my_app.app"
    (app / "Contents" / "MacOS").mkdir(parents=True)

    def fake_run(command, check):
        if command[0] == "hdiutil":
            Path(command[-1]).write_bytes(b"dmg")

    monkeypatch.setattr(_installer, "run", fake_run)

    _installer._build_dmg(app, tmp_path / "output")

    staging = tmp_path / "output" / "dmg" / "my-app_1.2.3"
    assert "Right-click" in (staging / "First launch.txt").read_text(encoding="utf-8")
    assert not (staging / "Первый запуск.txt").exists()


######################## ======================== переводы Qt ======================== ########################


def test_qt_translations_go_into_the_build_where_qt_looks_for_them(conf):
    """[tool.pyencase.nuitka].qt_translations - каталоги переводов Qt из установленного PySide6
    в сборку (Nuitka сама кладёт их только с QtWebEngine); нет настройки - ничего"""

    assert _compile.qt_translation_files() == []

    conf["nuitka"] = {"qt_translations": ["qtbase_ru", "нет_такого"]}
    files = _compile.qt_translation_files()

    assert len(files) == 1
    source, dest = files[0].removeprefix("--include-data-files=").split("=")
    assert Path(source).name == "qtbase_ru.qm" and Path(source).is_file()
    assert dest == "PySide6/Qt/translations/qtbase_ru.qm"


def test_windows_pyside6_build_includes_system_icu_forwarder(conf, monkeypatch, tmp_path):
    """PySide6 6.12 Qt6Core.dll импортирует системный icuuc.dll, которого нет в wheel и WinPE."""

    system32 = tmp_path / "System32"
    system32.mkdir()
    (system32 / "icuuc.dll").write_bytes(b"icu")
    monkeypatch.setenv("SystemRoot", str(tmp_path))
    monkeypatch.setattr(_compile, "current_platform", lambda: _platform.WindowsPlatform())

    args = _compile.windows_pyside6_runtime_files()
    assert len(args) == 1
    source, dest = args[0].removeprefix("--include-data-files=").split("=")
    assert Path(source) == system32 / "icuuc.dll"
    assert dest == "icuuc.dll"

    conf["dependencies"] = ["requests"]
    assert _compile.windows_pyside6_runtime_files() == []

    conf["dependencies"] = ["PySide6>=6.8"]
    monkeypatch.setattr(_compile, "current_platform", lambda: _platform.LinuxPlatform())
    assert _compile.windows_pyside6_runtime_files() == []

    monkeypatch.setattr(_compile, "current_platform", lambda: _platform.WindowsPlatform())
    (system32 / "icuuc.dll").unlink()
    assert _compile.windows_pyside6_runtime_files() == []


######################## ======================== свежая сборка ======================== ########################


def _project(tmp_path, conf):
    "исходники проекта my_app во временной папке - то, по чему считается отпечаток"

    package = tmp_path / "src" / "my_app"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text('__version__ = "1.2.3"\n__last_build_datetime__ = "вчера"\n')
    (package / "main.py").write_text("print(1)\n")
    (tmp_path / "pyproject.toml").write_text("[project]\nname = 'my-app'\n")
    conf["project_dir"] = str(tmp_path)
    return package


def test_fingerprint_ignores_the_build_stamp_but_not_the_sources(conf, tmp_path):
    "штамп сборки в __init__.py переписывает каждая сборка - он отпечаток не меняет; код - меняет"

    package = _project(tmp_path, conf)
    first = _compile.build_fingerprint(["--lto=yes"])

    (package / "__init__.py").write_text('__version__ = "1.2.3"\n__last_build_datetime__ = "сегодня"\n')
    assert _compile.build_fingerprint(["--lto=yes"]) == first

    (package / "main.py").write_text("print(2)\n")
    assert _compile.build_fingerprint(["--lto=yes"]) != first
    assert _compile.build_fingerprint(["--lto=no"]) != _compile.build_fingerprint(["--lto=yes"])


def test_make_reuses_a_fresh_build_and_build_always_compiles(conf, tmp_path, monkeypatch):
    """make после упавшей упаковки (не было Inno Setup) не компилирует заново, если ничего не
    менялось; правка кода - компилирует; прерванная сборка свежей не считается"""

    package = _project(tmp_path, conf)
    compiled = []

    def fake_nuitka(path, *args):
        compiled.append(args)
        _core._dist_dir().mkdir(parents=True, exist_ok=True)
        return True

    monkeypatch.setattr(_compile, "nuitka_interpret_and_compile", fake_nuitka)
    monkeypatch.setattr(_compile, "nuitka_plugins", lambda: [])

    assert _compile.pack_from_nuitka(reuse_fresh=True)
    assert _compile.pack_from_nuitka(reuse_fresh=True)
    assert len(compiled) == 1, "второй make - та же сборка, без компиляции"

    assert _compile.pack_from_nuitka()
    assert len(compiled) == 2, "build - собирает всегда"

    (package / "main.py").write_text("print(3)\n")
    assert _compile.pack_from_nuitka(reuse_fresh=True)
    assert len(compiled) == 3, "код поменялся - собираем"

    monkeypatch.setattr(_compile, "nuitka_interpret_and_compile", lambda path, *args: False)
    assert not _compile.pack_from_nuitka()
    assert not _compile._fingerprint_path().exists(), "упавшая сборка свежей не считается"
