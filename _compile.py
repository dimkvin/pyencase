"""
Сборка проекта - Nuitka (pack_from_nuitka) и PyInstaller (pack_from_pyinstaller).

Что и с какими настройками собирать - из конфигурации проекта (_core.proj_conf, см.
example_pyproject.toml), чем сборка на разных ОС отличается - из _platform. Полный
список опций самих инструментов: `python -m nuitka --help`, `python -m PyInstaller --help`.
"""

import hashlib
import importlib.util
import re
import shutil
import sys
from datetime import date
from pathlib import Path

from . import _core
from ._console import TeeResult, run_tee
from ._core import _output_dir, shell
from ._platform import current_platform
from ._preflight import diagnose_build_failure


def _build_executable_name() -> str:
    "имя исполняемого файла сборки - см. BuildPlatform.build_executable_name"

    return current_platform().build_executable_name(_core.proj_conf["homename"], _core.proj_conf["version"])


def _report(result: TeeResult, tool: str) -> bool:
    """итог сборки: успех - сообщение, провал - диагноз по хвосту вывода (нет компилятора,
    patchelf, места, памяти...), а не голый код возврата. True при успехе"""

    ok = result.returncode == 0
    if ok:
        shell.print("Собралось", shell.palette.BIYellow, shell.fillers.caption)
    else:
        diagnose_build_failure(result.output, tool)

    return ok


def _python_tool(module: str) -> list[str]:
    """запуск инструмента сборки модулем ЭТОГО интерпретатора (sys.executable -m ...), а не
    голым именем: на Windows CreateProcess ищет голое "python"/"pyinstaller" не в порядке
    PATH и может взять сторонний Python без пакетов проекта. Сборка под ним проходит без
    единого предупреждения, но в неё не попадает то, чего тот Python не видит (так из
    собранного exe пропадал cryptography)"""

    return [sys.executable, "-m", module]


######################## ======================== PyInstaller ======================== ########################


def pack_from_pyinstaller(*, onefile: bool) -> bool:
    """Сборка PyInstaller'ом: onefile - один исполняемый файл, иначе папка со сборкой.
    Точка входа - <src_path>/<пакет>/__main__.py, пакет едет целиком (--collect-all),
    импорты ищутся в src_path. Всё, что PyInstaller оставляет по ходу (рабочая папка,
    .spec), - в output_dir, а не в корне проекта. True при успехе"""

    conf = _core.proj_conf
    src_path = Path(str(conf["src_path"])).absolute()
    modname = str(conf["modname"])
    output_dir = _output_dir().absolute()

    command = [
        *_python_tool("PyInstaller"),
        "--noconfirm",
        # прошлая сборка заменяется без вопроса
        "--onefile" if onefile else "--onedir",
        "--windowed",
        f"--icon={Path(str(conf['icon'])).absolute()}",
        f"--name={_build_executable_name()}",
        "--clean",
        "--optimize=2",
        f"--distpath={output_dir}",
        f"--workpath={output_dir / 'pyinstaller.build'}",
        f"--specpath={output_dir}",
        f"--paths={src_path}",
        f"--collect-all={modname}",
        str(src_path / modname / "__main__.py"),
    ]

    return _report(run_tee(command), "PyInstaller")


######################## ======================== Nuitka ======================== ########################


_PLUGINS_BY_DEPENDENCY = {
    "pyside6": "pyside6",
    "pyside6-essentials": "pyside6",
    "pyside6-addons": "pyside6",
    "pyside2": "pyside2",
    "pyqt6": "pyqt6",
    "pyqt5": "pyqt5",
}
"""пакет из [project].dependencies -> плагин Nuitka, без которого его не собрать: Qt-плагины
платформы, стили и переводы Nuitka кладёт в сборку только через свой плагин"""


def _requirement_name(spec: str) -> str:
    "нормализованное имя пакета из строки зависимости PEP 508: 'PySide6>=6.5; ...' -> 'pyside6'"

    match = re.match(r"\s*([A-Za-z0-9][A-Za-z0-9._-]*)", spec)
    return re.sub(r"[-_.]+", "-", match.group(1)).lower() if match else ""


def nuitka_plugins() -> list[str]:
    """Плагины Nuitka (--enable-plugins). Явный [tool.pyencase.nuitka].plugins - как задан
    (пустой список - ни одного); не задан - по зависимостям проекта: есть PySide6 - pyside6
    и т.п. (см. _PLUGINS_BY_DEPENDENCY). Проект без Qt плагин Qt не получает"""

    explicit = (_core.proj_conf.get("nuitka") or {}).get("plugins")
    if explicit is not None:
        return [str(plugin) for plugin in explicit]

    found = (
        _PLUGINS_BY_DEPENDENCY.get(_requirement_name(str(spec))) for spec in _core.proj_conf.get("dependencies") or []
    )
    return list(dict.fromkeys(plugin for plugin in found if plugin))


QT_TRANSLATIONS_DEST = "PySide6/Qt/translations"
"""куда в сборке кладутся переводы Qt (qt_translations) - туда, где их ищет Qt PySide6 рядом
с исполняемым файлом"""


def qt_translation_files() -> list[str]:
    """Переводы самой Qt в сборку (--include-data-files): [tool.pyencase.nuitka].qt_translations -
    имена каталогов без .qm ("qtbase_ru"). Nuitka кладёт переводы Qt только вместе с
    QtWebEngine - без этого стандартные окна Qt (выбор файла, вопросы) и меню полей ввода в
    сборке всегда по-английски. Каталога нет у установленного PySide6 - сборка без него, с
    предупреждением"""

    names = (_core.proj_conf.get("nuitka") or {}).get("qt_translations") or []
    if not names:
        return []

    spec = importlib.util.find_spec("PySide6")
    folder = Path(next(iter(spec.submodule_search_locations or []), "")) / "Qt" / "translations" if spec else None

    args = []
    for name in names:
        source = folder / f"{name}.qm" if folder else None
        if source is None or not source.is_file():
            shell.print(
                f"перевод Qt «{name}» не найден у PySide6 - в сборку не попадёт",
                shell.palette.BIYellow,
                shell.fillers.warning,
            )
            continue
        args.append(f"--include-data-files={source}={QT_TRANSLATIONS_DEST}/{source.name}")
    return args


def nuitka_version_info() -> list[str]:
    """Сведения о файле (свойства exe на Windows, Info.plist на macOS): продукт, компания,
    копирайт. Берутся из уже заданного - видимого имени (display_name), организации-издателя
    ([tool.pyencase.installer].vendor_org) и авторов ([project].authors); свои значения -
    product_name/company_name/copyright в [tool.pyencase.nuitka]. Компании нет нигде - опция
    не передаётся (в свойствах файла поле просто пустое)"""

    conf = _core.proj_conf
    nuitka = conf.get("nuitka") or {}

    product = nuitka.get("product_name") or _core.display_name()
    company = nuitka.get("company_name") or (conf.get("installer") or {}).get("vendor_org")
    authors = ", ".join(conf.get("author_names") or [])
    copyright_text = nuitka.get("copyright") or (f"© {date.today().year} {authors}" if authors else "")

    options = [f"--product-name={product}"]
    if company:
        options.append(f"--company-name={company}")
    if copyright_text:
        options.append(f"--copyright={copyright_text}")

    return options


def nuitka_interpret_and_compile(path_to_py: Path | str, *args: str) -> bool:
    """Скомпилировать path_to_py Nuitka'й с аргументами args - True при успехе. Вывод идёт на
    экран живьём, а хвост запоминается: упавшую сборку разбирает _report"""

    return _report(run_tee([*_python_tool("nuitka"), *args, str(path_to_py)]), "Nuitka")


FINGERPRINT_SUFFIX = ".fingerprint"
"""отпечаток выпускной сборки - рядом с её папкой (<имя>.dist.fingerprint), не внутри: в
пакет ему попадать незачем"""

_SKIPPED_PARTS = {"__pycache__", ".git", ".mypy_cache", ".ruff_cache", ".pytest_cache"}
"что в исходниках не влияет на сборку - кэши и служебные папки"


def build_fingerprint(compile_args: list[str]) -> str:
    """Отпечаток выпускной сборки: исходники (src_path - все файлы, кроме кэшей), pyproject.toml,
    uv.lock и аргументы Nuitka. Совпал с отпечатком готовой сборки - собирать заново незачем
    (см. pack_from_nuitka(reuse_fresh=True)). Строка штампа сборки в __init__.py пакета не
    считается: её переписывает каждая сборка (set_mod_meta), и отпечаток иначе не совпадал бы
    никогда"""

    conf = _core.proj_conf
    root = Path(str(conf.get("project_dir") or "."))
    src = root / str(conf["src_path"])
    stamped = src / str(conf["modname"]) / "__init__.py"
    stamp_lines = (_core.BUILD_STAMP_NAME.encode(), _core.LEGACY_BUILD_STAMP_NAME.encode())

    digest = hashlib.sha256()
    for path in sorted(src.rglob("*")):
        if not path.is_file() or path.suffix == ".pyc" or _SKIPPED_PARTS.intersection(path.parts):
            continue
        data = path.read_bytes()
        if path == stamped:
            data = b"".join(
                line for line in data.splitlines(keepends=True) if not line.lstrip().startswith(stamp_lines)
            )
        digest.update(str(path.relative_to(root)).encode())
        digest.update(data)

    for name in ("pyproject.toml", "uv.lock"):
        if (root / name).is_file():
            digest.update(name.encode())
            digest.update((root / name).read_bytes())

    digest.update("\0".join(compile_args).encode())
    return digest.hexdigest()


def _fingerprint_path() -> Path:
    dist = _core._dist_dir()
    return dist.with_name(dist.name + FINGERPRINT_SUFFIX)


def pack_from_nuitka_onefile() -> bool:
    """Build a portable Nuitka onefile folder without creating an OS installer.

    The application itself is a single executable in output/portable/. Configured
    vendor_data_dirs (for example DiskStream/vendor_tools) are copied beside it,
    because external command-line tools must remain discoverable next to the file.
    """
    conf = _core.proj_conf
    nuitka = conf.get("nuitka") or {}
    build_platform = current_platform()
    if build_platform.name not in {"linux", "windows"}:
        shell.print(
            "Однофайловая portable-сборка pyencase пока поддерживается только на Linux и Windows.",
            shell.palette.BIRed,
            shell.fillers.warning,
        )
        return False

    output_dir = _output_dir() / "portable"
    output_dir.mkdir(parents=True, exist_ok=True)
    configured_python_flags = nuitka.get("python_flags")
    python_flags = list(
        dict.fromkeys(str(flag) for flag in (["-m"] if configured_python_flags is None else configured_python_flags))
    )

    compile_args = [
        "--follow-imports",
        "--python-flag=-O",
        *(f"--python-flag={flag}" for flag in python_flags),
        "--assume-yes-for-downloads",
        f"--output-filename={build_platform.build_executable_name(conf['homename'], conf['version'])}",
        f"--output-dir={output_dir}",
        *nuitka_version_info(),
        f"--lto={nuitka.get('lto') or 'yes'}",
        "--noinclude-default-mode=error",
        "--noinclude-pytest-mode=nofollow",
        "--noinclude-setuptools-mode=nofollow",
        "--noinclude-unittest-mode=nofollow",
        "--onefile",
        f"--product-version={str(conf['version']).rsplit(' ')[0]}",
        "--deployment",
    ]

    plugins = nuitka_plugins()
    if plugins:
        compile_args.append(f"--enable-plugins={','.join(plugins)}")
    compile_args.extend(qt_translation_files())
    for module_name in nuitka.get("nofollow_import_to") or []:
        compile_args.append(f"--nofollow-import-to={module_name}")

    # --onefile implies standalone. Keep OS-specific icon/window settings, but
    # remove the standalone/app-dist mode selected by the normal installer build.
    platform_options = build_platform.nuitka_options(conf, debug=False)
    compile_args.extend(
        option for option in platform_options
        if option != "--standalone" and not option.startswith("--mode=app-dist")
    )

    executable = output_dir / build_platform.build_executable_name(conf["homename"], conf["version"])
    if executable.exists():
        executable.unlink()
    if not nuitka_interpret_and_compile(Path(f"{conf['src_path']}/{conf['modname']}"), *compile_args):
        return False
    if not executable.is_file():
        shell.print(
            f"Nuitka завершилась без ошибки, но portable-бинарник не найден: {executable}",
            shell.palette.BIRed,
            shell.fillers.warning,
        )
        return False

    from ._installer import _copy_vendor_data

    # These are generated payload files, not user data. Remove stale copies before
    # copying the current vendor_data_dirs into the portable folder.
    for dirname in (conf.get("installer") or {}).get("vendor_data_dirs") or []:
        stale = output_dir / dirname
        if stale.is_dir():
            shutil.rmtree(stale)
    _copy_vendor_data(output_dir)
    shell.print(f"Готово: portable onefile-сборка в {output_dir}", shell.palette.BIGreen, shell.fillers.caption)
    return True


def pack_from_nuitka(debug: bool = False, *, reuse_fresh: bool = False) -> bool:
    """Собрать проект Nuitka'й - True при успехе. debug - отладочная сборка: один файл,
    консольный вывод без буферизации, предупреждения о подозрительном коде и подробный
    отчёт о ходе компиляции; иначе - выпускная (--deployment).

    reuse_fresh - готовая выпускная сборка с тем же отпечатком (build_fingerprint: исходники и
    настройки не менялись) берётся как есть, без компиляции: так `make` после упавшей упаковки
    (не было Inno Setup - поставили) сразу упаковывает уже собранное. Отпечаток пишется после
    каждой удачной выпускной сборки и стирается перед новой"""

    conf = _core.proj_conf
    nuitka = conf.get("nuitka") or {}
    build_platform = current_platform()

    configured_python_flags = nuitka.get("python_flags")
    python_flags = list(
        dict.fromkeys(str(flag) for flag in (["-m"] if configured_python_flags is None else configured_python_flags))
    )

    compile_args = [
        "--follow-imports",
        "--python-flag=-O",
        *(f"--python-flag={flag}" for flag in python_flags),
        "--assume-yes-for-downloads",
        f"--output-filename={build_platform.build_executable_name(conf['homename'], conf['version'])}",
        f"--output-dir={_output_dir()}",
        *nuitka_version_info(),
        f"--lto={nuitka.get('lto') or 'yes'}",
        # [tool.pyencase.nuitka].lto: "yes" - лучшая оптимизация, но линковка однопоточная и
        # на большом проекте идёт десятки минут; "no" - сборка в разы быстрее; "auto" - решает Nuitka
        ## размер сборки: пакеты для тестов и установки в рантайме не нужны
        "--noinclude-default-mode=error",
        "--noinclude-pytest-mode=nofollow",
        "--noinclude-setuptools-mode=nofollow",
        "--noinclude-unittest-mode=nofollow",
    ]

    plugins = nuitka_plugins()
    if plugins:
        compile_args.append(f"--enable-plugins={','.join(plugins)}")

    compile_args.extend(qt_translation_files())

    for module_name in nuitka.get("nofollow_import_to") or []:
        compile_args.append(f"--nofollow-import-to={module_name}")
        # тяжёлые зависимости, которые в рантайме не нужны или не компилируются - см.
        # nofollow_import_to в example_pyproject.toml

    if debug:
        compile_args.extend(
            [
                "--product-version=000.0.0",
                "--onefile",
                *(f"--python-flag={flag}" for flag in ("-S", "-u", "-B") if flag not in python_flags),
                "--warn-implicit-exceptions",
                "--warn-unusual-code",
                "--prefer-source-code",
                "--show-progress",
                "--show-memory",
                "--show-modules",
            ]
        )
    else:
        compile_args.extend(
            [
                f"--product-version={str(conf['version']).rsplit(' ')[0]}",
                "--deployment",
            ]
        )

    compile_args.extend(build_platform.nuitka_options(conf, debug=debug))
    # иконка, режим сборки (.dist/.app), консоль - см. _platform

    if debug:
        return nuitka_interpret_and_compile(Path(f"{conf['src_path']}/{conf['modname']}"), *compile_args)

    fingerprint = build_fingerprint(compile_args)
    stamp = _fingerprint_path()
    if reuse_fresh and _core._dist_dir().is_dir() and stamp.is_file() and stamp.read_text() == fingerprint:
        shell.print(
            f"Сборка свежая - исходники и настройки не менялись с прошлой ({_core._dist_dir()}), "
            "компиляцию пропускаю; собрать заново - команда build",
            shell.palette.BIGreen,
            shell.fillers.caption,
        )
        return True

    stamp.unlink(missing_ok=True)
    # до компиляции: прерванная или упавшая сборка не должна сойти за свежую
    if not nuitka_interpret_and_compile(Path(f"{conf['src_path']}/{conf['modname']}"), *compile_args):
        return False
    stamp.parent.mkdir(parents=True, exist_ok=True)
    stamp.write_text(fingerprint)
    return True
