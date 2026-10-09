"""
Ассоциации файлов ([tool.pyencase.installer].file_associations): какие файлы открывает
приложение - двойным щелчком (default) или только через "Открыть с помощью". Установщики
здесь не запускаются - проверяется то, что им отдаётся (.iss, .desktop, MIME-XML).
"""

import re

import pytest

from pyencase import _core, _installer

ASSOCIATIONS = [
    {"extension": ".vcbl", "name": "Журнал аварий", "default": True},
    {"extension": ".db", "name": "Конфигурация"},
]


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
            "file_associations": ASSOCIATIONS,
        },
    }
    monkeypatch.setattr(_core, "proj_conf", config)
    return config


def test_associations_are_read_with_defaults(conf):
    "name по умолчанию - видимое имя, default по умолчанию - только «Открыть с помощью»"

    conf["installer"]["file_associations"] = [{"extension": ".x"}]

    assert _installer.file_associations() == [_installer.FileAssociation(".x", "Моё приложение", False)]


def test_no_associations_no_registry(conf):
    del conf["installer"]["file_associations"]

    assert _installer._file_association_iss("my-app", "my-app.exe") == ("", "")


def test_windows_default_association_owns_the_extension(conf):
    "default - ProgID значением самого расширения (двойной щелчок); остальные - только в списке выбора"

    changes, registry = _installer._file_association_iss("my-app", "my-app.exe")
    lines = registry.splitlines()

    assert changes == "ChangesAssociations=yes\n"
    assert any(r'"Software\Classes\.vcbl\OpenWithProgids"' in line and "my-app_vcbl" in line for line in lines)
    assert any(r'"Software\Classes\.db\OpenWithProgids"' in line and "my-app_db" in line for line in lines)
    owners = [line for line in lines if re.match(r'Root: HKA; Subkey: "Software\\Classes\\\.\w+";', line)]
    assert owners == [
        r'Root: HKA; Subkey: "Software\Classes\.vcbl"; ValueType: string; ValueName: ""; '
        r'ValueData: "my-app_vcbl"; Flags: uninsdeletevalue'
    ], ".db общее - его обработчик по умолчанию не трогаем"
    assert any('ValueData: "Журнал аварий"' in line for line in lines)


def test_linux_desktop_entry_and_mime_types_cover_every_association(conf, tmp_path):
    associations = _installer.file_associations()
    mime_types = [_installer._mime_type("my-app", association) for association in associations]

    _installer._write_desktop_entry(
        tmp_path, "my-app", "Моё приложение", tmp_path / "icon.png", "MyCompany", mime_types
    )
    _installer._write_mime_package_xml(tmp_path, "my-app", associations)

    entry = (tmp_path / "usr/share/applications/my-app.desktop").read_text(encoding="utf-8")
    xml = (tmp_path / "usr/share/mime/packages/my-app.xml").read_text(encoding="utf-8")
    assert "Exec=/usr/bin/my-app %f\n" in entry
    assert "MimeType=application/x-my-app-vcbl;application/x-my-app-db;\n" in entry
    assert '<mime-type type="application/x-my-app-vcbl">' in xml and '<glob pattern="*.vcbl"/>' in xml
    assert '<mime-type type="application/x-my-app-db">' in xml and "<comment>Конфигурация</comment>" in xml
