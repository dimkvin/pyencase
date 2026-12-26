"""
Платформенный слой pyencase: всё, чем сборка на Linux, Windows и macOS отличается
друг от друга, - здесь, одним объектом на ОС (BuildPlatform). Остальной код зовёт
current_platform().<что нужно> и сам sys.platform не проверяет: новая ОС - новый
класс здесь, без правок по остальному пакету.

Что отличается:
- имя исполняемого файла сборки и консольных скриптов окружения;
- флаги Nuitka (иконка, режим сборки: папка .dist или бандл .app, консоль);
- где лежит готовая сборка (<пакет>.dist или <пакет>.app);
- системный пакет-установщик (.deb, Inno Setup .exe, .dmg);
- что проверить на машине перед сборкой (компилятор, patchelf, упаковщик).

Лончер (_uv, _sysdeps, _env, ... - см. README) сюда не ходит: он работает ещё до
окружения проекта, на системном python 3.8, и свои платформенные мелочи (какой uv
скачать, каким пакетным менеджером ставить) решает сам.
"""

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from . import _core, _sysdeps


class BuildPlatform:
    "общее для всех ОС и значения по умолчанию - см. докстринг модуля"

    name = "unknown"
    "короткое имя - linux / windows / macos"
    title = "эта ОС"
    "для сообщений"
    executable_suffix = ""
    "расширение исполняемого файла сборки (Nuitka --output-filename)"
    console_script_suffix = ""
    "расширение консольных скриптов окружения (uv, pyside6-uic, ...)"
    shell_executable: str | None = None
    "чем run_bash выполняет строку команды; None - оболочка по умолчанию"
    installer_title = "установщик"
    "что собирает build_installer - для сообщений"

    def build_executable_name(self, homename: str, version: str) -> str:
        "имя исполняемого файла, которое получит сборка"
        return f"{homename}_{version}{self.executable_suffix}"

    def build_icon(self, icon: Path, output: Path) -> Path:
        return icon

    def nuitka_options(self, conf: dict, *, debug: bool) -> list[str]:
        """флаги Nuitka, зависящие от ОС. debug - отладочная однофайловая сборка
        (см. _compile.pack_from_nuitka): режим сборки задаёт она сама"""
        return []

    def dist_dir(self, output_dir: Path, modname: str) -> Path:
        "куда Nuitka сложила готовую сборку"
        return output_dir / f"{modname}.dist"

    def build_installer(self, dist_dir: Path, output_dir: Path) -> Path:
        "собрать системный пакет-установщик из готовой сборки - путь к нему"
        raise NotImplementedError(f"автоматической упаковки для {self.title} нет")

    def package_path(self, output_dir: Path) -> Path:
        "где лежит (или ляжет) пакет-установщик, который собирает build_installer"
        raise NotImplementedError(f"автоматической упаковки для {self.title} нет")

    # --- проверка машины перед сборкой (см. _preflight)

    def check_compiler(self):
        from ._preflight import Item

        found = _sysdeps.which_any(os.environ.get("CC") or "gcc", "gcc", "cc", "clang")
        if found:
            return Item("компилятор C", True, found)
        return Item("компилятор C", False, "не найден (gcc/cc/clang)", system_package="compiler")

    def check_relinker(self):
        "patchelf и подобное - по умолчанию не нужно"
        from ._preflight import Item

        return Item("patchelf", True, "нужен только на Linux")

    def check_packaging_tool(self):
        from ._preflight import Item

        return Item("упаковщик", False, f"автоматической упаковки для {self.title} нет")


class LinuxPlatform(BuildPlatform):
    name = "linux"
    title = "Linux"
    executable_suffix = ".bin"
    shell_executable = "/bin/bash"
    installer_title = ".deb"

    def nuitka_options(self, conf: dict, *, debug: bool) -> list[str]:
        options = [f"--linux-icon={conf['icon']}"]
        if not debug:
            options.append("--standalone")
        return options

    def build_installer(self, dist_dir: Path, output_dir: Path) -> Path:
        from ._installer import _build_deb

        return _build_deb(dist_dir, output_dir)

    def package_path(self, output_dir: Path) -> Path:
        from ._installer import deb_path

        return deb_path(output_dir)

    def check_relinker(self):
        from ._preflight import Item

        found = shutil.which("patchelf")
        return Item(
            "patchelf",
            bool(found),
            found or "не найден (Nuitka standalone на Linux без него не соберёт)",
            system_package="" if found else "patchelf",
        )

    def check_packaging_tool(self):
        from ._preflight import Item

        found = shutil.which("dpkg-deb")
        return Item(
            "dpkg-deb (сборка .deb)", bool(found), found or "не найден", system_package="" if found else "dpkg-deb"
        )


class WindowsPlatform(BuildPlatform):
    name = "windows"
    title = "Windows"
    executable_suffix = ".exe"
    console_script_suffix = ".exe"
    installer_title = "Inno Setup (.exe)"

    def nuitka_options(self, conf: dict, *, debug: bool) -> list[str]:
        options = [f"--windows-icon-from-ico={conf['icon']}"]
        if debug:
            options.append("--windows-console-mode=force")
        else:
            console_mode = conf.get("nuitka", {}).get("windows_console_mode") or "disable"
            # [tool.pyencase.nuitka].windows_console_mode - "disable" (по умолчанию,
            # чистое гуи: консоль не создаётся и не используется) или "attach" для
            # программ, у которых В ТОМ ЖЕ бинарнике живёт консольный режим: тогда
            # запуск из cmd/терминала печатает в РОДИТЕЛЬСКУЮ консоль, а обычный
            # запуск ярлыком по-прежнему не плодит чёрное окно
            options += ["--standalone", f"--windows-console-mode={console_mode}"]
        return options

    def build_installer(self, dist_dir: Path, output_dir: Path) -> Path:
        from ._installer import _build_windows_installer

        return _build_windows_installer(dist_dir, output_dir)

    def package_path(self, output_dir: Path) -> Path:
        from ._installer import windows_installer_path

        return windows_installer_path(output_dir)

    def check_compiler(self):
        from ._preflight import Item

        return Item("компилятор C", True, "Nuitka найдёт MSVC или скачает MinGW сама (--assume-yes-for-downloads)")

    def check_packaging_tool(self):
        from ._installer import _find_iscc
        from ._preflight import Item

        try:
            return Item("Inno Setup (ISCC.exe)", True, str(_find_iscc()))
        except FileNotFoundError as exc:
            return Item(
                "Inno Setup (ISCC.exe)", False, str(exc), hint="winget install JRSoftware.InnoSetup - и повтори"
            )


class MacPlatform(BuildPlatform):
    """macOS: сборка - бандл <пакет>.app (Nuitka --mode=app-dist), установщик -
    образ .dmg. Без подписи разработчика Apple: Nuitka подписывает бандл ad-hoc
    (этого хватает для запуска на Apple Silicon), Gatekeeper при первом запуске
    просит открыть через ПКМ -> "Открыть" - памятка лежит в самом .dmg"""

    name = "macos"
    title = "macOS"
    installer_title = ".dmg"

    def build_executable_name(self, homename: str, version: str) -> str:
        return homename
        # без версии в имени: у бандла имя исполняемого файла записано в Info.plist,
        # а обновление - это замена всего .app целиком

    def build_icon(self, icon: Path, output: Path) -> Path:
        """Передаём обоим сборщикам готовый ICNS без Python-библиотек обработки изображений."""
        if icon.suffix == ".icns":
            return icon
        output.mkdir(parents=True, exist_ok=True)
        destination = output / "pyencase-app.icns"
        with tempfile.TemporaryDirectory(dir=output) as temp:
            folder = Path(temp) / "app.iconset"
            folder.mkdir()
            for size in (16, 32, 128, 256, 512):
                for scale in (1, 2):
                    pixels = str(size * scale)
                    suffix = "@2x" if scale == 2 else ""
                    png = folder / f"icon_{size}x{size}{suffix}.png"
                    subprocess.run(["/usr/bin/sips", "-s", "format", "png", "-z", pixels, pixels,
                                    str(icon.absolute()), "--out", str(png)], check=True,
                                   stdout=subprocess.DEVNULL)
            result = Path(temp) / "app.icns"
            subprocess.run(["/usr/bin/iconutil", "-c", "icns", str(folder), "-o", str(result)], check=True)
            result.replace(destination)
        return destination

    def nuitka_options(self, conf: dict, *, debug: bool) -> list[str]:
        options = [
            f"--macos-app-icon={conf['icon']}",
            f"--macos-app-name={_core.display_name()}",
            f"--macos-app-version={str(conf['version']).split(' ')[0]}",
        ]
        if not debug:
            options.append("--mode=app-dist")
        return options

    def dist_dir(self, output_dir: Path, modname: str) -> Path:
        return output_dir / f"{modname}.app"

    def build_installer(self, dist_dir: Path, output_dir: Path) -> Path:
        from ._installer import _build_dmg

        return _build_dmg(dist_dir, output_dir)

    def package_path(self, output_dir: Path) -> Path:
        from ._installer import dmg_path

        return dmg_path(output_dir)

    def check_compiler(self):
        item = super().check_compiler()
        if not item.ok:
            item.hint = "xcode-select --install"
            item.system_package = ""
            # на macOS компилятор - Command Line Tools от Apple, не пакет менеджера
        return item

    def check_packaging_tool(self):
        from ._preflight import Item

        missing = [tool for tool in ("hdiutil", "codesign") if shutil.which(tool) is None]
        if missing:
            return Item(
                "hdiutil/codesign (сборка .dmg)",
                False,
                f"не найдены: {', '.join(missing)}",
                hint="xcode-select --install",
            )
        return Item("hdiutil/codesign (сборка .dmg)", True, "есть")


def current_platform() -> BuildPlatform:
    """платформа, на которой идёт сборка. Читается при каждом вызове, без кэша:
    тесты подменяют sys.platform на лету"""

    if sys.platform.startswith("linux"):
        return LinuxPlatform()
    if sys.platform == "win32":
        return WindowsPlatform()
    if sys.platform == "darwin":
        return MacPlatform()
    return BuildPlatform()
