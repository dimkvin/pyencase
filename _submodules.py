"""
Git-сабмодули проекта (системный git, либо dulwich) + прогресс-спиннер к ним.
"""

import math
import shutil
import threading
import time
from pathlib import Path

from . import _core, _env
from ._core import print_doc_and_result, shell
from ._diag import HealFailed, Problem, report_problem

_SPINNER_SHADES = " .:-=+*#%@"
"градиент яркости ASCII-заставки - от фона (пробел) до самого яркого символа"


class AsciiSpinner:
    """Анимированная ASCII-заставка (концентрические волны из центра, тот же
    приём, что у пиксельного Sonar в самом Barriator) - показывается на время
    долгой ТИХОЙ операции (без параллельного вывода в тот же терминал - иначе
    кадры будут наезжать на чужие строки). Размер - около четверти терминала.

        with AsciiSpinner("Качаем сабмодуль..."):
            do_slow_silent_thing()
    """

    def __init__(self, text: str = "", frame_delay: float = 0.08):
        self.text = text
        self.frame_delay = frame_delay
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

        cols, rows = shutil.get_terminal_size(fallback=(80, 24))
        self.width = max(12, cols // 4)
        self.height = max(6, rows // 4)

    def frame(self, phase: float) -> list[str]:
        "один кадр анимации - список строк длиной self.width, длина списка self.height"

        cx, cy = self.width / 2, self.height / 2
        max_dist = (cx**2 + cy**2) ** 0.5

        lines = []
        for y in range(self.height):
            row = []
            for x in range(self.width):
                # символ терминала выше, чем широкий - *0.55 по x, чтобы волны
                # выглядели круглыми, а не вытянутым эллипсом
                dist = (((x - cx) * 0.55) ** 2 + (y - cy) ** 2) ** 0.5
                wave = (math.sin((dist - phase) * 1.3) + 1) / 2
                fade = max(0.0, 1 - dist / max_dist)
                intensity = wave * fade
                shade_i = min(len(_SPINNER_SHADES) - 1, int(intensity * len(_SPINNER_SHADES)))
                row.append(_SPINNER_SHADES[shade_i])
            lines.append("".join(row))

        return lines

    def __enter__(self):
        self._thread = threading.Thread(target=self.__animate, daemon=True)
        self._thread.start()
        return self

    def __exit__(self, exc_type, exc, tb):
        self._stop.set()
        if self._thread is not None:
            self._thread.join()

        print(f"\033[{self.height + 1}A" + ("\033[K\n" * (self.height + 1)), end="")
        # стираем за собой все нарисованные строки

    def __animate(self):
        phase = 0.0

        print(shell.palette.ICyan + self.text)
        print("\n" * (self.height - 1), end="")

        while not self._stop.is_set():
            print(f"\033[{self.height}A", end="")
            for line in self.frame(phase):
                print("\033[K" + line)
            phase += 0.35
            time.sleep(self.frame_delay)

        print(shell.palette.NC, end="", flush=True)


@print_doc_and_result
def sync_submodules():
    """Обновить и докачать git-сабмодули проекта (.gitmodules) - если найден
    системный git, используем "git submodule update --init --recursive" (сам
    докачивает недостающее/недокачанное), иначе (git не установлен нигде в PATH) -
    то же самое через dulwich, чистый Python, внешнего git не требует (см.
    "pip install pyencase[nogit]")"""

    project_dir = Path(str(_core.proj_conf.get("project_dir") or "."))

    if not (project_dir / ".gitmodules").exists():
        return True
        # нет сабмодулей у проекта - нечего синхронизировать

    if shutil.which("git"):
        try:
            return _env.update_submodules(project_dir)
        except HealFailed as exc:
            # причина (сеть/сертификат/токен...) уже разобрана в _env - тот же отчёт,
            # что и у лончера, а не голый код возврата git
            report_problem(
                Problem(
                    key="submodules-sync:failed",
                    title="git submodule update не удался",
                    details=exc.details,
                    hints=exc.hints,
                )
            )
            return False

    return _sync_submodules_with_dulwich(project_dir)


def _sync_submodules_with_dulwich(project_dir: Path) -> bool:
    "то же самое, что sync_submodules, но без системного git - см. её докстринг"

    try:
        from dulwich import porcelain
    except ImportError:
        shell.print(
            "В проекте есть сабмодули, а git не найден в PATH - для скачивания без "
            'git нужен пакет dulwich: "pip install pyencase[nogit]" (или поставьте git)',
            shell.palette.BIRed,
            shell.fillers.warning,
        )
        return False

    with AsciiSpinner("Качаем сабмодули (dulwich, без системного git)..."):
        porcelain.submodule_update(str(project_dir), init=True, force=True, recursive=True)

    return True
