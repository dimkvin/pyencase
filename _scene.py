"""
Сценарий окон (раздел "ПО для ИИ", см. README) - посмотреть на GUI проекта без человека
у экрана: построить окно, пощёлкать, подождать, снять каждое состояние в PNG и описать
окно строкой. Годится любому PySide6-проекту - достаточно venv с PySide6.

Сценарий - .py файл хоста с функцией run(stage): что строить и как (тема, подделки,
данные) - его забота, pyencase о хосте ничего не знает. stage (Stage) даёт то, что
нужно каждому сценарию: ожидание с прокруткой цикла событий (и отложенными удалениями -
см. Stage.wait), щелчок, снимок, описание окна, заметку в вывод. QApplication уже
создано до загрузки сценария - виджеты можно строить и на уровне модуля.

Без экрана (QT_QPA_PLATFORM=offscreen) по умолчанию; live - на настоящем дисплее
(Wayland/X11): то, что решает оконный менеджер (разворот, размер после возврата из
развёрнутого, место окна), offscreen не воспроизвести.

Отличие от screenshot (_screenshot.py): тот запускает готовый скрипт как есть и снимает
то, что видно через wait_ms; сценарий сам ведёт окна по шагам.

Рабочие потоки, которые сценарий поднял, он и гасит: поток, оставшийся работать к выходу
процесса, Qt роняет ("QThread: Destroyed while thread is still running").

Пример сценария:

    def run(stage):
        from PySide6.QtWidgets import QPushButton
        button = QPushButton("Нажми")
        button.show()
        stage.click(button)
        stage.shot(button, "после_щелчка")
        stage.note(stage.describe(button))

Запуск: `python -m tools.pyencase scene сценарий.py [--out ПАПКА] [--live] [-- аргументы]`
или файлом, без остального pyencase: `python _scene.py сценарий.py ...`. Аргументы после
`--` сценарий видит в stage.args.
"""

import argparse
import os
import runpy
import sys
import tempfile
import time
import traceback
from collections.abc import Callable, Sequence
from pathlib import Path

QWIDGETSIZE_MAX = 16777215
"наибольший размер виджета в Qt - 'без предела'"


class Stage:
    """Что сценарий получает в run(stage) - см. докстринг модуля. Время - в миллисекундах."""

    def __init__(self, app, out_dir: Path, *, live: bool, args: Sequence[str] = ()):
        self.app = app
        "QApplication процесса"
        self.out_dir = out_dir
        "куда shot() кладёт снимки"
        self.live = live
        "True - настоящий дисплей, False - offscreen"
        self.args = list(args)
        "аргументы сценария (после `--` в командной строке)"

    def wait(self, ms: int = 200) -> None:
        """прокрутить цикл событий ms миллисекунд, затем выполнить отложенные удаления.
        Удаления - явно: deleteLater, вызванный вне цикла событий, сам по себе не
        выполняется, а processEvents их не трогает - объект, который в приложении давно
        удалён, в сценарии жил бы и прятал ошибку"""

        from PySide6.QtCore import QCoreApplication, QEvent, QEventLoop, QTimer

        loop = QEventLoop()
        QTimer.singleShot(ms, loop.quit)
        loop.exec()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def until(self, condition: Callable[[], object], ms: int = 3000, step_ms: int = 20) -> bool:
        "ждать, пока condition() не станет истиной, не дольше ms; False - не дождались"

        deadline = time.monotonic() + ms / 1000
        while not condition():
            if time.monotonic() >= deadline:
                return False
            self.wait(step_ms)
        return True

    def click(self, target, ms: int = 200) -> None:
        "щёлкнуть кнопку (QAbstractButton.click) или сработать действие (QAction.trigger) и подождать ms"

        trigger = getattr(target, "trigger", None)
        (trigger or target.click)()
        self.wait(ms)

    def shot(self, widget, name: str) -> Path:
        "снять виджет (окно - со всем содержимым) в out_dir/<name>.png; путь - в вывод и в ответ"

        path = self.out_dir / f"{name}.png"
        if not widget.grab().save(str(path)):
            raise OSError(f"не удалось сохранить снимок {path}")
        self.note(f"снимок: {path}")
        return path

    def note(self, *parts) -> None:
        "строка в вывод сценария (через пробел, как print)"

        print(*parts, flush=True)

    def describe(self, window) -> str:
        "окно строкой: состояние, размер, пределы размера, желаемый размер (sizeHint)"

        if window.isFullScreen():
            state = "во весь экран"
        elif window.isMaximized():
            state = "развёрнуто"
        elif window.isMinimized():
            state = "свёрнуто"
        else:
            state = "обычное"
        if not window.isVisible():
            state += ", скрыто"

        def size(value) -> str:
            return f"{value.width()}×{value.height()}"

        maximum = window.maximumSize()
        limit = (
            "нет"
            if maximum.width() >= QWIDGETSIZE_MAX and maximum.height() >= QWIDGETSIZE_MAX
            else size(maximum).replace(str(QWIDGETSIZE_MAX), "∞")
        )
        return (
            f"{state}, {size(window.size())}, мин {size(window.minimumSize())}, макс {limit}, "
            f"подсказка {size(window.sizeHint())}"
        )

    def screen(self):
        "доступная часть главного экрана (QRect) - без панелей рабочего стола"

        return self.app.primaryScreen().availableGeometry()


def add_arguments(parser: argparse.ArgumentParser) -> None:
    "аргументы команды - одни и для `pyencase scene`, и для запуска файлом (main)"

    parser.add_argument("scenario", type=Path, help="файл сценария с функцией run(stage)")
    parser.add_argument(
        "--out",
        type=Path,
        help="куда класть снимки (по умолчанию - новая временная папка, путь в выводе)",
    )
    parser.add_argument(
        "--live",
        action="store_true",
        help="на настоящем дисплее, а не offscreen - когда важно, что решает оконный менеджер",
    )
    parser.add_argument("scene_args", nargs="*", help="аргументы сценария (stage.args) - после `--`")


def run_scene(scenario: Path, *, out_dir: Path | None = None, live: bool = False, args: Sequence[str] = ()) -> int:
    """выполнить сценарий (см. докстринг модуля) в этом процессе. Код возврата: 0 - run
    отработал (или вернул 0), 1 - сценарий упал или в файле нет run; число из run - как есть"""

    if not scenario.is_file():
        print(f"нет файла сценария: {scenario}", file=sys.stderr)
        return 1

    if not live:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        # до создания QApplication: платформу Qt выбирает при старте приложения

    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([str(scenario)])
    out_dir = out_dir or Path(tempfile.mkdtemp(prefix="scene_"))
    out_dir.mkdir(parents=True, exist_ok=True)
    stage = Stage(app, out_dir, live=live, args=args)
    stage.note(f"сценарий {scenario.name}: {'дисплей' if live else 'offscreen'}, снимки - в {out_dir}")

    code = 1
    try:
        namespace = runpy.run_path(str(scenario), run_name="__scene__")
        run = namespace.get("run")
        if not callable(run):
            print(f"в {scenario} нет функции run(stage)", file=sys.stderr)
        else:
            result = run(stage)
            code = result if isinstance(result, int) else 0
    except Exception:
        traceback.print_exc()
    finally:
        for window in QApplication.topLevelWidgets():
            window.close()
        stage.wait(50)
        # закрыть окна сценария, пока цикл событий ещё можно прокрутить

    return code


def main(argv: Sequence[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="_scene.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    add_arguments(parser)
    args = parser.parse_args(argv)
    return run_scene(args.scenario, out_dir=args.out, live=args.live, args=args.scene_args)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
