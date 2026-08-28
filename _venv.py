"""
Обновление самого pyencase и зависимостей проекта - см. upgrade().
"""


from ._core import _uv_sync, shell
from ._submodules import sync_submodules
from ._ui import convert_ui

def upgrade():
    """освежить зависимости до НОВЕЙШИХ допустимых версий (uv lock --upgrade) и
    поставить их (uv sync --all-extras) - и сам pyencase, и хозяйский проект разом,
    см. _uv_sync/[tool.uv.workspace]. Для просто "поставить то, что уже
    зафиксировано в uv.lock" (без обновления версий) - см. _uv_sync(upgrade=False),
    им пользуются make/build/installer перед сборкой"""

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
