"""
_screenshot.py - скриншот offscreen-Qt-скрипта без живого дисплея
(см. её докстринг). Настоящий subprocess, не в процессе pytest: инструмент по
смыслу и есть отдельный процесс со своей QApplication, а вторую в процессе, где
Qt-приложение уже живёт, Qt поднять не даёт. Нужен PySide6 - сам pyencase от него
не зависит, поэтому без него тесты пропускаются.
"""

import os
import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("PySide6")

PACKAGE_DIR = Path(__file__).resolve().parents[1]


def _run_screenshot(target: Path, output_prefix: Path, wait_ms: int = 300):
    """запустить инструмент отдельным процессом и прочитать его вывод.

    Кодировка задана ЯВНО с обеих сторон - и чем ребёнок пишет
    (PYTHONIOENCODING), и чем мы читаем (encoding=). Без этого text=True
    декодирует локальной кодировкой системы, и на русской Windows (cp1251)
    сообщения инструмента (они по-русски) превращались в кракозябры - тест
    падал на `"пусто" in result.stderr`, хотя сам инструмент отрабатывал
    верно, что видно по коду возврата"""

    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}

    return subprocess.run(
        [sys.executable, str(PACKAGE_DIR / "_screenshot.py"), str(target), str(output_prefix), str(wait_ms)],
        # файлом, не модулем пакета: инструмент самодостаточен и работает без остального pyencase
        cwd=PACKAGE_DIR,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
        timeout=20,
    )


def test_screenshot_captures_the_targets_visible_window(tmp_path):
    "цель поднимает QApplication + QLabel и зовёт exec() - должен появиться PNG с окном"

    target = tmp_path / "target.py"
    target.write_text(
        "import sys\n"
        "from PySide6.QtWidgets import QApplication, QLabel\n"
        "app = QApplication([])\n"
        "label = QLabel('привет')\n"
        "label.resize(200, 60)\n"
        "label.show()\n"
        "sys.exit(app.exec())\n",
        encoding="utf-8",
    )

    output_prefix = tmp_path / "shot"
    result = _run_screenshot(target, output_prefix)

    assert result.returncode == 0, result.stderr
    saved = list(tmp_path.glob("shot_*_QLabel.png"))
    assert len(saved) == 1, "ровно одно видимое верхнеуровневое окно - ровно один файл"
    assert saved[0].stat().st_size > 0


def test_screenshot_reports_failure_when_target_never_shows_a_window(tmp_path):
    "цель поднимает QApplication, но ничего не показывает - нечего захватывать, не падать молча"

    target = tmp_path / "target.py"
    target.write_text(
        "import sys\n"
        "from PySide6.QtCore import QTimer\n"
        "from PySide6.QtWidgets import QApplication\n"
        "app = QApplication([])\n"
        "QTimer.singleShot(50, app.quit)\n"
        "sys.exit(app.exec())\n",
        encoding="utf-8",
    )

    output_prefix = tmp_path / "shot"
    result = _run_screenshot(target, output_prefix, wait_ms=300)

    assert result.returncode == 1
    assert "пусто" in result.stderr
    assert list(tmp_path.glob("shot_*.png")) == []


def test_screenshot_target_without_qapplication_exits_nonzero(tmp_path):
    "цель не относится к Qt вовсе (не поднимает QApplication) - тоже нечего захватывать"

    target = tmp_path / "target.py"
    target.write_text("print('не Qt вовсе')\n", encoding="utf-8")

    output_prefix = tmp_path / "shot"
    result = _run_screenshot(target, output_prefix, wait_ms=100)

    assert result.returncode == 1
    assert list(tmp_path.glob("shot_*.png")) == []
