"""
_preflight.py и _ui.py::_run_qt_tool - проверка "всё ли есть для сборки" ДО
долгой компиляции, разбор упавшей сборки, отчёт doctor и молчаливо-упавшие Qt-инструменты.
"""

import pytest

from pyencase import _core, _diag, _env, _preflight, _sysdeps, _ui
from pyencase._console import EXIT_RESTART, RestartRequested
from pyencase._diag import HealFailed
from pyencase._preflight import Item


@pytest.fixture(autouse=True)
def project(monkeypatch, tmp_path):
    "проект во временной папке, у которого есть и [tool.pyencase.installer], и convert_ui; память 'уже пробовали' чистая"

    monkeypatch.delenv(_diag.STATE_ENV, raising=False)
    monkeypatch.setattr(_diag, "_tried_in_memory", set())
    conf = {
        "project_dir": str(tmp_path),
        "installer": {},
        "convert_ui": {"design": "src/ui"},
        "output_dir": str(tmp_path / "output"),
    }
    monkeypatch.setattr(_core, "proj_conf", conf)
    return conf


def healthy(monkeypatch):
    "все проверки проходят - как на полностью готовой машине"

    for name in ("check_compiler", "check_patchelf", "check_python_headers", "check_packaging_tool"):
        monkeypatch.setattr(_preflight, name, lambda name=name: Item(name, True, "ok"))
    monkeypatch.setattr(_preflight, "check_module", lambda module, purpose: Item(f"пакет {module}", True))
    monkeypatch.setattr(_preflight, "check_disk", lambda path: Item("место на диске", True, "50 ГБ"))
    monkeypatch.setattr(_preflight, "check_ui_tools", lambda conf, designer=False: [])
    monkeypatch.setattr(_env, "env_state", lambda root, package_dir: "")


######################## ======================== что проверять перед какой командой ======================== ########################


def names(items):
    return [item.name for item in items]


def test_make_checks_the_compiler_the_packager_and_the_disk_before_the_long_compile(monkeypatch, project):
    healthy(monkeypatch)

    found = names(_preflight.items_for("make", [project]))

    assert "check_compiler" in found and "check_patchelf" in found and "check_python_headers" in found
    assert "check_packaging_tool" in found, (
        "dpkg-deb нужен только в конце, но узнавать об его отсутствии через полчаса компиляции поздно"
    )
    assert "пакет nuitka" in found and "место на диске" in found


def test_installer_alone_needs_only_the_packaging_tool(monkeypatch, project):
    healthy(monkeypatch)

    assert names(_preflight.items_for("installer", [project])) == ["check_packaging_tool"]


def test_a_project_without_installer_section_is_not_asked_for_a_packager(monkeypatch, project):
    healthy(monkeypatch)
    del project["installer"]

    assert "check_packaging_tool" not in names(_preflight.items_for("make", [project]))


def test_pyinstaller_needs_pyinstaller_not_nuitka(monkeypatch, project):
    healthy(monkeypatch)

    found = names(_preflight.items_for("make_pyinstaller", [project]))

    assert "пакет PyInstaller" in found and "пакет nuitka" not in found


def test_simple_commands_need_no_checks(monkeypatch, project):
    healthy(monkeypatch)

    assert _preflight.items_for("upgrade", [project]) == []


######################## ======================== отдельные проверки ======================== ########################


def test_missing_compiler_is_a_system_package_problem(monkeypatch):
    monkeypatch.setattr(_preflight.sys, "platform", "linux")
    monkeypatch.setattr(_sysdeps, "which_any", lambda *names: None)

    item = _preflight.check_compiler()

    assert not item.ok and item.system_package == "compiler"


def test_patchelf_is_only_required_on_linux(monkeypatch):
    monkeypatch.setattr(_preflight.sys, "platform", "win32")
    assert _preflight.check_patchelf().ok

    monkeypatch.setattr(_preflight.sys, "platform", "linux")
    monkeypatch.setattr(_preflight.shutil, "which", lambda name: None)
    assert not _preflight.check_patchelf().ok


def test_missing_python_package_is_an_environment_problem_not_a_system_one(monkeypatch):
    monkeypatch.setattr(_preflight.importlib.util, "find_spec", lambda name: None)

    item = _preflight.check_module("nuitka", "компилятор")

    assert not item.ok and item.resync and not item.system_package


def test_disk_space_blocks_when_critical_and_warns_when_tight(monkeypatch, tmp_path):
    class Usage:
        def __init__(self, free_gib):
            self.free = int(free_gib * _preflight.GIB)

    monkeypatch.setattr(_preflight.shutil, "disk_usage", lambda path: Usage(0.3))
    assert not _preflight.check_disk(tmp_path).ok

    monkeypatch.setattr(_preflight.shutil, "disk_usage", lambda path: Usage(3))
    tight = _preflight.check_disk(tmp_path)
    assert tight.ok and tight.warn

    monkeypatch.setattr(_preflight.shutil, "disk_usage", lambda path: Usage(40))
    roomy = _preflight.check_disk(tmp_path)
    assert roomy.ok and not roomy.warn


def test_ui_tools_are_only_checked_when_the_project_converts_ui(monkeypatch):
    monkeypatch.setattr(_core, "_find_console_script", lambda name: None)

    assert _preflight.check_ui_tools({}) == []

    items = _preflight.check_ui_tools({"convert_ui": {"a": "b"}})
    assert names(items) == ["pyside6-uic", "pyside6-rcc"] and all(item.resync for item in items)


######################## ======================== предсборочная проверка ======================== ########################


def test_preflight_lets_a_ready_machine_start(monkeypatch, project):
    healthy(monkeypatch)

    assert _preflight.preflight("make", [project]) is None


def test_missing_system_package_without_a_terminal_stops_with_the_install_command(monkeypatch, project, capsys):
    healthy(monkeypatch)
    monkeypatch.setattr(
        _preflight, "check_patchelf", lambda: Item("patchelf", False, "не найден", system_package="patchelf")
    )
    monkeypatch.setattr(_sysdeps, "package_manager", lambda: "apt")
    monkeypatch.setattr(_sysdeps, "is_interactive", lambda: False)
    monkeypatch.setattr(_sysdeps.os, "geteuid", lambda: 0, raising=False)

    assert _preflight.preflight("make", [project]) == 1

    out = capsys.readouterr().out
    assert "не хватает системных пакетов" in out and "apt-get install -y patchelf" in out


def test_installing_the_missing_package_asks_for_a_restart(monkeypatch, project):
    healthy(monkeypatch)
    monkeypatch.setattr(
        _preflight, "check_patchelf", lambda: Item("patchelf", False, "не найден", system_package="patchelf")
    )
    installed = []
    monkeypatch.setattr(_sysdeps, "offer_install", lambda missing, why="": installed.append(missing) or True)

    assert _preflight.preflight("make", [project]) == EXIT_RESTART
    assert installed == [["patchelf"]]


def test_several_missing_packages_are_offered_in_one_go(monkeypatch, project):
    healthy(monkeypatch)
    monkeypatch.setattr(
        _preflight, "check_compiler", lambda: Item("компилятор", False, "нет", system_package="compiler")
    )
    monkeypatch.setattr(_preflight, "check_patchelf", lambda: Item("patchelf", False, "нет", system_package="patchelf"))
    asked = []
    monkeypatch.setattr(_sysdeps, "offer_install", lambda missing, why="": asked.append(sorted(missing)) or True)

    _preflight.preflight("make", [project])

    assert asked == [["compiler", "patchelf"]], "один вопрос 'поставить?' на всё, а не по вопросу на пакет"


def test_incomplete_environment_is_marked_stale_and_restarted(monkeypatch, project, tmp_path):
    healthy(monkeypatch)
    monkeypatch.setattr(
        _preflight, "check_module", lambda module, purpose: Item(f"пакет {module}", False, "нет", resync=True)
    )
    (tmp_path / ".venv").mkdir()
    (tmp_path / ".venv" / _env.STAMP_NAME).write_text("stamp")

    assert _preflight.preflight("make", [project]) == EXIT_RESTART
    assert not (tmp_path / ".venv" / _env.STAMP_NAME).exists(), (
        "штамп снят - при перезапуске uv sync доустановит недостающее"
    )


def test_a_healed_and_an_unhealable_problem_together_report_failure(monkeypatch, project):
    healthy(monkeypatch)
    monkeypatch.setattr(_preflight, "check_patchelf", lambda: Item("patchelf", False, "нет", system_package="patchelf"))
    monkeypatch.setattr(_preflight, "check_disk", lambda path: Item("место на диске", False, "0.1 ГБ"))
    monkeypatch.setattr(_sysdeps, "offer_install", lambda missing, why="": True)

    assert _preflight.preflight("make", [project]) == 1, "неисправимое не должно потеряться за исправленным"


######################## ======================== разбор упавшей сборки ======================== ########################

NO_COMPILER = "FATAL: Error, cannot locate suitable C compiler. You have the following options:\n"
BROKEN_COMPILER = "/bin/g++: command not found\nscons: *** [static_src/MainProgram.o] Error 127\nFATAL: Failed unexpectedly in Scons C backend compilation.\n"
NO_PATCHELF = "FATAL: Error, standalone mode on Linux requires 'patchelf' - not found. Install it.\n"
NO_HEADERS = "/usr/include/x.c:1:10: fatal error: Python.h: No such file or directory\n"
NO_NUITKA = "/home/u/.venv/bin/python: No module named nuitka\n"
OUT_OF_MEMORY = "cc1: out of memory allocating 1234 bytes\ngcc: fatal error: Killed signal terminated program cc1\n"


@pytest.mark.parametrize(
    "output, package",
    [
        (NO_COMPILER, "compiler"),
        (BROKEN_COMPILER, "compiler"),
        (NO_PATCHELF, "patchelf"),
        (NO_HEADERS, "python-headers"),
    ],
)
def test_a_build_that_died_on_a_missing_tool_offers_to_install_it_and_restarts(monkeypatch, output, package):
    asked = []
    monkeypatch.setattr(_sysdeps, "offer_install", lambda missing, why="": asked.append(missing) or True)

    with pytest.raises(RestartRequested):
        _preflight.diagnose_build_failure(output)

    assert asked == [[package]]


def test_a_build_that_lost_nuitka_marks_the_environment_stale(monkeypatch, tmp_path):
    (tmp_path / ".venv").mkdir()
    (tmp_path / ".venv" / _env.STAMP_NAME).write_text("stamp")

    with pytest.raises(RestartRequested):
        _preflight.diagnose_build_failure(NO_NUITKA)

    assert not (tmp_path / ".venv" / _env.STAMP_NAME).exists()


def test_an_unrecognised_build_failure_shows_the_tail_and_the_log(capsys):
    output = "\n".join(f"строка {number}" for number in range(40)) + "\nзагадочная ошибка компоновщика\n"

    assert _preflight.diagnose_build_failure(output) is False

    out = capsys.readouterr().out
    assert "завершилась с ошибкой" in out and "загадочная ошибка компоновщика" in out and "строка 5" not in out


def test_out_of_memory_suggests_fewer_parallel_jobs(capsys):
    assert _preflight.diagnose_build_failure(OUT_OF_MEMORY) is False

    assert "--jobs" in capsys.readouterr().out


def test_a_declined_install_after_a_failed_build_reports_instead_of_restarting(monkeypatch, capsys):
    def declined(missing, why=""):
        raise HealFailed("Установка системных пакетов отклонена", ["Выполни вручную: sudo apt-get install -y patchelf"])

    monkeypatch.setattr(_sysdeps, "offer_install", declined)

    assert _preflight.diagnose_build_failure(NO_PATCHELF, "Nuitka") is False

    assert "apt-get install -y patchelf" in capsys.readouterr().out


######################## ======================== doctor ======================== ########################


def test_doctor_reports_a_ready_machine_with_exit_code_0(monkeypatch, project, capsys):
    healthy(monkeypatch)
    monkeypatch.setattr(_preflight, "_reachable", lambda host, port: "")

    assert _preflight.run_doctor([project]) == 0

    assert "Всё готово к сборке" in capsys.readouterr().out


def test_doctor_lists_problems_and_the_command_to_fix_them(monkeypatch, project, capsys):
    healthy(monkeypatch)
    monkeypatch.setattr(
        _preflight, "check_patchelf", lambda: Item("patchelf", False, "не найден", system_package="patchelf")
    )
    monkeypatch.setattr(_preflight, "_reachable", lambda host, port: "")
    monkeypatch.setattr(_sysdeps, "package_manager", lambda: "apt")
    monkeypatch.setattr(_sysdeps.os, "geteuid", lambda: 0, raising=False)

    assert _preflight.run_doctor([project]) == 1

    out = capsys.readouterr().out
    assert "✗ patchelf" in out and "apt-get install -y patchelf" in out


def test_doctor_treats_an_unreachable_host_as_a_warning_not_a_failure(monkeypatch, project, capsys):
    "полностью установленное окружение собирается и без сети - она нужна лишь для скачивания"

    healthy(monkeypatch)
    monkeypatch.setattr(_preflight, "_reachable", lambda host, port: "timed out")

    assert _preflight.run_doctor([project]) == 0

    assert "! pypi.org:443" in capsys.readouterr().out


######################## ======================== Qt-инструменты (_ui) ======================== ########################


def test_qt_tool_that_is_missing_marks_the_environment_stale_and_restarts(monkeypatch, tmp_path):
    (tmp_path / ".venv").mkdir()
    (tmp_path / ".venv" / _env.STAMP_NAME).write_text("stamp")
    monkeypatch.setattr(_ui, "_find_console_script", lambda name: None)

    with pytest.raises(RestartRequested):
        _ui._run_qt_tool("pyside6-rcc", ["a.qrc"])

    assert not (tmp_path / ".venv" / _env.STAMP_NAME).exists()


def test_qt_tool_that_is_still_missing_after_a_restart_stops_with_a_diagnosis(monkeypatch, capsys):
    monkeypatch.setattr(_ui, "_find_console_script", lambda name: None)

    with pytest.raises(RestartRequested):
        _ui._run_qt_tool("pyside6-rcc", ["a.qrc"])

    with pytest.raises(SystemExit) as caught:
        _ui._run_qt_tool("pyside6-rcc", ["a.qrc"])

    assert caught.value.code == 1
    assert "уже пробовали" in capsys.readouterr().out


def test_qt_tool_failure_shows_its_output_and_does_not_blame_the_environment(monkeypatch, tmp_path, capsys):
    """раньше run(...) выбрасывали: битый .ui молча оставлял устаревший ui_*.py, а собранное
    приложение падало на старте с AttributeError. Виноват тут входной файл - пересинхронизация
    не поможет, и штамп окружения трогать нельзя"""

    class Failed:
        returncode = 1
        output = "a.ui: Invalid XML at line 3\n"

    (tmp_path / ".venv").mkdir()
    (tmp_path / ".venv" / _env.STAMP_NAME).write_text("stamp")
    monkeypatch.setattr(_ui, "_find_console_script", lambda name: "/venv/bin/" + name)
    monkeypatch.setattr(_ui, "run_tee", lambda command, **kwargs: Failed)

    with pytest.raises(SystemExit):
        _ui._run_qt_tool("pyside6-uic", ["a.ui", "-o", "ui_a.py"])

    assert "Invalid XML at line 3" in capsys.readouterr().out
    assert (tmp_path / ".venv" / _env.STAMP_NAME).exists()


def test_qt_tool_success_returns_quietly(monkeypatch):
    class Done:
        returncode = 0
        output = ""

    monkeypatch.setattr(_ui, "_find_console_script", lambda name: "/venv/bin/" + name)
    monkeypatch.setattr(_ui, "run_tee", lambda command, **kwargs: Done)

    _ui._run_qt_tool("pyside6-uic", ["a.ui", "-o", "ui_a.py"])
