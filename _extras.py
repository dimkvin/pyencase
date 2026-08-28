"""
Мелкие разовые утилиты: выгрузка на флешку, ссылка на .vsix.
"""

import shutil

from pathlib import Path

from . import _core
from ._core import shell

def flash_upload(src: Path, dest: Path):
    "скинуть на флешку"

    _ = shutil.copy(src.absolute(), (Path(dest / src.absolute().name)))


def my_flash_upload():
    "скинуть на мою флешку"
    flash_upload(
        Path(f"output/{_core.proj_conf['homename']}_{_core.proj_conf['version']}"),
        Path("/media/user/purple/"),
    )
    shell.print("Скинулось", shell.palette.BIYellow, shell.fillers.caption)


############ ======================== FLASHUPLD END ======================== ############
############ ======================== VSIX ======================== ############


def gen_url_vsix():
    "Генерация ссылки на загрузку расширения visualstudio"

    # Binary type           targetPlatform
    # Alpine Linux 64 bit   alpine-x64
    # Alpine Linux ARM64    alpine-arm64
    # Linux ARM32           linux-armhf
    # Linux ARM64           linux-arm64
    # Linux x64             linux-x64
    # Windows ARM           win32-arm64
    # Windows x64           win32-x64
    # macOS Apple Silicon   darwin-arm64
    # macOS Intel           darwin-x64

    unique_identifier = input(
        "Введите уникальный индефикатор расширения Н.: ms-python.vscode-pylance\n"
    )
    version = "2025.8.2"
    target_platform = None  #'universal'

    publisher, package = unique_identifier.split(".")
    url = (
        f"https://marketplace.visualstudio.com/_apis/public/gallery/publishers/{publisher}/vsextensions/{package}/{version}/vspackage"
        + (f"?targetPlatform={target_platform}" if target_platform else "")
    )
    print(url)
