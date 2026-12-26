"""
Упаковка готовой сборки в системный пакет (.deb на Linux, Inno Setup .exe на
Windows, .dmg на macOS) и её доставка: в [tool.pyencase].deploy_dir (см.
install_package) или в любую указанную папку (см. copy_package_to).
"""

import html
import os
import platform
import re
import shutil
import sys
import uuid
from dataclasses import dataclass
from pathlib import Path
from subprocess import run

from . import _core
from ._core import _dist_dir, _output_dir, shell
from ._platform import current_platform


def find_executable(dist_dir: Path, homename: str, extension: str) -> Path:
    "исполняемый файл, который Nuitka --standalone оставила внутри dist_dir"

    matches = list(dist_dir.glob(f"{homename}_*.{extension}"))
    if not matches:
        raise FileNotFoundError(f"не нашли {homename}_*.{extension} в {dist_dir}")

    return matches[0]


def _vendor_excludes() -> list[str]:
    return list(_core.proj_conf["installer"].get("vendor_exclude") or [])


def _is_vendor_data_file(path: Path) -> bool:
    """Файл достоин попасть в заводскую копию vendor-данных - см.
    [tool.pyencase.installer].vendor_exclude (glob-паттерны, например "*.yaml",
    "readme.txt" - дев-документация/исходники, приложению не нужны) + всегда
    исключённый служебный .git сабмодуля."""

    if ".git" in path.parts:
        return False

    return not any(path.match(pattern) for pattern in _vendor_excludes())


def _copy_vendor_data(destination_root: Path, *, exclude_dirs: set[str] | None = None):
    """Copy vendor_data_dirs beside the app, except source dirs embedded in onefile."""
    excluded = {Path(name).as_posix() for name in (exclude_dirs or set())}
    for dirname in _core.proj_conf["installer"].get("vendor_data_dirs") or []:
        source = Path(dirname)
        if source.as_posix() in excluded:
            continue
        if not source.is_dir():
            continue

        for item in source.rglob("*"):
            if item.is_dir() or not _is_vendor_data_file(item):
                continue

            target = destination_root / dirname / item.relative_to(source)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(item, target)


def _vendor_org() -> str:
    "org-папка установки ({app}\\<vendor_org> на винде, /opt/<vendor_org> на линуксе) - см. vendor_org в конфиге"

    return str(_core.proj_conf["installer"].get("vendor_org") or _core.proj_conf["homename"])


def _language() -> str:
    """язык, на котором установщик говорит с пользователем: мастер Inno Setup, памятка в
    .dmg - [tool.pyencase.installer].language, по умолчанию русский"""

    return str(_core.proj_conf["installer"].get("language") or "russian")


######################## ======================== имена пакетов ======================== ########################
# Одно место, где пакет получает имя: и сборка, и поиск уже собранного (copy_package_to) берут его отсюда


def _package_name() -> str:
    """имя пакета для .deb/.dmg и папки установки на Linux. Debian Policy: только строчные,
    цифры, -, +, . (подчёркивание НЕ входит), а modname - имя python-пакета, в нём "_"
    обычное дело - поэтому на дефис. Тем же именем становятся /opt-папка, симлинк /usr/bin,
    .desktop и MIME-тип"""

    return str(_core.proj_conf["modname"]).lower().replace("_", "-")


def deb_path(output_dir: Path) -> Path:
    return output_dir / f"{_package_name()}_{_core.proj_conf['version']}_{_debian_arch()}.deb"


def _windows_installer_basename() -> str:
    "имя setup.exe без расширения (OutputBaseFilename в .iss)"

    return f"{_core.proj_conf['homename']}_{_core.proj_conf['version']}_setup"


def windows_installer_path(output_dir: Path) -> Path:
    return output_dir / f"{_windows_installer_basename()}.exe"


def dmg_path(output_dir: Path) -> Path:
    return output_dir / f"{_package_name()}_{_core.proj_conf['version']}_{platform.machine()}.dmg"


######################## ======================== сборка и доставка ======================== ########################


def install_package(*, force: bool | None = None):
    """Собрать системный пакет из уже готовой сборки Nuitka (output/<имя_пакета>.dist/,
    на macOS - <имя_пакета>.app; см. `python -m tools.pyencase make`): .deb на linux
    (/opt/<vendor_org>/<пакет> + симлинк в /usr/bin), инсталлятор Inno Setup (.exe) на
    windows (Program Files\\<vendor_org>\\<Имя>), образ .dmg на macOS - требует секцию
    [tool.pyencase.installer] в pyproject.toml проекта (см.
    example_pyproject.toml). vendor_data_dirs (заводские данные: конфиги, темы,
    шрифты) едут рядом с бинарником read-only, per-user копию досевает уже само
    приложение при первом старте - это забота самого проекта, не installer'а.

    force - см. deploy_package()/_confirm() - -y/--yes/-n/--no из командной строки"""

    if "installer" not in _core.proj_conf:
        shell.print(
            "Нет секции [tool.pyencase.installer] в pyproject.toml - см. example_pyproject.toml",
            shell.palette.BIRed,
            shell.fillers.warning,
        )
        return 1

    dist_dir = _dist_dir()

    if not dist_dir.is_dir():
        shell.print(
            f"{dist_dir} не найден - сначала соберите Nuitka`й: python -m tools.pyencase make",
            shell.palette.BIRed,
            shell.fillers.warning,
        )
        return 1

    output_dir = _output_dir()

    package_path = current_platform().build_installer(dist_dir, output_dir)

    shell.print(f"Готово: {package_path}", shell.palette.BIGreen, shell.fillers.caption)

    deploy_package(package_path, force=force)

    return 0


def deploy_package(package_path: Path, *, force: bool | None = None):
    """скопировать готовый пакет (см. install_package) в deploy_dir из
    [tool.pyencase] (например сетевая шара с готовыми сборками) - если он вообще
    задан в pyproject.toml, ЕСТЬ ПРЯМО СЕЙЧАС (сеть/шара могут быть недоступны в
    моменте - не роняем сборку из-за этого) и пользователь подтвердил копирование.
    Любой из трёх случаев - тихо ничего не делаем, deploy_dir тут удобство, а не
    обязательный шаг.

    force - см. _confirm(): -y/--yes/-n/--no из командной строки решают за
    пользователя, без единого вопроса"""

    deploy_dir_conf = _core.proj_conf.get("deploy_dir")
    if not deploy_dir_conf:
        return

    deploy_dir = Path(str(deploy_dir_conf))

    if not deploy_dir.is_dir():
        shell.print(
            f"deploy_dir не найден или недоступен ({deploy_dir}) - копирование пропущено",
            shell.palette.BIYellow,
            shell.fillers.warning,
        )
        return

    if not _confirm(f"Скопировать {package_path.name} в {deploy_dir}?", force=force):
        return

    _publish(package_path, deploy_dir / package_path.name)


def deploy_dist_dir(*, force: bool | None = None):
    """скопировать ЦЕЛИКОМ папку сборки (см. _dist_dir - Nuitka --standalone, до
    какой-либо упаковки в системный пакет) в deploy_dir - та же осторожная логика,
    что и у deploy_package (см. её докстринг): нет deploy_dir в конфиге / он
    недоступен / сборки ещё нет / отказ подтверждения - тихо ничего не делаем.

    Отдельная функция, а не переиспользование deploy_package: та копирует ОДИН
    файл (готовый .deb/.exe), здесь же нужно скопировать целую ДИРЕКТОРИЮ (см.
    "build"/"make_nuitka" в main() - они останавливаются на голой Nuitka-сборке,
    без упаковки, и посылать им нечего, кроме самой этой папки)"""

    deploy_dir_conf = _core.proj_conf.get("deploy_dir")
    if not deploy_dir_conf:
        return

    deploy_dir = Path(str(deploy_dir_conf))

    if not deploy_dir.is_dir():
        shell.print(
            f"deploy_dir не найден или недоступен ({deploy_dir}) - копирование пропущено",
            shell.palette.BIYellow,
            shell.fillers.warning,
        )
        return

    dist_dir = _dist_dir()
    if not dist_dir.is_dir():
        return
        # сборка не удалась (или это не --standalone) - копировать нечего

    if not _confirm(f"Скопировать папку сборки {dist_dir.name} в {deploy_dir}?", force=force):
        return

    _publish(dist_dir, deploy_dir / dist_dir.name)


def copy_package_to(destination: Path) -> int:
    """скопировать уже собранный пакет-установщик (см. install_package) в папку - на
    флешку, в общую папку и т.п. Тем же осторожным копированием, что и выкладка в
    deploy_dir (см. _publish), но без вопроса: папку человек назвал сам. 0 - скопировано"""

    if "installer" not in _core.proj_conf:
        shell.print(
            "Нет секции [tool.pyencase.installer] в pyproject.toml - пакет не собирается, копировать нечего",
            shell.palette.BIRed,
            shell.fillers.warning,
        )
        return 1

    package_path = current_platform().package_path(_output_dir())
    if not package_path.is_file():
        shell.print(
            f"{package_path} не найден - сначала соберите пакет: python -m tools.pyencase make (или installer)",
            shell.palette.BIRed,
            shell.fillers.warning,
        )
        return 1

    if not destination.is_dir():
        shell.print(
            f"Папки {destination} нет (флешка не подключена?)",
            shell.palette.BIRed,
            shell.fillers.warning,
        )
        return 1

    return 0 if _publish(package_path, destination / package_path.name) else 1


def _publish(source: Path, target: Path) -> bool:
    """скопировать готовый пакет (файл) или папку сборки так, чтобы на месте назначения
    (сетевая шара, флешка) никогда не лежало недописанное под настоящим именем: сначала
    под временным (<имя>.part), сверка размера, потом переименование.

    Копирует shutil.copy2, а не copyfile: на Windows (Python 3.12+) это родной
    CopyFile2 - тот же путь, что у Проводника; copyfile пишет сам кусками по 1 МБ, и
    на сетевой шаре Windows это может оборваться посреди файла (OSError: [Errno 22]
    Invalid argument), оставив обрубок setup.exe. Ошибка - не трейсбек на всю
    команду: пакет уже собран, доставка - удобство, достаточно понятно сказать, что не
    вышло и где лежит пакет"""

    partial = target.with_name(target.name + ".part")

    try:
        _remove(partial)
        if source.is_dir():
            shutil.copytree(source, partial)
            _remove(target)
            # папку поверх папки os.replace на Windows не переименует
        else:
            shutil.copy2(source, partial)
            copied, expected = partial.stat().st_size, source.stat().st_size
            if copied != expected:
                raise OSError(f"скопировалось {copied} байт из {expected}")
        os.replace(partial, target)
    except OSError as exc:
        _remove(partial)
        shell.print(
            f"Не удалось скопировать {source.name} в {target.parent}: {exc}\n"
            f"Пакет цел и лежит в {source.parent} - скопируйте его вручную",
            shell.palette.BIRed,
            shell.fillers.warning,
        )
        return False

    shell.print(f"Скопировано в {target}", shell.palette.BIGreen, shell.fillers.caption)
    return True


def _remove(path: Path):
    "удалить файл или папку, если есть - остатки прошлой неудачной выкладки"

    if path.is_dir():
        shutil.rmtree(path, ignore_errors=True)
    elif path.exists():
        path.unlink()


def _confirm(question: str, *, force: bool | None = None) -> bool:
    """простой y/n в консоли. Вне интерактивного терминала (CI, вызов из скрипта,
    агент без stdin) - False без единого вопроса, а не зависание на input(): не
    у кого спрашивать. isatty() - первая линия защиты, но в MSYS/git-bash на
    Windows даже перенаправленный /dev/null иногда всё равно отвечает True - на
    этот случай input() дополнительно обёрнут в try/except EOFError, а не падает
    голым трейсбеком.

    force - ответ уже решён снаружи флагом командной строки (-y/--yes/-n/--no,
    см. main()) - тогда вопрос вообще не задаётся, ни интерактивно, ни через
    isatty()-эвристику выше"""

    if force is not None:
        shell.print(
            f"{question} - {'да' if force else 'нет'} (флаг -y/--yes или -n/--no)",
            shell.palette.BIYellow,
            shell.fillers.caption,
        )
        return force

    if not sys.stdin.isatty():
        shell.print(
            f"{question} - терминал не интерактивный, пропускаем без подтверждения",
            shell.palette.BIYellow,
            shell.fillers.warning,
        )
        return False

    try:
        answer = input(f"{question} [y/N] ").strip().lower()
    except EOFError:
        shell.print(
            f"{question} - stdin пуст, пропускаем без подтверждения",
            shell.palette.BIYellow,
            shell.fillers.warning,
        )
        return False

    return answer in ("y", "yes", "д", "да")


_ARCH_MAP = {"x86_64": "amd64", "aarch64": "arm64", "armv7l": "armhf"}
"platform.machine() -> имя архитектуры в терминах Debian (dpkg --print-architecture)"


def _debian_arch() -> str:
    return _ARCH_MAP.get(platform.machine(), platform.machine())


def _build_deb(dist_dir: Path, output_dir: Path) -> Path:
    """Собрать .deb из готовой Nuitka --standalone сборки. Устанавливает в
    /opt/<vendor_org>/<пакет>/ (самодостаточный бандл со своими библиотеками, как
    у Chrome/Slack/VSCode - НЕ /usr/lib, там ожидают систему пакетной зависимости
    между .so, а Nuitka всё носит с собой) + симлинк /usr/bin/<пакет> для запуска
    из любого места + .desktop-запись.

    Апдейт по версии: Package остаётся тем же именем при каждой сборке, а Version -
    из pyproject.toml - этого достаточно, чтобы dpkg сам считал новый .deb
    обновлением уже стоящего пакета (не отдельным новым), а не заменой: при `dpkg -i`
    он САМ удаляет файлы, которые были в СТАРОЙ версии пакета, но которых нет в
    новой. Бинарник дополнительно переименовываем в СТАБИЛЬНОЕ имя (без версии в
    названии файла, как кладёт Nuitka) - не полагаемся только на diff dpkg, симлинк
    /usr/bin/<пакет> при этом тоже не нужно переписывать на новый путь при апдейте."""

    vendor_org = _vendor_org()
    # регистр как задан, без .lower(): vendor_org - бренд (обычно совпадает с
    # setOrganizationName самого приложения), а Debian Policy требует строчных только
    # у имени пакета (см. _package_name), не у папки в /opt
    package_name = _package_name()
    version = str(_core.proj_conf["version"])
    arch = _debian_arch()
    homename = str(_core.proj_conf["homename"])

    executable = find_executable(dist_dir, homename, "bin")

    staging = output_dir / "deb" / f"{package_name}_{version}_{arch}"
    if staging.exists():
        shutil.rmtree(staging)

    install_dir = staging / "opt" / vendor_org / package_name
    shutil.copytree(dist_dir, install_dir)

    stable_exe_name = package_name
    (install_dir / executable.name).rename(install_dir / stable_exe_name)

    _copy_vendor_data(install_dir)
    icon_path = _copy_deb_icon(install_dir)

    bin_dir = staging / "usr" / "bin"
    bin_dir.mkdir(parents=True)
    (bin_dir / package_name).symlink_to(f"/opt/{vendor_org}/{package_name}/{stable_exe_name}")

    associations = file_associations()
    mime_types = [_mime_type(package_name, association) for association in associations]
    _write_desktop_entry(staging, package_name, _core.display_name(), icon_path, vendor_org, mime_types)

    needs_mime_hooks = bool(associations)
    if associations:
        _write_mime_package_xml(staging, package_name, associations)

    debian_dir = staging / "DEBIAN"
    debian_dir.mkdir()
    (debian_dir / "control").write_text(_control_file(package_name, version, arch), encoding="utf-8")
    data = user_data()
    if data is not None:
        (debian_dir / "templates").write_text(_user_data_templates(package_name, data), encoding="utf-8")
    if needs_mime_hooks or data is not None:
        _write_maintainer_scripts(debian_dir, package_name, data)

    package_path = deb_path(output_dir)
    _run_dpkg_deb(staging, package_path)

    return package_path


@dataclass(frozen=True)
class FileAssociation:
    """файлы, которые открывает приложение (запуск с путём к файлу первым аргументом) -
    запись [tool.pyencase.installer].file_associations"""

    extension: str
    "расширение с точкой: .vcbl"
    name: str
    "название типа файла для людей (Windows - в списке программ, Linux - описание MIME-типа)"
    default: bool
    """True - приложение открывает такой файл двойным щелчком (обработчик по умолчанию):
    для своего расширения, которое больше никто не открывает. False - только "Открыть с
    помощью": расширение общее и занятое (.db - обычно СУБД-инструментом), отбирать его
    не наше дело"""


def file_associations() -> list[FileAssociation]:
    "ассоциации проекта (см. FileAssociation), без них - пустой список"

    entries = _core.proj_conf["installer"].get("file_associations") or []
    return [
        FileAssociation(
            extension=entry["extension"],
            name=entry.get("name") or _core.display_name(),
            default=bool(entry.get("default", False)),
        )
        for entry in entries
    ]


def _mime_type(package_name: str, association: FileAssociation) -> str:
    """MIME-тип файлов ассоциации - свой, производный от пакета и расширения (my-app и
    ".db" -> "application/x-my-app-db"), не переиспользующий чужой существующий (для ".db"
    это была бы application/vnd.sqlite3): тот уже занят системным glob'ом, свой тип
    просто добавляет это приложение в список "Открыть с помощью", не отбирая обработчик
    по умолчанию. У своего расширения тип и так ничей - приложение, объявившее его
    единственным, и открывает его двойным щелчком"""

    return f"application/x-{package_name.lower()}-{association.extension.lstrip('.').lower()}"


def _copy_deb_icon(install_dir: Path) -> Path:
    icon_source = Path(_core.proj_conf["icon"])
    icon_dest = install_dir / icon_source.name
    shutil.copy2(icon_source, icon_dest)
    return icon_dest


def _write_desktop_entry(
    staging: Path,
    package_name: str,
    visible_name: str,
    icon_path: Path,
    vendor_org: str,
    mime_types: list[str] | None = None,
):
    """пункт меню приложений (.desktop). visible_name - _core.display_name(): то, что видит
    пользователь в меню; имя файла/Exec остаются от package_name (от них зависят обновление и запуск)"""

    apps_dir = staging / "usr" / "share" / "applications"
    apps_dir.mkdir(parents=True)

    icon_installed_path = f"/opt/{vendor_org}/{package_name}/{icon_path.name}"

    # %f - путь к файлу, которым запустили (двойной клик/"Открыть с помощью") -
    # без него файловый менеджер звал бы Exec БЕЗ аргумента вовсе, тем же путём,
    # что и голый запуск из меню; см. _mime_type/MimeType= ниже
    exec_line = f"Exec=/usr/bin/{package_name} %f\n" if mime_types else f"Exec=/usr/bin/{package_name}\n"
    mime_line = "MimeType=" + "".join(f"{mime_type};" for mime_type in mime_types) + "\n" if mime_types else ""

    content = (
        "[Desktop Entry]\n"
        "Type=Application\n"
        f"Name={visible_name}\n"
        f"Comment={_core.proj_conf.get('description') or ''}\n" + exec_line + f"Icon={icon_installed_path}\n"
        "Terminal=false\n"
        "Categories=Utility;\n" + mime_line
    )
    (apps_dir / f"{package_name}.desktop").write_text(content, encoding="utf-8")


def _write_mime_package_xml(staging: Path, package_name: str, associations: list[FileAssociation]):
    """shared-mime-info XML (/usr/share/mime/packages/<пакет>.xml) - объявляет свои
    MIME-типы ассоциаций (см. _mime_type) и их glob (*<расширение>). Добавляет ТИП в
    систему - не переопределяет вес/приоритет уже существующего типа с тем же glob'ом (см.
    _mime_type про application/vnd.sqlite3 у ".db")"""

    mime_dir = staging / "usr" / "share" / "mime" / "packages"
    mime_dir.mkdir(parents=True)

    types = "".join(
        f'  <mime-type type="{_mime_type(package_name, association)}">\n'
        f"    <comment>{html.escape(association.name)}</comment>\n"
        f'    <glob pattern="*{association.extension}"/>\n'
        "  </mime-type>\n"
        for association in associations
    )
    content = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<mime-info xmlns="http://www.freedesktop.org/standards/shared-mime-info">\n' + types + "</mime-info>\n"
    )
    (mime_dir / f"{package_name}.xml").write_text(content, encoding="utf-8")


_CACHE_UPDATE = """
if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database -q /usr/share/applications || true
fi

if command -v update-mime-database >/dev/null 2>&1; then
    update-mime-database /usr/share/mime || true
fi
"""
"""часть и postinst, и postrm: и после установки, и после удаления пакета нужно одно и то
же - перестроить кэши desktop-database/mime-database под текущий (уже изменившийся) набор
.desktop/mime-XML файлов. `|| true` - не валить установку/удаление пакета целиком, если
эти утилиты (shared-mime-info/desktop-file-utils) на голой системе не стоят вовсе - тогда
ассоциация просто не подхватится сама, не более того"""

_DEBCONF = "${DEBCONF_CONFMODULE:-/usr/share/debconf/confmodule}"
"""debconf скриптов пакета (DEBCONF_CONFMODULE - подменить в проверках, где настоящий debconf
не нужен). Подключается в самом начале: при подключении скрипт перезапускается под
фронтендом debconf и выполняется заново с начала"""


def _write_maintainer_scripts(debian_dir: Path, package_name: str, data: "UserData | None"):
    """postinst/postrm (dpkg-deb требует их исполняемыми, 0755): кэши ассоциаций (см.
    _CACHE_UPDATE) и, если задано user_data, данные пользователей при удалении (см.
    _user_data_postrm). postinst с user_data подключает debconf - так тот узнаёт вопрос
    пакета (DEBIAN/templates) ещё при установке"""

    postinst = "#!/bin/sh\nset -e\n"
    postrm = "#!/bin/sh\nset -e\n"
    if data is not None:
        postinst += f'\nif [ -e "{_DEBCONF}" ]; then\n    . "{_DEBCONF}"\nfi\n'
        postrm += _user_data_postrm(package_name, data)
    postinst += _CACHE_UPDATE
    postrm += _CACHE_UPDATE

    for name, content in (("postinst", postinst), ("postrm", postrm)):
        script_path = debian_dir / name
        script_path.write_text(content, encoding="utf-8")
        script_path.chmod(0o755)


######################## ======================== данные пользователя при удалении ======================== ########################


@dataclass(frozen=True)
class UserData:
    """что приложение хранит у пользователя - по именам Qt-приложения
    (QCoreApplication.setOrganizationName/setApplicationName): папки QStandardPaths
    (AppConfigLocation, AppDataLocation, кэш) и QSettings по умолчанию -
    [tool.pyencase.installer].user_data = { organization = ..., application = ... }"""

    organization: str
    application: str

    def linux_paths(self) -> list[str]:
        "пути от домашней папки пользователя, как их раскладывает Qt на Linux"

        org, app = self.organization, self.application
        return [f".config/{org}/{app}", f".config/{org}/{app}.conf", f".local/share/{org}/{app}", f".cache/{org}/{app}"]

    def linux_parents(self) -> list[str]:
        "папки организации - убрать, если опустели"

        return [f".config/{self.organization}", f".local/share/{self.organization}", f".cache/{self.organization}"]


def user_data() -> UserData | None:
    "данные пользователя приложения (см. UserData), None - установщик их не трогает"

    entry = _core.proj_conf["installer"].get("user_data")
    if not entry:
        return None
    return UserData(organization=str(entry["organization"]), application=str(entry["application"]))


_USER_DATA_QUESTION = {
    "russian": (
        "Удалить также настройки и данные программы?",
        "Всё, что программа хранит у пользователя: настройки, свои и доставленные "
        "конфигурации, картотеку устройств, журнал.",
    ),
    "english": (
        "Also remove the program settings and data?",
        "Everything the program keeps for the user: settings, own and delivered "
        "configurations, the device list, the log.",
    ),
}
"вопрос при удалении: (вопрос, пояснение) по языку установщика (см. _language)"


def _user_data_question(language: str | None = None) -> tuple[str, str]:
    return _USER_DATA_QUESTION.get((language or _language()).lower(), _USER_DATA_QUESTION["english"])


def _user_data_templates(package_name: str, data: UserData) -> str:
    """DEBIAN/templates - вопрос debconf "удалить и данные" (boolean, по умолчанию нет):
    английский - основной, русский - Description-ru.UTF-8. Пути - для всех пользователей"""

    paths = ", ".join(f"~/{path}" for path in data.linux_paths())
    question_en, detail_en = _USER_DATA_QUESTION["english"]
    question_ru, detail_ru = _USER_DATA_QUESTION["russian"]
    return (
        f"Template: {package_name}/remove-user-data\n"
        "Type: boolean\n"
        "Default: false\n"
        f"Description: {question_en}\n"
        f" {detail_en} For every user: {paths}\n"
        f"Description-ru.UTF-8: {question_ru}\n"
        f" {detail_ru} У всех пользователей: {paths}\n"
    )


def _user_data_removal_sh(data: UserData) -> str:
    """кусок sh: убрать данные (см. UserData.linux_paths) у всех пользователей - людей
    (uid от 1000) и root, у кого есть домашняя папка; опустевшие папки организации - тоже"""

    removals = " ".join(f'"$home/{path}"' for path in data.linux_paths())
    parents = " ".join(f'"$home/{path}"' for path in data.linux_parents())
    return (
        "getent passwd | while IFS=: read -r _name _password uid _gid _gecos home _shell; do\n"
        "    case \"$uid\" in ''|*[!0-9]*) continue ;; esac\n"
        '    if [ "$uid" -lt 1000 ] && [ "$uid" -ne 0 ]; then continue; fi\n'
        '    [ -d "$home" ] || continue\n'
        f"    rm -rf {removals}\n"
        f"    for parent in {parents}; do\n"
        '        rmdir "$parent" 2>/dev/null || true\n'
        "    done\n"
        "done\n"
    )


def _user_data_postrm(package_name: str, data: UserData) -> str:
    """часть postrm: удаление пакета (apt remove) спрашивает через debconf, удалить ли и
    данные пользователей (по умолчанию нет; без терминала, например из «Центра
    приложений», - ответ по умолчанию); полное удаление (apt purge) убирает их без
    вопроса и забывает ответ. Обновление (postrm upgrade) ничего не трогает. По правилам
    Debian пакет домашние папки не трогает - здесь это осознанное решение хозяина проекта"""

    template = f"{package_name}/remove-user-data"
    return (
        '\nif { [ "$1" = "remove" ] || [ "$1" = "purge" ]; } && [ -e "' + _DEBCONF + '" ]; then\n'
        '    . "' + _DEBCONF + '"\n'
        "fi\n"
        "\nremove_user_data=\n"
        'if [ "$1" = "remove" ] && command -v db_input >/dev/null 2>&1; then\n'
        f"    db_input high {template} || true\n"
        "    db_go || true\n"
        f'    if db_get {template} && [ "$RET" = "true" ]; then\n'
        "        remove_user_data=1\n"
        "    fi\n"
        "fi\n"
        'if [ "$1" = "purge" ]; then\n'
        "    remove_user_data=1\n"
        "fi\n"
        '\nif [ -n "$remove_user_data" ]; then\n'
        + "".join("    " + line + "\n" for line in _user_data_removal_sh(data).splitlines())
        + "fi\n"
        '\nif [ "$1" = "purge" ] && command -v db_purge >/dev/null 2>&1; then\n'
        "    db_purge || true\n"
        "fi\n"
    )


def _pascal_quoted(text: str) -> str:
    "строка Pascal в [Code] Inno: в одинарных кавычках, кавычка внутри - удвоенная"

    return "'" + text.replace("'", "''") + "'"


def _user_data_iss() -> str:
    """[CustomMessages] и [Code] для .iss: после удаления (не тихого) - вопрос "удалить и
    данные" (по умолчанию нет); да - папки приложения в %LOCALAPPDATA% и %APPDATA% и ключ
    реестра HKCU\\Software\\<организация>\\<приложение> (QSettings по умолчанию на Windows),
    опустевшие папки и ключ организации - тоже. Обновление поверх установленной версии
    деинсталлятор не запускает - вопроса нет. Пусто, если user_data не задано"""

    data = user_data()
    if data is None:
        return ""

    question, detail = _user_data_question()
    org, app = data.organization, data.application
    local = _pascal_quoted("{localappdata}\\" + org + "\\" + app)
    roaming = _pascal_quoted("{userappdata}\\" + org + "\\" + app)
    local_org = _pascal_quoted("{localappdata}\\" + org)
    roaming_org = _pascal_quoted("{userappdata}\\" + org)
    app_key = _pascal_quoted("Software\\" + org + "\\" + app)
    org_key = _pascal_quoted("Software\\" + org)
    return (
        "\n[CustomMessages]\n"
        f"RemoveUserData={_iss_text(question)}%n%n{_iss_text(detail)}\n"
        "\n[Code]\n"
        "procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);\n"
        "begin\n"
        "  if (CurUninstallStep = usPostUninstall) and (not UninstallSilent) then\n"
        "    if MsgBox(ExpandConstant('{cm:RemoveUserData}') + #13#10#13#10 + "
        f"ExpandConstant({local}), mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then\n"
        "    begin\n"
        f"      DelTree(ExpandConstant({local}), True, True, True);\n"
        f"      DelTree(ExpandConstant({roaming}), True, True, True);\n"
        f"      RegDeleteKeyIncludingSubkeys(HKCU, {app_key});\n"
        f"      RemoveDir(ExpandConstant({local_org}));\n"
        f"      RemoveDir(ExpandConstant({roaming_org}));\n"
        f"      RegDeleteKeyIfEmpty(HKCU, {org_key});\n"
        "    end;\n"
        "end;\n"
    )


def _control_file(package_name: str, version: str, arch: str) -> str:
    maintainer = (_core.proj_conf.get("author_bio") or "unknown").splitlines()[0] or "unknown"

    depends = ["libc6 (>= 2.31)"]
    # Nuitka --standalone тащит зависимости (например PySide6/Qt) с собой
    # (rpath на свои .so рядом с бинарником) - системе не нужны ни python3, ни
    # системные копии этих библиотек. Минимальный базовый Depends без
    # dpkg-shlibdeps - можно уточнить точнее позже, если на совсем голой
    # системе не хватит какой-то низкоуровневой библиотеки
    depends.extend(_core.proj_conf["installer"].get("depends") or [])
    if user_data() is not None:
        depends.append("debconf (>= 0.5) | debconf-2.0")
        # вопрос при удалении (см. _user_data_postrm) - через debconf
    # installer.depends - НЕ про сам собранный бинарник (тот самодостаточен
    # благодаря --standalone выше), а про системные CLI-утилиты, которые
    # приложение зовёт из PATH в рантайме (например gpioinfo/i2cdetect/lsusb -
    # так их поставит apt при установке .deb, без ручного docs-списка "поставь
    # ещё вот это")

    return (
        f"Package: {package_name}\n"
        f"Version: {version}\n"
        "Section: utils\n"
        "Priority: optional\n"
        f"Architecture: {arch}\n"
        f"Depends: {', '.join(depends)}\n"
        f"Maintainer: {maintainer}\n"
        f"Description: {_core.proj_conf.get('description') or package_name}\n"
    )


def _run_dpkg_deb(staging: Path, deb_path: Path):
    try:
        run(
            ["dpkg-deb", "--build", "--root-owner-group", str(staging), str(deb_path)],
            check=True,
        )
    except FileNotFoundError as exc:
        raise FileNotFoundError(
            "dpkg-deb не найден - .deb можно собрать только на Debian-based дистрибутиве (Ubuntu/Debian/Mint/...)"
        ) from exc


FIRST_LAUNCH_NOTES = {
    "russian": (
        "Первый запуск.txt",
        """{name} - первый запуск

Перетащите «{name}» в папку «Программы».

Программа не подписана сертификатом разработчика Apple, поэтому при первом запуске
macOS скажет, что не может проверить разработчика. Это нужно сделать один раз:

1. Откройте «Программы» в Finder.
2. Нажмите на «{name}» правой кнопкой (или с Control) и выберите «Открыть».
3. В появившемся окне нажмите «Открыть».

Дальше программа запускается обычным двойным щелчком.

Если macOS пишет, что программа «повреждена», выполните в Терминале:
    xattr -dr com.apple.quarantine "/Applications/{name}.app"
""",
    ),
    "english": (
        "First launch.txt",
        """{name} - first launch

Drag "{name}" to the Applications folder.

The app is not signed with an Apple developer certificate, so on the first launch
macOS will say it cannot verify the developer. You need to do this once:

1. Open Applications in Finder.
2. Right-click (or Control-click) "{name}" and choose Open.
3. Click Open in the dialog that appears.

After that the app starts with a normal double-click.

If macOS says the app "is damaged", run in Terminal:
    xattr -dr com.apple.quarantine "/Applications/{name}.app"
""",
    ),
}
"""памятка внутри .dmg (см. _build_dmg): язык - [tool.pyencase.installer].language (см.
_language), имя файла и текст. Языка нет в словаре - английская"""


def _build_dmg(app_dir: Path, output_dir: Path) -> Path:
    """Собрать образ .dmg из готового бандла Nuitka (<пакет>.app, см.
    _platform.MacPlatform): внутри - сам бандл под видимым именем продукта, ярлык на
    «Программы» (перетащить туда - и установлено) и памятка про первый запуск
    неподписанной программы.

    Заводские данные (vendor_data_dirs) - внутрь бандла, рядом с исполняемым файлом
    (Contents/MacOS): приложение ищет их рядом с sys.executable, как и на других ОС.
    После этого бандл переподписывается ad-hoc: подпись, которую поставила Nuitka, с
    добавленными файлами уже не сходится, а бандл с несошедшейся подписью Apple
    Silicon не запустит вовсе. Копия - с символическими ссылками как есть (у
    Qt-фреймворков внутри бандла они обязательны)."""

    display_name = _core.display_name()
    version = str(_core.proj_conf["version"])
    package_name = _package_name()

    staging = output_dir / "dmg" / f"{package_name}_{version}"
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True)

    bundle = staging / f"{display_name}.app"
    shutil.copytree(app_dir, bundle, symlinks=True)
    _copy_vendor_data(bundle / "Contents" / "MacOS")
    _run_tool(["codesign", "--force", "--deep", "--sign", "-", str(bundle)], "переподпись бандла (codesign)")

    (staging / "Applications").symlink_to("/Applications")
    note_name, note_text = FIRST_LAUNCH_NOTES.get(_language().lower(), FIRST_LAUNCH_NOTES["english"])
    (staging / note_name).write_text(note_text.format(name=display_name), encoding="utf-8")

    package_path = dmg_path(output_dir)
    if package_path.exists():
        package_path.unlink()
    _run_tool(
        [
            "hdiutil",
            "create",
            "-volname",
            f"{display_name} {version}",
            "-srcfolder",
            str(staging),
            "-ov",
            "-format",
            "UDZO",
            str(package_path),
        ],
        "сборка образа (hdiutil)",
    )

    return package_path


def _run_tool(command: list[str], what: str):
    "запустить системный инструмент упаковки; нет его или упал - понятная ошибка, а не голый код возврата"

    try:
        run(command, check=True)
    except FileNotFoundError as exc:
        raise FileNotFoundError(f"{what}: не найден {command[0]} - xcode-select --install") from exc


def _stable_app_id_guid(homename: str) -> str:
    """GUID для Inno Setup AppId, если он не задан явно в pyproject.toml
    ([tool.pyencase.installer].app_id_guid) - детерминированный (uuid5 от
    homename), поэтому одинаковый между сборками ОДНОГО проекта без необходимости
    вручную генерировать его и хардкодить в конфиге самостоятельно. По этому GUID
    Windows/Inno Setup узнаёт "это обновление уже стоящего приложения", а не
    отдельное новое - если у проекта уже есть более ранние инсталляции со СВОИМ
    ранее захардкоженным GUID, задайте его явно через app_id_guid, иначе апдейт
    сломается у тех, кто уже поставил сборку до перехода на pyencase."""

    return str(uuid.uuid5(uuid.NAMESPACE_DNS, f"pyencase-installer-{homename}")).upper()


def _build_windows_installer(dist_dir: Path, output_dir: Path) -> Path:
    """Собрать setup.exe через Inno Setup (ISCC.exe). vendor_data_dirs (кроме
    vendor_exclude/.git) кладём read-only рядом с бинарником ({app}\\<имя_папки>) -
    как и на Linux, сам процесс досеет per-user app_config_dir() из них при первом
    старте. Никакого копирования в {userappdata} самим инсталлятором не делаем -
    та же логика, что и на Linux, где инсталлятор ставится от root'а и понятия не
    имеет, под каким пользователем приложение потом реально запустят.

    Апдейт по версии (см. AppId/CloseApplications/[InstallDelete] внутри
    _iss_script) - при повторном запуске инсталлятора новой версии: закрывает уже
    запущенную старую, стирает весь старый каталог установки, кладёт новую версию
    набело. Без этого пользователь мог бы годами гонять старый .exe, даже поставив
    поверх "обновление"."""

    iscc = _find_iscc()
    homename = str(_core.proj_conf["homename"])

    versioned_exe = find_executable(dist_dir, homename, "exe")
    stable_exe_name = f"{homename}.exe"
    # стабильное имя (НЕ меняется от версии к версии, в отличие от файла, который
    # реально кладёт Nuitka) - критично для апдейта: именно по совпадению ПУТИ
    # Windows Restart Manager понимает, что запущенный процесс держит файл,
    # который сейчас будет перезаписан, и CloseApplications успевает его закрыть
    # ДО того, как копирование файлов упрётся в "файл занят другим процессом"

    output_dir.mkdir(parents=True, exist_ok=True)
    script_path = output_dir / "installer.iss"
    script_path.write_text(
        _iss_script(dist_dir, output_dir, versioned_exe.name, stable_exe_name),
        encoding="utf-8-sig",
    )
    # с BOM: Inno Setup читает скрипт как UTF-8 только по нему, без BOM - в кодовой странице
    # системы (cp1251 на русской винде), и кириллица (видимое имя, тексты мастера) превращается
    # в "РљРѕРЅС„РёРіСѓ..." - в имени ярлыка это особенно неприятно

    run([str(iscc), str(script_path)], check=True)

    return windows_installer_path(output_dir)


def _version_key(text: str) -> tuple[int, ...]:
    "числа из названия ('Inno Setup 7' -> (7,), 'Inno Setup 6.4' -> (6, 4)) - для выбора самой новой версии; без чисел - ниже любой"

    return tuple(int(part) for part in re.findall(r"\d+", text)) or (-1,)


def _iscc_from_registry() -> list[Path]:
    """ISCC.exe из записей об установке Inno Setup в реестре Windows (HKLM и HKCU, 64- и
    32-битные представления): любая версия, что записала себя как 'Inno Setup <N>_is1'.
    Установщик пишет InstallLocation - именно оттуда берём папку, а не гадаем по
    Program Files (Inno Setup можно поставить куда угодно и без прав администратора).
    Не Windows - пустой список"""

    if sys.platform != "win32":
        return []
        # реестр есть только у Windows (проверка платформы понятна и типизатору)

    try:
        import winreg
    except ImportError:
        return []

    found: list[tuple[tuple[int, ...], Path]] = []
    uninstall = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"

    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
            try:
                root = winreg.OpenKey(hive, uninstall, 0, winreg.KEY_READ | view)
            except OSError:
                continue

            with root:
                index = 0
                while True:
                    try:
                        name = winreg.EnumKey(root, index)
                    except OSError:
                        break
                    index += 1

                    if not name.lower().startswith("inno setup"):
                        continue

                    try:
                        with winreg.OpenKey(root, name) as entry:
                            location, _kind = winreg.QueryValueEx(entry, "InstallLocation")
                    except OSError:
                        continue

                    candidate = Path(str(location)) / "ISCC.exe"
                    if candidate.is_file():
                        found.append((_version_key(name), candidate))

    return [path for _key, path in sorted(found, key=lambda item: item[0], reverse=True)]


def _iscc_from_folders() -> list[Path]:
    """ISCC.exe в типичных папках установки: любая 'Inno Setup <версия>' (не только 6 - так
    Inno Setup 7 остался невидимым, потому что искалась ровно 'Inno Setup 6'), самая
    новая версия первой. LocalAppData\\Programs - куда `winget install
    JRSoftware.InnoSetup` ставит без прав администратора (проверено на боевой машине)"""

    bases = []
    for env_var, subpath in (
        ("ProgramFiles(x86)", ""),
        ("ProgramFiles", ""),
        ("ProgramW6432", ""),
        ("LocalAppData", "Programs"),
    ):
        env_base = os.environ.get(env_var)
        if env_base:
            bases.append(Path(env_base) / subpath)

    found: dict[Path, tuple[int, ...]] = {}
    for base in bases:
        if not base.is_dir():
            continue

        for folder in base.glob("Inno Setup*"):
            candidate = folder / "ISCC.exe"
            if candidate.is_file():
                found.setdefault(candidate, _version_key(folder.name))

    return sorted(found, key=lambda path: found[path], reverse=True)


def _find_iscc() -> Path:
    """ISCC.exe (компилятор Inno Setup). Порядок: явный PYENCASE_ISCC -> PATH -> реестр
    -> типичные папки; из найденных в реестре/папках берётся самая НОВАЯ версия (у
    человека могут стоять 6 и 7 рядом). Версия не зашита: раньше искалась только
    'Inno Setup 6', и установленный Inno Setup 7 pyencase не видел."""

    explicit = os.environ.get("PYENCASE_ISCC")
    if explicit:
        if Path(explicit).is_file():
            return Path(explicit)
        raise FileNotFoundError(f"PYENCASE_ISCC={explicit} - такого файла нет")

    on_path = shutil.which("ISCC") or shutil.which("ISCC.exe")
    if on_path:
        return Path(on_path)

    candidates = _iscc_from_registry() + _iscc_from_folders()
    if candidates:
        return max(candidates, key=lambda path: _version_key(path.parent.name))

    raise FileNotFoundError(
        "ISCC.exe (Inno Setup) не найден ни в PATH, ни в реестре, ни в Program Files/"
        "LocalAppData\\Programs - установите https://jrsoftware.org/isdl.php, добавьте папку с "
        "ISCC.exe в PATH или укажите путь: set PYENCASE_ISCC=C:\\путь\\ISCC.exe"
    )


def _iss_text(text: str) -> str:
    """текст (имя) для строки .iss: `{` - начало константы Inno ({app}, {group}...), буквальную
    скобку пишут удвоенной (закрывающая `}` в экранировании не нуждается). Имя без скобок
    проходит как есть"""

    return text.replace("{", "{{")


def _iss_quoted(text: str) -> str:
    'то же для значения ВНУТРИ кавычек (Name: "..." в [Icons]/[InstallDelete]): `"` - удвоенной'

    return _iss_text(text).replace('"', '""')


def _inno_language_line() -> str:
    """строка [Languages]: файл сообщений мастера из поставки Inno Setup. Английский -
    Default.isl, остальные - Languages\\<Язык>.isl; имя - как у файла в той папке (russian,
    german, ukrainian...; составное - с заглавными, как в имени файла: BrazilianPortuguese)"""

    language = _language()
    if language.lower() == "english":
        messages_file = "compiler:Default.isl"
    else:
        file_stem = language.capitalize() if language.islower() else language
        messages_file = f"compiler:Languages\\{file_stem}.isl"

    return f'Name: "{language.lower()}"; MessagesFile: "{messages_file}"\n'


def _iss_script(dist_dir: Path, output_dir: Path, versioned_exe_name: str, stable_exe_name: str) -> str:
    installer_conf = _core.proj_conf["installer"]
    homename = str(_core.proj_conf["homename"])
    version = str(_core.proj_conf["version"])
    vendor_org = _vendor_org()
    app_id_guid = installer_conf.get("app_id_guid") or _stable_app_id_guid(homename)

    display = _iss_text(_core.display_name())
    "видимое имя (см. _core.display_name) - ярлыки, мастер, 'Программы и компоненты'"

    icon = Path(_core.proj_conf["icon"]).resolve()
    dist_dir = dist_dir.resolve()

    app_id_line = "AppId={{" + app_id_guid + "}}\n"
    # Inno Setup читает одиночные {...} как ссылку на константу ({app}, {group}...) -
    # чтобы получить буквальную фигурную скобку, её нужно удвоить: {{ и }} в
    # исходнике .iss дают на выходе один буквальный "{" и "}" вокруг GUID. Собираем
    # строку отдельно от f-строк ниже, чтобы не путаться в двойном экранировании

    excludes = ",".join([*_vendor_excludes(), ".git"])
    vendor_lines = "".join(
        f'Source: "{Path(dirname).resolve()}\\*"; DestDir: "{{app}}\\{dirname}"; '
        f'Excludes: "{excludes}"; Flags: recursesubdirs ignoreversion\n'
        for dirname in installer_conf.get("vendor_data_dirs") or []
        if Path(dirname).is_dir()
    )
    # каждая vendor_data_dirs едет СВОЕЙ строкой под своим же именем рядом с
    # бинарником - симметрично _copy_vendor_data() на стороне .deb выше

    changes_associations_line, registry_section = _file_association_iss(homename, stable_exe_name)
    wizard_image = installer_conf.get("wizard_image")
    wizard_lines = ""
    if wizard_image:
        image = _iss_text(str(Path(wizard_image).resolve()))
        wizard_lines = f"WizardImageFile={image}\nDisableWelcomePage=no\n"

    return (
        "[Setup]\n" + app_id_line + f"AppName={display}\n"
        f"AppVersion={version}\n"
        f"DefaultDirName={{autopf}}\\{vendor_org}\\{homename}\n"
        f"DefaultGroupName={display}\n"
        f"OutputDir={output_dir.resolve()}\n"
        f"OutputBaseFilename={_windows_installer_basename()}\n"
        f"SetupIconFile={icon}\n"
        f"{wizard_lines}"
        "Compression=lzma2\n"
        "SolidCompression=yes\n"
        "ArchitecturesInstallIn64BitMode=x64compatible\n"
        f"UninstallDisplayIcon={{app}}\\{stable_exe_name}\n"
        "DisableProgramGroupPage=yes\n"
        "CloseApplications=yes\n"
        "RestartApplications=no\n"
        # апдейт "поверх работающей" версии: если приложение сейчас запущено,
        # Setup сам закроет его перед заменой файлов (не молча падает на "файл
        # занят") - но не перезапускает автоматически, пользователь откроет
        # новую версию сам
         + changes_associations_line + "\n"
        "[Languages]\n" + _inno_language_line() + "\n"
        "[InstallDelete]\n"
        'Type: filesandordirs; Name: "{app}"\n'
        # стереть ВЕСЬ старый каталог установки перед копированием новых файлов -
        # гарантирует, что после обновления не останется ни старых .dll/.pyd
        # предыдущей сборки, ни устаревших vendor-данных
        "\n"
        "[Tasks]\n"
        'Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"\n'
        # стандартные сообщения Inno Setup - переведены в каждом его файле языка, поэтому
        # галочка говорит на языке мастера (см. _inno_language_line)
        "\n"
        "[Files]\n"
        f'Source: "{dist_dir}\\{versioned_exe_name}"; DestDir: "{{app}}"; '
        f'DestName: "{stable_exe_name}"; Flags: ignoreversion\n'
        f'Source: "{dist_dir}\\*"; DestDir: "{{app}}"; '
        f'Excludes: "{versioned_exe_name}"; Flags: recursesubdirs ignoreversion\n' + vendor_lines + "\n"
        "[Icons]\n"
        f'Name: "{{group}}\\{_iss_quoted(_core.display_name())}"; Filename: "{{app}}\\{stable_exe_name}"\n'
        f'Name: "{{autodesktop}}\\{_iss_quoted(_core.display_name())}"; Filename: "{{app}}\\{stable_exe_name}"; '
        "Tasks: desktopicon\n" + registry_section + _user_data_iss()
    )


def _file_association_iss(homename: str, stable_exe_name: str) -> tuple[str, str]:
    """(строка "ChangesAssociations=yes" для [Setup], секция [Registry]) - обе пустые без
    ассоциаций (см. file_associations). У каждой - свой ProgID (название, значок, команда
    открытия) в "Открыть с помощью" (OpenWithProgids); у default - ещё и обработчик по
    умолчанию (ProgID значением самого расширения): двойной щелчок открывает приложением.
    HKA - "auto" root (HKLM при установке для всех пользователей, HKCU иначе) - тот же
    режим, что и у DefaultDirName={autopf}, чтобы ветка реестра совпадала с реальными
    правами установки"""

    associations = file_associations()
    if not associations:
        return "", ""

    registry_section = "\n[Registry]\n"
    for association in associations:
        extension = association.extension
        progid = homename.replace(" ", "") + extension.replace(".", "_")
        registry_section += (
            f'Root: HKA; Subkey: "Software\\Classes\\{extension}\\OpenWithProgids"; '
            f'ValueType: string; ValueName: "{progid}"; ValueData: ""; Flags: uninsdeletevalue\n'
            f'Root: HKA; Subkey: "Software\\Classes\\{progid}"; ValueType: string; '
            f'ValueName: ""; ValueData: "{_iss_quoted(association.name)}"; Flags: uninsdeletekey\n'
            f'Root: HKA; Subkey: "Software\\Classes\\{progid}\\DefaultIcon"; ValueType: string; '
            f'ValueName: ""; ValueData: "{{app}}\\{stable_exe_name},0"\n'
            f'Root: HKA; Subkey: "Software\\Classes\\{progid}\\shell\\open\\command"; ValueType: string; '
            f'ValueName: ""; ValueData: """{{app}}\\{stable_exe_name}"" ""%1"""\n'
        )
        if association.default:
            registry_section += (
                f'Root: HKA; Subkey: "Software\\Classes\\{extension}"; ValueType: string; '
                f'ValueName: ""; ValueData: "{progid}"; Flags: uninsdeletevalue\n'
            )

    return "ChangesAssociations=yes\n", registry_section
