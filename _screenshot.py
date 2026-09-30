"""
Скриншот Qt-приложения без живого дисплея (QT_QPA_PLATFORM=offscreen) -
мультитул tools/pyencase, не привязан к Barriator конкретно: годится для
любого PySide6-скрипта (в т.ч. другого проекта - достаточно venv с нужным
Qt-биндингом). Пригодится и Claude Code (смотреть на GUI без живого дисплея),
и пользователю по SSH (свой удалённый хост без монитора).

Идея: целевой скрипт запускается КАК ЕСТЬ (runpy, тем же процессом), но
QApplication.__init__ подменяется так, чтобы СРАЗУ ПОСЛЕ создания приложения
поставить QTimer.singleShot(wait_ms, ...) - выстрелит, как только реально
запустится цикл событий (когда бы цель ни вызвала exec()/exec_(), таймер уже
терпеливо ждёт), сграбит все видимые верхнеуровневые окна в PNG и завершит
приложение. Специально патчить сам exec() не получится - в PySide6 это
статический метод (без self, читает QCoreApplication.instance() сам), не
обычный метод инстанса - __init__ куда надёжнее. Работает, только пока цель
поднимает именно QApplication (не голый QCoreApplication) - GUI-скрипту без
него в принципе не обойтись.

Использование (напрямую или через `python -m tools.pyencase screenshot ...`):
    python -m tools.pyencase._screenshot <target.py> [output_prefix] [wait_ms]

    output_prefix - куда сохранять (по умолчанию "screenshot" в текущей
    директории): <output_prefix>_<N>_<ИмяКласса>.png, по одному файлу на
    каждое видимое верхнеуровневое окно на момент захвата
"""

import os
import runpy
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 1

    target = argv[0]
    output_prefix = Path(argv[1] if len(argv) > 1 else "screenshot")
    wait_ms = int(argv[2]) if len(argv) > 2 else 500

    output_prefix.parent.mkdir(parents=True, exist_ok=True)

    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication

    saved: list[Path] = []

    def capture_and_quit():
        app = QApplication.instance()
        if app is None:
            return

        for index, widget in enumerate(app.topLevelWidgets()):
            if not widget.isVisible():
                continue

            path = output_prefix.parent / f"{output_prefix.name}_{index}_{type(widget).__name__}.png"
            widget.grab().save(str(path))
            saved.append(path)

        app.quit()

    original_init = QApplication.__init__

    def patched_init(self, *args, **kwargs):
        original_init(self, *args, **kwargs)
        QTimer.singleShot(wait_ms, capture_and_quit)

    QApplication.__init__ = patched_init  # type: ignore[method-assign]
    # подмена намеренная - см. докстринг модуля

    sys.argv = [target]
    try:
        runpy.run_path(target, run_name="__main__")
    except SystemExit:
        pass
        # типичная цель зовёт sys.exit(app.exec()) - тот SystemExit иначе
        # пробросился бы прямо наружу этой функции, минуя проверку ниже, и
        # подменял бы НАШ код возврата (успел ли вообще что-то захватить)
        # кодом выхода САМОЙ цели, никак не связанным с этим вопросом

    if not saved:
        print("ни одного видимого верхнеуровневого окна к моменту захвата - пусто", file=sys.stderr)
        return 1

    for path in saved:
        print(f"сохранено: {path}")

    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
