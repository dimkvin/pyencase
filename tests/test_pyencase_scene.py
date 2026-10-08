"""
_scene.py - сценарий окон (см. её докстринг). Отдельным процессом, как и скриншот: у
инструмента своя QApplication, а вторую в процессе, где Qt-приложение уже живёт, Qt
поднять не даёт. Нужен PySide6 - без него тесты пропускаются.
"""

import os
import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("PySide6")

PACKAGE_DIR = Path(__file__).resolve().parents[1]


def _run_scene(scenario_text: str, tmp_path: Path, *args: str):
    "сценарий из текста - файлом в tmp_path; запуск файлом _scene.py, вывод - в utf-8 (см. test_pyencase_screenshot)"

    scenario = tmp_path / "scenario.py"
    scenario.write_text(scenario_text, encoding="utf-8")
    return subprocess.run(
        [sys.executable, str(PACKAGE_DIR / "_scene.py"), str(scenario), "--out", str(tmp_path / "out"), *args],
        cwd=PACKAGE_DIR,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env={**os.environ, "PYTHONIOENCODING": "utf-8"},
        timeout=30,
    )


def test_scene_clicks_takes_shots_and_describes_the_window(tmp_path):
    "щелчок доходит до кнопки, снимок - в --out, описание окна и аргументы сценария - в выводе"

    result = _run_scene(
        "def run(stage):\n"
        "    from PySide6.QtWidgets import QPushButton\n"
        "    button = QPushButton('Нажми')\n"
        "    clicks = []\n"
        "    button.clicked.connect(lambda: clicks.append(1))\n"
        "    button.resize(200, 60)\n"
        "    button.show()\n"
        "    stage.click(button)\n"
        "    stage.shot(button, 'кнопка')\n"
        "    stage.note('щелчков', len(clicks), 'аргументы', stage.args)\n"
        "    stage.note(stage.describe(button))\n",
        tmp_path,
        "--",
        "Harbor",
    )

    assert result.returncode == 0, result.stderr
    assert (tmp_path / "out" / "кнопка.png").stat().st_size > 0
    assert "щелчков 1 аргументы ['Harbor']" in result.stdout
    assert "обычное, 200×60" in result.stdout


def test_scene_wait_runs_deferred_deletes(tmp_path):
    """stage.wait выполняет отложенные удаления: deleteLater вне цикла событий сам не
    срабатывает, и объект, давно удалённый в приложении, в сценарии жил бы"""

    result = _run_scene(
        "def run(stage):\n"
        "    import shiboken6\n"
        "    from PySide6.QtWidgets import QWidget\n"
        "    parent = QWidget()\n"
        "    child = QWidget(parent)\n"
        "    parent.deleteLater()\n"
        "    stage.wait(10)\n"
        "    stage.note('удалён' if not shiboken6.isValid(child) else 'жив')\n",
        tmp_path,
    )

    assert result.returncode == 0, result.stderr
    assert "удалён" in result.stdout


def test_scene_failure_and_missing_run_give_exit_code_1(tmp_path):
    "упавший сценарий - код 1 и трассировка; файл без run(stage) - код 1 и понятное сообщение"

    failed = _run_scene("def run(stage):\n    raise RuntimeError('сломалось')\n", tmp_path)
    assert failed.returncode == 1
    assert "RuntimeError: сломалось" in failed.stderr

    without_run = _run_scene("x = 1\n", tmp_path)
    assert without_run.returncode == 1
    assert "нет функции run(stage)" in without_run.stderr


def test_scene_return_value_is_the_exit_code(tmp_path):
    "число из run - код возврата как есть: сценарий-проверка может сказать 'не сошлось'"

    result = _run_scene("def run(stage):\n    return 3\n", tmp_path)

    assert result.returncode == 3
