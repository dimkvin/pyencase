"""
display_name в [tool.pyencase] - видимое пользователю имя (ярлыки инсталлятора, пункт меню,
мастер установки), отдельное от homename (папка установки, exe, AppId - от них зависит
обновление уже установленных версий). Инсталлятор Inno Setup здесь не запускается - проверяется
текст .iss, который ему отдаётся.
"""

import subprocess

import pytest

from pyencase import _core, _installer

DISPLAY = "Моё приложение"


@pytest.fixture
def conf(monkeypatch, tmp_path):
    "проект с installer-секцией и видимым именем, отличным от homename"

    config = {
        "homename": "my-app",
        "display_name": DISPLAY,
        "modname": "my_app",
        "src_path": "src",
        "version": "1.2.3",
        "icon": str(tmp_path / "icon.ico"),
        "installer": {"vendor_org": "MyCompany", "app_id_guid": "19BF03D0-B9B3-4C90-8509-FE4E0AA7B82F"},
    }
    monkeypatch.setattr(_core, "proj_conf", config)
    return config


def iss(tmp_path) -> str:
    return _installer._iss_script(tmp_path / "dist", tmp_path / "out", "my-app_1.2.3.exe", "my-app.exe")


def lines(text: str) -> list[str]:
    return text.splitlines()


######################## ======================== display_name() ======================== ########################


def test_display_name_is_the_configured_one(conf):
    assert _core.display_name() == DISPLAY


def test_without_display_name_it_falls_back_to_homename(conf):
    "проект без ключа ведёт себя как раньше - никаких перемен для тех, кому видимое имя не нужно"

    del conf["display_name"]

    assert _core.display_name() == "my-app"


######################## ======================== Inno Setup ======================== ########################


def test_shortcuts_and_wizard_use_the_display_name(conf, tmp_path):
    script = iss(tmp_path)

    assert f"AppName={DISPLAY}" in lines(script)
    assert f"DefaultGroupName={DISPLAY}" in lines(script)
    assert f'Name: "{{autodesktop}}\\{DISPLAY}"; Filename: "{{app}}\\my-app.exe"; Tasks: desktopicon' in script
    assert f'Name: "{{group}}\\{DISPLAY}"; Filename: "{{app}}\\my-app.exe"' in script


def test_install_folder_exe_and_app_id_stay_on_homename(conf, tmp_path):
    "от них зависит обновление уже установленных версий - видимое имя их трогать не должно"

    script = iss(tmp_path)

    assert "DefaultDirName={autopf}\\MyCompany\\my-app" in lines(script)
    assert "OutputBaseFilename=my-app_1.2.3_setup" in lines(script)
    assert "AppId={{19BF03D0-B9B3-4C90-8509-FE4E0AA7B82F}}" in lines(script), (
        "строка AppId не менялась - от неё зависит обновление"
    )
    assert "Source: " in script and "my-app.exe" in script


def test_no_cleanup_of_old_shortcuts(conf, tmp_path):
    """чистку ярлыков прежних установок не делаем (по прямой просьбе: продукт ещё почти не
    разошёлся, ищущий чужие имена [InstallDelete] - лишний риск задеть чужое): в скрипте только
    стирание своей папки установки"""

    script = iss(tmp_path)

    assert ".lnk" not in script and "UsePreviousGroup" not in script
    assert 'Type: filesandordirs; Name: "{app}"' in script


def test_without_display_name_shortcuts_keep_the_homename(conf, tmp_path):
    del conf["display_name"]

    script = iss(tmp_path)

    assert "AppName=my-app" in lines(script)
    assert 'Name: "{autodesktop}\\my-app"; Filename' in script


def test_special_characters_of_the_name_are_escaped_for_inno(conf, tmp_path):
    "'{' - начало константы Inno (удваивается), '\"' внутри кавычек - тоже; в неквотированной директиве кавычки не трогаем"

    conf["display_name"] = 'Панель {main} "Э"'

    script = iss(tmp_path)

    assert 'AppName=Панель {{main} "Э"' in lines(script)
    assert 'Name: "{autodesktop}\\Панель {{main} ""Э"""; Filename' in script


def test_script_is_written_with_a_bom_so_cyrillic_survives(conf, tmp_path, monkeypatch):
    """Inno Setup читает скрипт как UTF-8 только по BOM; без него - в кодовой странице системы, и
    имя ярлыка стало бы кракозябрами"""

    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "my-app_1.2.3.exe").write_text("")
    monkeypatch.setattr(_installer, "_find_iscc", lambda: tmp_path / "ISCC.exe")
    seen = []
    monkeypatch.setattr(
        _installer, "run", lambda command, **kwargs: seen.append(command) or subprocess.CompletedProcess(command, 0)
    )

    _installer._build_windows_installer(dist, tmp_path / "out")

    raw = (tmp_path / "out" / "installer.iss").read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")
    assert DISPLAY in raw.decode("utf-8-sig")
    assert seen and seen[0][1].endswith("installer.iss")


######################## ======================== Linux ======================== ########################


def test_desktop_entry_shows_the_display_name(tmp_path):
    _installer._write_desktop_entry(tmp_path, "my-app", DISPLAY, tmp_path / "icon.png", "MyCompany")

    entry = (tmp_path / "usr" / "share" / "applications" / "my-app.desktop").read_text(encoding="utf-8")

    assert f"Name={DISPLAY}\n" in entry
    assert "Exec=/usr/bin/my-app\n" in entry, "запускается по-прежнему по имени пакета"


######################## ======================== проставление в исходники ======================== ########################


def make_module(tmp_path, monkeypatch):
    package = tmp_path / "src" / "my_app"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text(
        '"""док"""\n\n__version__ = "0.0.0"\n__display_name__ = "старое"\n__last_buld_datetime__ = "давно"\n\nfrom .app import X\n',
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)
    return package / "__init__.py"


def test_build_stamps_the_display_name_into_the_package(conf, tmp_path, monkeypatch):
    "приложение читает заголовок оттуда же, откуда __version__ - имя в окнах и на ярлыке одно и то же"

    init = make_module(tmp_path, monkeypatch)

    _core.set_mod_meta()

    text = init.read_text(encoding="utf-8")
    assert f'__display_name__ = "{DISPLAY}"' in text
    assert '__version__ = "1.2.3"' in text
    assert '__last_build_datetime__ = "' in text
    assert "__last_buld_datetime__" not in text, "прежнее имя с опечаткой заменяется правильным"
    assert "старое" not in text and "from .app import X" in text


def test_stamped_name_survives_quotes_and_backslashes(conf, tmp_path, monkeypatch):
    conf["display_name"] = 'Имя "в кавычках" и \\ слэш'
    init = make_module(tmp_path, monkeypatch)

    _core.set_mod_meta()

    namespace = {}
    exec(compile(init.read_text(encoding="utf-8").split("from .app")[0], "init", "exec"), namespace)
    assert namespace["__display_name__"] == 'Имя "в кавычках" и \\ слэш', "получился валидный python-литерал"


def test_build_without_display_name_leaves_the_package_line_alone(conf, tmp_path, monkeypatch):
    del conf["display_name"]
    init = make_module(tmp_path, monkeypatch)

    _core.set_mod_meta()

    assert '__display_name__ = "старое"' in init.read_text(encoding="utf-8")
