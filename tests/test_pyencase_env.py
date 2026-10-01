"""
_env.py - что проверяет лончер до запуска команды: корень проекта,
git-сабмодули, свежесть .venv (штамп) и разбор упавшего `uv sync`.

Ни git, ни uv, ни сеть не нужны: проверки читают файлы, а вывод uv подаётся готовыми
строками (настоящие сообщения uv/git, снятые с живых сбоев).
"""

import sys
from pathlib import Path

import pytest

from pyencase import _env
from pyencase._diag import HealFailed

PACKAGE_DIR = Path(__file__).resolve().parents[1]


def make_project(tmp_path: Path, pyproject: str = '[project]\nname = "demo"\nrequires-python = ">=3.11"\n') -> Path:
    (tmp_path / "pyproject.toml").write_text(pyproject, encoding="utf-8")
    return tmp_path


def make_venv(root: Path, *, python: bool = True, stamp: bool = False) -> Path:
    "venv, в котором 'python' - настоящий интерпретатор (симлинк на текущий), без пакетов - как пустой венв после сбоя ensurepip"

    venv = root / ".venv"
    (venv / "bin").mkdir(parents=True, exist_ok=True)
    (venv / "pyvenv.cfg").write_text("home = /usr/bin\n")
    if python and not (venv / "bin" / "python").is_symlink():
        (venv / "bin" / "python").symlink_to(sys.executable)
    if stamp:
        _env.write_stamp(root, PACKAGE_DIR)
    return venv


######################## ======================== корень проекта ======================== ########################


def test_project_root_is_found_from_cwd_parent_or_pyencase_location(tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    make_project(root)
    nested = root / "tools" / "pyencase"
    nested.mkdir(parents=True)
    sub = root / "src" / "deep"
    sub.mkdir(parents=True)

    assert _env.find_project_root(root, nested) == root.resolve()
    assert _env.find_project_root(root / "src", nested) == root.resolve(), "cwd на уровень ниже корня"
    assert _env.find_project_root(sub, nested) == root.resolve(), (
        "cwd глубоко внутри - находим по расположению pyencase"
    )

    (tmp_path / "elsewhere").mkdir()
    assert _env.find_project_root(tmp_path / "elsewhere", tmp_path / "elsewhere" / "pkg") is None


def test_uv_managed_means_lock_or_tool_uv_section(tmp_path):
    root = make_project(tmp_path)
    assert not _env.is_uv_managed(root)

    (root / "uv.lock").write_text("")
    assert _env.is_uv_managed(root)

    (root / "uv.lock").unlink()
    (root / "pyproject.toml").write_text("[tool.uv.workspace]\nmembers = []\n")
    assert _env.is_uv_managed(root)


def test_requires_python_is_read_for_hints(tmp_path):
    assert _env.requires_python(make_project(tmp_path)) == ">=3.11"


######################## ======================== сабмодули ======================== ########################

GITMODULES = """\
[submodule "src/shared"]
\tpath = src/shared
\turl = https://TOKEN123@git.example.ru:3000/x/shared.git
[submodule "tools/pyencase"]
\tpath = tools/pyencase
\turl = https://TOKEN123@git.example.ru:3000/x/pyencase.git
"""


def test_gitmodules_are_parsed_into_path_and_url(tmp_path):
    (tmp_path / ".gitmodules").write_text(GITMODULES)

    assert _env.read_gitmodules(tmp_path) == [
        ("src/shared", "https://TOKEN123@git.example.ru:3000/x/shared.git"),
        ("tools/pyencase", "https://TOKEN123@git.example.ru:3000/x/pyencase.git"),
    ]


def test_uninitialized_submodules_are_empty_missing_or_without_dot_git(tmp_path):
    (tmp_path / ".gitmodules").write_text(GITMODULES)
    (tmp_path / "src" / "shared").mkdir(parents=True)  # пустая папка - как после `git clone` без --recurse-submodules

    assert _env.uninitialized_submodules(tmp_path) == ["src/shared", "tools/pyencase"]

    (tmp_path / "src" / "shared" / ".git").write_text("gitdir: ../../.git/modules/shared")
    (tmp_path / "src" / "shared" / "code.py").write_text("")
    assert _env.uninitialized_submodules(tmp_path) == ["tools/pyencase"]

    (tmp_path / "src" / "shared" / ".git").unlink()
    assert _env.uninitialized_submodules(tmp_path) == ["src/shared", "tools/pyencase"], (
        "прерванный клон без .git - недокачан"
    )


def test_missing_submodules_in_a_non_git_folder_get_a_diagnosis_without_a_fake_fix(tmp_path):
    "архив 'Download ZIP': сабмодули так не приезжают, и докачать их нечем - обещать автоисправление нельзя"

    (tmp_path / ".gitmodules").write_text(GITMODULES)

    problem = _env.check_submodules(tmp_path)

    assert problem is not None and problem.heal is None
    assert "git clone --recurse-submodules" in "\n".join(problem.hints)
    assert "TOKEN123" not in problem.details, "токен из URL в отчёт не попадает"


def test_missing_submodules_in_a_repo_are_healed_by_git_update(tmp_path, monkeypatch):
    (tmp_path / ".gitmodules").write_text(GITMODULES)
    (tmp_path / ".git").mkdir()
    monkeypatch.setattr(_env.shutil, "which", lambda name: "/usr/bin/git")

    problem = _env.check_submodules(tmp_path)

    assert problem is not None and problem.key == "submodules-init" and problem.heal is not None


def test_no_gitmodules_means_nothing_to_check(tmp_path):
    assert _env.check_submodules(tmp_path) is None


def test_submodule_update_failure_is_classified_with_actionable_hints(tmp_path, monkeypatch):
    class Result:
        returncode = 128
        output = "fatal: unable to access 'https://***@git.example.ru:3000/x/shared.git/': SSL certificate problem: self-signed certificate\n"

    monkeypatch.setattr(_env, "run_tee", lambda *args, **kwargs: Result)

    with pytest.raises(HealFailed) as caught:
        _env.update_submodules(tmp_path)

    hints = "\n".join(caught.value.hints)
    assert "update-ca-certificates" in hints and "sslVerify=false" in hints


######################## ======================== .venv и штамп ======================== ########################


def test_env_state_walks_from_no_venv_to_ready(tmp_path):
    root = make_project(tmp_path)

    assert "нет окружения" in _env.env_state(root, PACKAGE_DIR)

    make_venv(root, python=False)
    assert "не запускается" in _env.env_state(root, PACKAGE_DIR)

    (root / ".venv" / "bin" / "python").symlink_to(sys.executable)
    assert "нет штампа" in _env.env_state(root, PACKAGE_DIR), (
        "python есть, но синхронизации pyencase не было (например сбой ensurepip оставил пустой venv)"
    )

    _env.write_stamp(root, PACKAGE_DIR)
    assert _env.env_state(root, PACKAGE_DIR) == ""


def test_changed_pyproject_or_lock_invalidates_the_stamp(tmp_path):
    root = make_project(tmp_path)
    make_venv(root, stamp=True)
    assert _env.env_state(root, PACKAGE_DIR) == ""

    (root / "uv.lock").write_text("version = 1\n")
    assert "изменились" in _env.env_state(root, PACKAGE_DIR)

    _env.write_stamp(root, PACKAGE_DIR)
    (root / "pyproject.toml").write_text('[project]\nname = "demo"\ndependencies = ["new-dep"]\n')
    assert "изменились" in _env.env_state(root, PACKAGE_DIR)


def test_invalidate_stamp_forces_a_resync(tmp_path):
    root = make_project(tmp_path)
    make_venv(root, stamp=True)

    _env.invalidate_stamp(root)

    assert "нет штампа" in _env.env_state(root, PACKAGE_DIR)


def test_venv_reset_refuses_folders_that_are_not_a_venv_inside_the_project(tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    make_project(root)
    stranger = tmp_path / "precious-data"
    stranger.mkdir()
    (stranger / "file").write_text("не трогать")

    with pytest.raises(HealFailed, match="Не удаляю"):
        _env._remove_venv(root, stranger)  # снаружи проекта

    (root / "data").mkdir()
    with pytest.raises(HealFailed, match="Не удаляю"):
        _env._remove_venv(root, root / "data")  # внутри, но без pyvenv.cfg

    assert (stranger / "file").exists() and (root / "data").exists()

    venv = make_venv(root)
    _env._remove_venv(root, venv)
    assert not venv.exists()


######################## ======================== разбор упавшего uv sync ======================== ########################

SSL = "error: Request failed\n  cause: invalid peer certificate: UnknownIssuer\n"
DNS = "error: Failed to fetch: `https://pypi.org/simple/x/`\n  cause: dns error: failed to lookup address information\n"
BUILD = "error: Failed to build `pycairo==1.2`\n  fatal error: Python.h: No such file or directory\n"
BROKEN = "error: `/proj/.venv` is not a valid Python environment (no Python executable was found)\n"
NO_PYTHON = "error: No interpreter found for Python >=3.11 in managed installations or search path\n"
UNKNOWN = "error: something nobody has seen before\n"
NOT_IN_CACHE = "error: No solution found when resolving dependencies\n  Because requests was not found in the cache and demo depends on requests\n"


def failure(tmp_path, output, *, venv=True, python=True, **options):
    root = make_project(tmp_path)
    if venv:
        make_venv(root, python=python)
    base = dict(upgrade=False, native_tls=False, offline=False, reset=False)
    base.update(options)
    return _env._sync_failure(output, root, PACKAGE_DIR, "/fake/uv", base)


def test_tls_failure_is_retried_with_system_certificates(tmp_path):
    assert failure(tmp_path, SSL).follow_up.key == "uv-native-tls"


def test_tls_failure_is_not_retried_twice(tmp_path):
    error = failure(tmp_path, SSL, native_tls=True)

    assert error.follow_up is None
    assert "SSL_CERT_FILE" in "\n".join(error.hints)


def test_network_failure_falls_back_to_the_local_cache(tmp_path):
    assert failure(tmp_path, DNS).follow_up.key == "uv-offline"
    assert failure(tmp_path, DNS, offline=True).follow_up is None


def test_source_build_failure_offers_compiler_and_headers(tmp_path):
    error = failure(tmp_path, BUILD)

    assert error.follow_up.key == "sysdeps-for-sync"
    assert "python3-dev" in "\n".join(error.hints)


def test_broken_venv_is_recreated_once(tmp_path):
    assert failure(tmp_path, BROKEN).follow_up.key == "venv-reset"
    assert failure(tmp_path, BROKEN, reset=True).follow_up is None


def test_unknown_failure_never_deletes_a_working_venv(tmp_path):
    """регрессия, пойманная живьём: первая версия на любой неопознанной ошибке сносила
    .venv - и при пропавшей сети (uv: 'not found in the cache') стирала рабочее
    окружение, которое из-за той же сети уже не восстановить"""

    assert failure(tmp_path, UNKNOWN).follow_up is None
    assert failure(tmp_path, NOT_IN_CACHE, offline=True).follow_up is None


def test_unknown_failure_with_a_dead_interpreter_recreates_the_venv(tmp_path):
    error = failure(tmp_path, UNKNOWN, python=False)

    assert error.follow_up is not None and error.follow_up.key == "venv-reset"


def test_missing_interpreter_explains_the_python_requirement(tmp_path):
    error = failure(tmp_path, NO_PYTHON, venv=False)

    text = "\n".join(error.hints)
    assert ">=3.11" in text and "apt install" in text


def test_unresolvable_dependencies_point_at_network_or_conflict(tmp_path):
    error = failure(tmp_path, NOT_IN_CACHE, offline=True)

    assert "нет сети для НОВЫХ пакетов" in "\n".join(error.hints)
