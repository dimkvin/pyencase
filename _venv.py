"""
Обновление самого pyencase и зависимостей проекта - см. upgrade().
"""

from pathlib import Path

from . import _core, _env, _uv
from ._console import shell
from ._diag import Problem, resolve_problem
from ._submodules import sync_submodules
from ._ui import convert_ui


def upgrade() -> bool:
    """освежить зависимости до НОВЕЙШИХ допустимых версий (uv lock --upgrade) и
    поставить их (uv sync --all-extras --all-packages) - и сам pyencase, и хозяйский
    проект разом, см. _env.sync_venv/[tool.uv.workspace]. Единственная команда,
    которая ПОДНИМАЕТ версии: обычный запуск (make/build/...) сам синхронизирует
    окружение только по uv.lock, когда pyproject.toml/uv.lock изменились (см.
    _bootstrap/_env.env_state), но версии при этом не трогает - сборка остаётся
    воспроизводимой. Голый `uv sync` руками опасен: без --all-extras --all-packages
    он ставит только корневые зависимости и молча сносит из окружения всё
    остальное - dev/build-тулчейн и сам pyencase (участник [tool.uv.workspace]).
    Поэтому и здесь, и в лончере флаги ставит pyencase, а не человек. True - всё
    обновилось, False - диагноз уже напечатан"""

    sync_submodules()

    shell.print("Обновляем пакеты", shell.palette.Cyan, shell.fillers.caption)

    root = Path(str(_core.proj_conf.get("project_dir") or ".")).resolve()
    package_dir = Path(__file__).resolve().parent

    def heal() -> bool:
        uv = _uv.find_uv(root) or _uv.install_uv(root)
        return _env.sync_venv(root, package_dir, uv, upgrade=True)

    if not resolve_problem(
        Problem(
            key="upgrade-sync",
            title="Поднимаю зависимости до новейших версий (uv lock --upgrade + uv sync)",
            heal=heal,
        )
    ):
        return False

    convert_ui()
    # ДО сборки, а не отдельным ручным шагом перед ней: забыли позвать convert_ui
    # перед make/build - и собранное приложение молча, без единой ошибки, получает
    # УСТАРЕВШИЕ или вовсе отсутствующие ui_*.py/resources_rc.py (это сгенерированные
    # артефакты, не под git - см. .gitignore) - просто кусок интерфейса (например
    # иконки из .qrc) тихо не работает как надо, и понять почему - не с первого раза

    shell.print("Обоновили пакеты", shell.palette.Cyan, shell.fillers.caption)
    return True
