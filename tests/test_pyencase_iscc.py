"""
_installer.py::_find_iscc - поиск компилятора Inno Setup. Живой сбой
2026-09-24: Inno Setup 7 установлен, а pyencase его "не видел" - искалась ровно
'Inno Setup 6'. Реестр и файловая система подменяются, чтобы тест не зависел от того,
что реально стоит на машине (и работал на любой ОС).
"""

from pathlib import Path

import pytest

from pyencase import _installer


@pytest.fixture
def machine(monkeypatch, tmp_path):
    "чистая 'Windows': пустые Program Files/LocalAppData, ISCC нет в PATH, реестр пуст"

    program_files = tmp_path / "Program Files"
    program_files_x86 = tmp_path / "Program Files (x86)"
    local_app_data = tmp_path / "AppData" / "Local"
    for folder in (program_files, program_files_x86, local_app_data / "Programs"):
        folder.mkdir(parents=True)

    for name in ("ProgramFiles", "ProgramFiles(x86)", "ProgramW6432", "LocalAppData", "PYENCASE_ISCC"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("ProgramFiles", str(program_files))
    monkeypatch.setenv("ProgramFiles(x86)", str(program_files_x86))
    monkeypatch.setenv("LocalAppData", str(local_app_data))
    monkeypatch.setenv("PATH", str(tmp_path / "empty-path"))
    monkeypatch.setattr(_installer, "_iscc_from_registry", lambda: [])

    return {"pf": program_files, "pf86": program_files_x86, "local": local_app_data / "Programs"}


def install(folder: Path) -> Path:
    folder.mkdir(parents=True)
    exe = folder / "ISCC.exe"
    exe.write_text("")
    exe.chmod(0o755)
    # исполняемый бит - иначе shutil.which на POSIX не считает файл командой
    return exe


def test_inno_setup_7_is_found(machine):
    "исходный сбой: установлен Inno Setup 7, искалась только 6"

    exe = install(machine["pf"] / "Inno Setup 7")

    assert _installer._find_iscc() == exe


def test_inno_setup_6_still_works(machine):
    exe = install(machine["pf86"] / "Inno Setup 6")

    assert _installer._find_iscc() == exe


def test_the_newest_version_wins_when_several_are_installed(machine):
    install(machine["pf86"] / "Inno Setup 6")
    newest = install(machine["pf"] / "Inno Setup 7")

    assert _installer._find_iscc() == newest


def test_versions_are_compared_as_numbers_not_strings(machine):
    install(machine["pf"] / "Inno Setup 9")
    newest = install(machine["pf"] / "Inno Setup 10")

    assert _installer._find_iscc() == newest, "10 новее 9, хотя строка '10' < '9'"


def test_per_user_install_from_winget_is_found(machine):
    "winget install JRSoftware.InnoSetup без прав администратора ставит в LocalAppData\\Programs"

    exe = install(machine["local"] / "Inno Setup 7")

    assert _installer._find_iscc() == exe


def test_registry_entry_is_used_for_a_custom_install_location(machine, monkeypatch, tmp_path):
    "Inno Setup поставлен вообще не в стандартную папку - его выдаёт только запись в реестре"

    exe = install(tmp_path / "D-drive" / "Tools" / "InnoSetup")
    monkeypatch.setattr(_installer, "_iscc_from_registry", lambda: [exe])

    assert _installer._find_iscc() == exe


def test_iscc_on_path_wins(machine, monkeypatch, tmp_path):
    install(machine["pf"] / "Inno Setup 7")
    on_path = install(tmp_path / "bin")
    monkeypatch.setenv("PATH", str(tmp_path / "bin"))

    assert _installer._find_iscc() == on_path


def test_explicit_path_wins_over_everything(machine, monkeypatch, tmp_path):
    install(machine["pf"] / "Inno Setup 7")
    chosen = install(tmp_path / "chosen")
    monkeypatch.setenv("PYENCASE_ISCC", str(chosen))

    assert _installer._find_iscc() == chosen


def test_explicit_path_that_does_not_exist_is_an_error_not_a_silent_fallback(machine, monkeypatch, tmp_path):
    install(machine["pf"] / "Inno Setup 7")
    monkeypatch.setenv("PYENCASE_ISCC", str(tmp_path / "nope" / "ISCC.exe"))

    with pytest.raises(FileNotFoundError, match="PYENCASE_ISCC"):
        _installer._find_iscc()


def test_a_folder_without_iscc_is_not_a_hit(machine):
    (machine["pf"] / "Inno Setup 7").mkdir()

    with pytest.raises(FileNotFoundError, match="PYENCASE_ISCC"):
        _installer._find_iscc()


def test_not_found_message_says_where_it_looked_and_how_to_point_at_it(machine):
    with pytest.raises(FileNotFoundError) as caught:
        _installer._find_iscc()

    text = str(caught.value)
    assert "PATH" in text and "реестре" in text and "PYENCASE_ISCC" in text
