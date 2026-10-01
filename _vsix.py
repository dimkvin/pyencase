"""
Ссылка на скачивание расширения VS Code (.vsix) из Marketplace - для машины без
интернета: скачать файл здесь, перенести и поставить там (Extensions -> "...",
Install from VSIX). Проекта не требует.
"""

VSIX_PLATFORMS = (
    "linux-x64",
    "linux-arm64",
    "linux-armhf",
    "alpine-x64",
    "alpine-arm64",
    "win32-x64",
    "win32-arm64",
    "darwin-x64",
    "darwin-arm64",
)
"""targetPlatform Marketplace: у расширений с нативным кодом (pylance, C/C++...) своя
сборка под каждую ОС и процессор; у остальных платформу указывать не нужно"""


def vsix_url(extension_id: str, version: str = "latest", target_platform: str | None = None) -> str:
    """ссылка на .vsix: extension_id - "издатель.имя", как в карточке расширения
    (ms-python.vscode-pylance); version - номер версии или latest"""

    publisher, _, name = extension_id.partition(".")
    if not publisher or not name:
        raise ValueError(
            f"идентификатор расширения - издатель.имя (например ms-python.vscode-pylance), а не {extension_id!r}"
        )

    url = (
        "https://marketplace.visualstudio.com/_apis/public/gallery/"
        f"publishers/{publisher}/vsextensions/{name}/{version}/vspackage"
    )
    return url + (f"?targetPlatform={target_platform}" if target_platform else "")
