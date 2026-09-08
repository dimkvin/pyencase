"""
Обновление самого pyencase и зависимостей проекта - см. upgrade().
"""


from ._core import _uv_sync, shell
from ._submodules import sync_submodules
from ._ui import convert_ui

def upgrade():
    """освежить зависимости до НОВЕЙШИХ допустимых версий (uv lock --upgrade) и
    поставить их (uv sync --all-extras) - и сам pyencase, и хозяйский проект разом,
    см. _uv_sync/[tool.uv.workspace]. sync (git-сабмодули и uv-зависимости) -
    ОПАСНАЯ отдельная операция (см. живой инцидент 2026-09-05 в CLAUDE.md - голый
    `uv sync` без нужных флагов молча снёс dev/build-тулчейн), поэтому вызывается
    ТОЛЬКО целенаправленно, этой командой - НЕ автоматически "заодно" с make/
    build/installer перед сборкой (раньше было так, убрано по прямой просьбе)"""

    sync_submodules()

    shell.print("Обоновляем пакеты", shell.palette.Cyan, shell.fillers.caption)

    _uv_sync(upgrade=True)

    convert_ui()
    # ДО сборки, а не отдельным ручным шагом перед ней: забыли позвать convert_ui
    # перед make/build - и собранное приложение молча, без единой ошибки, получает
    # УСТАРЕВШИЕ или вовсе отсутствующие ui_*.py/resources_rc.py (это сгенерированные
    # артефакты, не под git - см. .gitignore) - просто кусок интерфейса (например
    # иконки из .qrc) тихо не работает как надо, и понять почему - не с первого раза

    shell.print("Обоновили пакеты", shell.palette.Cyan, shell.fillers.caption)

    # ======================== разобрались с окружением ========================
