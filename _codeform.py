"""Текстовый снимок проекта для ИИ и применение unified diff через GNU patch."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
from bisect import bisect_right
from codecs import BOM_UTF8
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from io import BytesIO
from itertools import count, islice
from pathlib import Path, PurePosixPath, PureWindowsPath

from ._contextdiff import ContextDiffError, _quote_git_path, _split_text_lines, is_context_diff, normalize_context_diff

# Не включаем форматы, которые обычно являются бинарными. SVG и drawio намеренно
# оставлены: это текстовые XML-файлы, которые полезно передавать агенту.
BINARY_EXTENSIONS = {
    ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".ico", ".webp",
    ".ttf", ".ttc", ".otf", ".woff", ".woff2",
    ".pdf", ".docx", ".xlsx", ".xls", ".ods", ".odt", ".pptx",
    ".exe", ".dll", ".so", ".dylib", ".pyc", ".pyo", ".class",
    ".zip", ".tar", ".gz", ".7z", ".rar",
}

OUTPUT_FILE = "project_dump.txt"
_SNAPSHOT_HEADER = "PYENCASE SNAPSHOT: 1"
_HASH_RE = re.compile(r"^[0-9a-f]{64}$")
_UNIFIED_HUNK = re.compile(rb"^@@ -\d+(?:,(\d+))? \+\d+(?:,(\d+))? @@")
_FAILED_HUNK = re.compile(r"Hunk #([0-9]+) FAILED at ([0-9]+)\.")
_GNU_PATH_FAILURE = re.compile(
    r"^can't find file to patch at input line ([0-9]+)\r?$"
    r"|^The next patch would create the file (.+),\r?\nwhich already exists! +Skipping patch\.\r?$",
    re.MULTILINE,
)
_PATCH_SECTION = re.compile(rb"(?m)(?=^diff --git )")
_PATCH_HUNK = re.compile(rb"(?m)(?=^@@(?: |\r?$))")
_PATCH_FENCE = re.compile(rb"\A(?:[ \t]*\r?\n)*(`{3,}|~{3,})(?:diff|patch)?[ \t]*\r?\n")
_GIT_MOVE_HEADERS = ("rename from ", "copy from ", "rename to ", "copy to ")
_GNU_PATCH_INFO = re.compile(
    r"checking file .+|[0-9]+ out of [0-9]+ hunks? FAILED|Hunk #[0-9]+ succeeded at [0-9]+\."
    r"|Hmm\.\.\. +(?:Looks like|The next patch looks like) a unified diff to me\.\.\."
    r"|The text leading up to this was:|-{26}|\|.*|done"
)


@dataclass(frozen=True)
class PatchChange:
    """Одна затронутая Git-патчем запись: old_path/new_path=None для add/delete."""

    old_path: PurePosixPath | None
    new_path: PurePosixPath | None
    is_copy: bool = False

    @property
    def kind(self) -> str:
        if self.old_path is None:
            return "ADD"
        if self.new_path is None:
            return "DELETE"
        if self.is_copy:
            return "COPY"
        if self.old_path != self.new_path:
            return "RENAME"
        return "UPDATE"

    @property
    def label(self) -> str:
        if self.kind == "ADD":
            return f"ADD {self.new_path}"
        if self.kind == "DELETE":
            return f"DELETE {self.old_path}"
        if self.kind in ("COPY", "RENAME"):
            return f"{self.kind} {self.old_path} -> {self.new_path}"
        return f"UPDATE {self.new_path}"


def _git(root: Path, *args: str, input_data: bytes | None = None) -> subprocess.CompletedProcess:
    """Запускает Git из указанного каталога, не используя shell."""
    if shutil.which("git") is None:
        raise RuntimeError("Git не найден в PATH. Установи Git и повтори команду.")
    return subprocess.run(
        ["git", "-C", str(root), *args],
        input=input_data,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )


def _git_error(result: subprocess.CompletedProcess) -> str:
    message = (result.stderr or result.stdout).decode("utf-8", errors="replace").strip()
    return message or f"Git завершился с кодом {result.returncode}"


def _safe_relative_path(raw_path: str) -> PurePosixPath:
    """Проверяет относительный Git-путь до обращения к файловой системе."""
    if not raw_path or raw_path != raw_path.strip() or "\x00" in raw_path:
        raise ValueError("пустой путь, NUL или пробелы по краям пути запрещены")
    try:
        raw_path.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise ValueError("пути с не-UTF-8 символами не поддерживаются") from exc
    if "\\" in raw_path or "\n" in raw_path or "\r" in raw_path:
        raise ValueError(f"небезопасный путь: {raw_path!r}")

    posix = PurePosixPath(raw_path)
    windows = PureWindowsPath(raw_path)
    parts = raw_path.split("/")
    if posix.is_absolute() or windows.is_absolute() or windows.drive:
        raise ValueError(f"абсолютный путь запрещён: {raw_path}")
    if any(part in ("", ".", "..") for part in parts):
        raise ValueError(f"недопустимый компонент пути: {raw_path}")
    if any(part.casefold() == ".git" for part in parts):
        raise ValueError(f"изменение Git-метаданных запрещено: {raw_path}")
    return posix


def _target_path(root: Path, relative: PurePosixPath) -> Path:
    """Проверяет, что путь остаётся внутри проекта и не проходит через symlink."""
    root = root.resolve()
    target = root.joinpath(*relative.parts)
    current = root
    for part in relative.parts:
        current = current / part
        if current.is_symlink():
            raise ValueError(f"символьные ссылки в путях патча запрещены: {relative}")
    try:
        target.resolve(strict=False).relative_to(root)
    except ValueError as exc:
        raise ValueError(f"путь выходит за пределы проекта: {relative}") from exc
    return target


def _is_binary(path: Path) -> bool:
    if path.suffix.lower() in BINARY_EXTENSIONS:
        return True
    try:
        with path.open("rb") as stream:
            return b"\x00" in stream.read(8192)
    except OSError:
        return True


def _collect_git_files(root: Path, output_path: Path) -> tuple[list[tuple[PurePosixPath, Path, str]], int, int]:
    """Состав файлов берётся из Git: tracked + untracked, но не ignored."""
    result = _git(root, "ls-files", "--cached", "--others", "--exclude-standard", "-z")
    if result.returncode:
        raise RuntimeError(
            "Не удалось получить список файлов через git ls-files. "
            "Каталог должен находиться внутри Git-репозитория; pyencase не выполняет git init.\n"
            + _git_error(result)
        )

    files: list[tuple[PurePosixPath, Path, str]] = []
    excluded = 0
    binary = 0
    output_resolved = output_path.resolve()

    # -z исключает неоднозначность имён с пробелами, табуляцией и переводами строк.
    raw_paths = result.stdout.split(b"\0")
    for raw in raw_paths:
        if not raw:
            continue
        rel_text = os.fsdecode(raw).replace(os.sep, "/")
        try:
            relative = _safe_relative_path(rel_text)
        except ValueError as exc:
            raise RuntimeError(f"Git вернул путь, который нельзя безопасно упаковать: {exc}") from exc

        path = root.joinpath(*relative.parts)
        # Резервные копии не являются исходниками проекта для AI-снимка.
        # Исключаем их и тогда, когда файлы уже отслеживаются Git.
        if ".pyencase-backup" in relative.parts:
            excluded += 1
            continue
        if path.resolve(strict=False) == output_resolved:
            excluded += 1
            continue
        # Git хранит submodule как gitlink-каталог, а не как набор файлов.
        # Содержимое submodule не разворачиваем неявно.
        if path.is_symlink() or not path.is_file():
            excluded += 1
            continue
        if _is_binary(path):
            binary += 1
            continue
        try:
            content = path.read_bytes().decode("utf-8")
        except UnicodeDecodeError as exc:
            raise RuntimeError(f"Файл не является UTF-8 и не может попасть в текстовый снимок: {relative}") from exc
        except OSError as exc:
            raise RuntimeError(f"Не удалось прочитать {relative}: {exc}") from exc
        files.append((relative, path, content))

    files.sort(key=lambda item: item[0].as_posix())
    return files, excluded, binary


def _generate_tree(files: list[tuple[PurePosixPath, Path, str]]) -> str:
    tree: dict = {}
    for relative, _path, _content in files:
        current = tree
        for part in relative.parts:
            current = current.setdefault(part, {})

    lines = ["."]

    def render(node: dict, prefix: str = "") -> None:
        items = sorted(node.items())
        for index, (name, subtree) in enumerate(items):
            is_last = index == len(items) - 1
            lines.append(f"{prefix}{'└── ' if is_last else '├── '}{name}")
            if subtree:
                render(subtree, prefix + ("    " if is_last else "│   "))

    render(tree)
    return "\n".join(lines)


def _line_ending(content: str) -> str:
    """Кратко описывает окончания строк, чтобы агент не менял их случайно."""
    crlf = content.count("\r\n")
    lf = content.count("\n") - crlf
    cr = content.count("\r") - crlf
    kinds = sum(bool(value) for value in (crlf, lf, cr))
    if kinds == 0:
        return "NONE"
    if kinds > 1:
        return "MIXED"
    if crlf:
        return "CRLF"
    if cr:
        return "CR"
    return "LF"


def _snapshot_digest(files: list[tuple[PurePosixPath, Path, str]]) -> str:
    """Stable SHA-256 of the included relative paths and exact UTF-8 contents."""
    digest = hashlib.sha256(b"PYENCASE SNAPSHOT CONTENTS 1\0")
    for relative, _path, content in files:
        name = relative.as_posix().encode("utf-8")
        data = content.encode("utf-8")
        digest.update(len(name).to_bytes(8, "big"))
        digest.update(name)
        digest.update(len(data).to_bytes(8, "big"))
        digest.update(data)
    return digest.hexdigest()


def _snapshot_git_state(repo_root: Path, output_path: Path) -> tuple[str, str, bool]:
    """Return branch, HEAD and repository dirty state, excluding the snapshot output itself."""
    branch_result = _git(repo_root, "symbolic-ref", "--quiet", "--short", "HEAD")
    head_result = _git(repo_root, "rev-parse", "--verify", "HEAD")
    if head_result.returncode == 0:
        head = head_result.stdout.decode("ascii", errors="replace").strip()
    elif branch_result.returncode == 0:
        head = "UNBORN"
    else:
        raise RuntimeError("Не удалось определить Git HEAD: " + _git_error(head_result))

    branch = (
        branch_result.stdout.decode("utf-8", errors="replace").strip()
        if branch_result.returncode == 0 else "DETACHED"
    )
    if head == "UNBORN" and not branch:
        branch = "UNBORN"

    status = _git(repo_root, "status", "--porcelain=v1", "-z", "--untracked-files=all")
    if status.returncode:
        raise RuntimeError("Не удалось определить состояние Git worktree: " + _git_error(status))

    try:
        output_relative = output_path.resolve(strict=False).relative_to(repo_root.resolve()).as_posix()
        output_bytes = os.fsencode(output_relative)
    except ValueError:
        output_bytes = None

    records = status.stdout.split(b"\0")
    index = 0
    dirty = False
    while index < len(records):
        record = records[index]
        index += 1
        if not record:
            continue
        if len(record) < 4 or record[2:3] != b" ":
            # Неизвестный формат статуса трактуем консервативно как dirty.
            dirty = True
            break
        state = record[:2]
        paths = [record[3:]]
        if b"R" in state or b"C" in state:
            if index < len(records) and records[index]:
                paths.append(records[index])
                index += 1
        if output_bytes is None or any(path != output_bytes for path in paths):
            dirty = True
            break

    return branch or "UNBORN", head, dirty


def _snapshot_separator(files: list[tuple[PurePosixPath, Path, str]]) -> str:
    digest = hashlib.sha256()
    for relative, _path, content in files:
        digest.update(relative.as_posix().encode("utf-8"))
        digest.update(b"\0")
        digest.update(content.encode("utf-8"))
        digest.update(b"\n")
    base = f"@@PYENCASE-FILE-{digest.hexdigest()}@@"
    # Не допускаем совпадения маркера с текстом ни одного файла.
    suffix = 0
    separator = base
    while any(separator in content for _relative, _path, content in files):
        suffix += 1
        separator = f"{base}-{suffix}"
    return separator


def pack_code(root_path: Path | str = ".", output_path: Path | str = OUTPUT_FILE, *, verbose: bool = False) -> int:
    """Создаёт полный текстовый AI-снимок по составу файлов из git ls-files."""
    root = Path(root_path).resolve()
    output = Path(output_path).resolve()
    print(f"[*] Снимок проекта: {root}")
    if not root.is_dir():
        print(f"[!] Каталог проекта не найден: {root}")
        return 1

    try:
        # Убеждаемся, что root находится в worktree и не инициализируем Git автоматически.
        top = _git(root, "rev-parse", "--show-toplevel")
        if top.returncode:
            raise RuntimeError(
                "Каталог не принадлежит Git-репозиторию. pyencase не выполняет git init.\n" + _git_error(top)
            )
        top_bytes = top.stdout[:-1] if top.stdout.endswith(b"\n") else top.stdout
        repo_root = Path(os.fsdecode(top_bytes)).resolve()
        files, excluded, binary = _collect_git_files(root, output)
        if not files:
            print("[!] Не найдено текстовых файлов для снимка")
            return 1

        git_branch, git_head, worktree_dirty = _snapshot_git_state(repo_root, output)
        snapshot_id = _snapshot_digest(files)
        separator = _snapshot_separator(files)
        tree = _generate_tree(files)
        output.parent.mkdir(parents=True, exist_ok=True)
        with output.open("w", encoding="utf-8", newline="") as stream:
            stream.write(f"{_SNAPSHOT_HEADER}\n")
            stream.write(f"PROJECT: {root.name}\n")
            stream.write(f"GENERATED: {datetime.now().astimezone().isoformat(timespec='seconds')}\n")
            stream.write(f"GIT_BRANCH: {git_branch}\n")
            stream.write(f"GIT_HEAD: {git_head}\n")
            stream.write(f"WORKTREE_DIRTY: {'yes' if worktree_dirty else 'no'}\n")
            stream.write(f"SNAPSHOT_ID: sha256:{snapshot_id}\n")
            stream.write(f"FILES: {len(files)}\n")
            stream.write(f"SEPARATOR: {separator}\n\n")
            stream.write("=== PROJECT TREE ===\n")
            stream.write(tree)
            stream.write("\n\n=== FILE CONTENTS ===\n")
            for relative, _path, content in files:
                eof_newline = "yes" if content.endswith(("\n", "\r")) else "no"
                stream.write(
                    f"\n{separator}\nFILE: {relative.as_posix()}\n"
                    f"LINE_ENDING: {_line_ending(content)}\nEOF_NEWLINE: {eof_newline}\n"
                    f"{separator}\n"
                )
                # Не нормализуем содержимое и не добавляем в него перевод строки.
                # Следующий разделитель сам начинается с LF; EOF_NEWLINE снимает
                # неоднозначность для агента, если последний файл не заканчивается LF.
                stream.write(content)

        size_mb = output.stat().st_size / (1024 * 1024)
        print(f"[✓] Снимок создан: {output} ({size_mb:.2f} MB)")
        print(f"[✓] Файлов: {len(files)}; исключено: {excluded}; бинарных: {binary}")
        if verbose:
            for relative, _path, _content in files:
                print(f"  {relative.as_posix()}")
        return 0
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"[!] Не удалось создать снимок: {exc}")
        return 1


def _decode_git_quoted_path(value: str) -> str:
    """Декодирует C-quoted pathname, который использует Git в diff headers."""
    value = value.strip()
    if not value.startswith('"'):
        return value.split("\t", 1)[0]

    output = bytearray()
    index = 1
    escapes = {"a": 7, "b": 8, "t": 9, "n": 10, "v": 11, "f": 12, "r": 13, '"': 34, "\\": 92}
    while index < len(value):
        char = value[index]
        if char == '"':
            if value[index + 1 :].strip():
                raise ValueError(f"лишние данные после quoted pathname: {value}")
            return os.fsdecode(bytes(output))
        if char != "\\":
            output.extend(char.encode("utf-8", errors="surrogateescape"))
            index += 1
            continue
        index += 1
        if index >= len(value):
            break
        escaped = value[index]
        if escaped in escapes:
            output.append(escapes[escaped])
            index += 1
            continue
        if escaped in "01234567":
            digits = value[index : index + 3]
            digits = re.match(r"[0-7]{1,3}", digits).group(0)
            output.append(int(digits, 8))
            index += len(digits)
            continue
        raise ValueError(f"неизвестная escape-последовательность в пути Git: \\{escaped}")
    raise ValueError(f"незакрытый quoted pathname: {value}")


def _take_git_token(line: str, offset: int) -> tuple[str, int]:
    while offset < len(line) and line[offset].isspace():
        offset += 1
    if offset >= len(line):
        raise ValueError("в diff header отсутствует путь")
    if line[offset] == '"':
        start = offset
        offset += 1
        escaped = False
        while offset < len(line):
            char = line[offset]
            if char == '"' and not escaped:
                token = line[start : offset + 1]
                return _decode_git_quoted_path(token), offset + 1
            if char == "\\" and not escaped:
                escaped = True
            else:
                escaped = False
            offset += 1
        raise ValueError("незакрытый путь в diff --git")
    start = offset
    while offset < len(line) and not line[offset].isspace():
        offset += 1
    return line[start:offset], offset


def _git_header_paths(header: str, following: Iterable[str]) -> tuple[str, str]:
    # Git не заключает путь в кавычки только из-за пробелов.
    if header.startswith('"'):
        old, offset = _take_git_token(header, 0)
        new = header[offset:].lstrip()
        if new.startswith("b/"):
            return old, new
    elif header.startswith("a/"):
        old, quoted, new = header.partition(' "b/')
        if quoted:
            return old, _decode_git_quoted_path('"b/' + new)
        splits = [match.start() for match in re.finditer(r" (?=b/)", header)]
        if len(splits) > 1:
            move_paths = {}
            for line in following:
                if line.startswith(("diff --git ", "@@")):
                    break
                if line.startswith(_GIT_MOVE_HEADERS):
                    operation, direction, path = line.split(" ", 2)
                    move_paths[operation, direction] = _decode_git_quoted_path(path)
            for operation in ("rename", "copy"):
                old = move_paths.get((operation, "from"))
                new = move_paths.get((operation, "to"))
                if old is None or new is None:
                    continue
                old, new = f"a/{old}", f"b/{new}"
                if f"{old} {new}" != header:
                    raise ValueError("пути переименования или копирования не совпадают с diff --git")
                return old, new

            # Для обычного изменения оба пути одинаковы после удаления префиксов.
            splits = [index for index in splits if header[2:index] == header[index + 3 :]]
            if len(splits) != 1:
                raise ValueError("неоднозначные пути в diff --git")
        if splits:
            index = splits[0]
            return header[:index], header[index + 1 :]

    old, offset = _take_git_token(header, 0)
    new, end = _take_git_token(header, offset)
    if header[end:].strip():
        raise ValueError("лишние данные после путей в diff --git")
    return old, new


def _quote_gnu_patch_headers(patch: bytes) -> bytes:
    """GNU patch ищет пути переименования в diff --git и требует кавычки для пробелов."""
    prefix, *sections = _PATCH_SECTION.split(patch)
    output = [prefix]
    for section in sections:
        header, newline, body = section.partition(b"\n")
        raw_paths = header.removeprefix(b"diff --git ").removesuffix(b"\r")
        following = (line.decode("utf-8", errors="surrogateescape").rstrip("\r\n") for line in BytesIO(body))
        old, new = _git_header_paths(raw_paths.decode("utf-8", errors="surrogateescape"), following)
        if any(char.isspace() for char in old + new):
            ending = b"\r" if header.endswith(b"\r") else b""
            header = f"diff --git {_quote_git_path(old)} {_quote_git_path(new)}".encode("utf-8") + ending
        output.extend((header, newline, body))
    return b"".join(output)


def _path_from_patch(raw: str, *, prefix: str | None = None) -> PurePosixPath | None:
    if raw == "/dev/null":
        return None
    path = raw
    # diff --git и ---/+++ содержат a/ или b/ как форматный префикс;
    # rename from/to и copy from/to содержат уже настоящий путь без префикса.
    if prefix and path.startswith(prefix):
        path = path[len(prefix) :]
    return _safe_relative_path(path)


def _parse_patch_changes(patch: bytes) -> list[PatchChange]:
    """Извлекает затрагиваемые пути из обычного unified Git diff для preflight."""
    text = patch.decode("utf-8", errors="surrogateescape")
    lines = _split_text_lines(text)
    changes: list[PatchChange] = []
    current_old: PurePosixPath | None = None
    current_new: PurePosixPath | None = None
    in_header = False
    found_git_header = False
    old_mode: str | None = None
    new_mode: str | None = None
    copy_directions: set[str] = set()

    def finish() -> None:
        nonlocal current_old, current_new, old_mode, new_mode
        if current_old is not None or current_new is not None:
            if new_mode == "120000" or old_mode == "120000":
                raise ValueError("патчи, создающие или изменяющие symlink, не поддерживаются")
            if new_mode == "160000" or old_mode == "160000":
                raise ValueError("изменение Git submodule (gitlink) через этот транспорт не поддерживается")
            changes.append(PatchChange(current_old, current_new, is_copy=copy_directions == {"from", "to"}))
        current_old = current_new = None
        old_mode = new_mode = None
        copy_directions.clear()

    for index, line in enumerate(lines):
        if line.startswith("diff --git "):
            finish()
            found_git_header = True
            in_header = True
            following = (lines[position] for position in range(index + 1, len(lines)))
            old_token, new_token = _git_header_paths(line[len("diff --git ") :], following)
            current_old = _path_from_patch(old_token, prefix="a/")
            current_new = _path_from_patch(new_token, prefix="b/")
            continue

        if not in_header:
            continue
        if line.startswith("old mode "):
            old_mode = line[len("old mode ") :].strip()
        elif line.startswith("new mode "):
            new_mode = line[len("new mode ") :].strip()
        elif line.startswith("new file mode "):
            new_mode = line[len("new file mode ") :].strip()
            current_old = None
        elif line.startswith("deleted file mode "):
            old_mode = line[len("deleted file mode ") :].strip()
            current_new = None
        elif line.startswith(_GIT_MOVE_HEADERS):
            operation, direction, raw_path = line.split(" ", 2)
            actual_path = _path_from_patch(_decode_git_quoted_path(raw_path))
            expected_path = current_old if direction == "from" else current_new
            if actual_path != expected_path:
                raise ValueError(f"путь в заголовке {operation} {direction} не совпадает с diff --git")
            if operation == "copy":
                copy_directions.add(direction)
        elif line.startswith("--- "):
            actual_old = _path_from_patch(_decode_git_quoted_path(line[4:]), prefix="a/")
            if found_git_header and actual_old != current_old:
                raise ValueError("путь в заголовке --- не совпадает с diff --git")
            current_old = actual_old
        elif line.startswith("+++ "):
            actual_new = _path_from_patch(_decode_git_quoted_path(line[4:]), prefix="b/")
            if found_git_header and actual_new != current_new:
                raise ValueError("путь в заголовке +++ не совпадает с diff --git")
            current_new = actual_new
            if not found_git_header:
                finish()
                in_header = False
        elif line.startswith("GIT binary patch") or line.startswith("Binary files "):
            raise ValueError("бинарные патчи не поддерживаются текстовым транспортом")
        elif line.startswith("@@"):
            in_header = False

    finish()
    if not changes:
        raise ValueError("файл не содержит поддерживаемых Git diff изменений")
    return changes


def _validate_patch_paths(root: Path, changes: list[PatchChange]) -> None:
    seen: set[PurePosixPath] = set()
    for change in changes:
        for relative in (change.old_path, change.new_path):
            if relative is None:
                continue
            if relative in seen:
                # Одна и та же пара old/new у rename естественна, повтор между разными
                # записями может означать неоднозначный/составной патч.
                continue
            seen.add(relative)
            _target_path(root, relative)


def _find_gnu_patch() -> tuple[str, str] | None:
    """Ищет GNU patch (на macOS Homebrew обычно устанавливает его как gpatch)."""
    for name in ("patch", "gpatch"):
        executable = shutil.which(name)
        if not executable:
            continue
        try:
            result = subprocess.run(
                [executable, "--version"],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                check=False,
                timeout=5,
            )
        except (OSError, subprocess.TimeoutExpired):
            continue
        version = result.stdout.decode("utf-8", errors="replace").splitlines()
        first_line = version[0].strip() if version else ""
        if result.returncode == 0 and first_line.startswith("GNU patch"):
            return executable, first_line
    return None


def _run_gnu_patch(
    executable: str,
    patch_data: bytes,
    root: Path,
    *,
    dry_run: bool,
    verbose: bool,
) -> subprocess.CompletedProcess[bytes]:
    """Запускает GNU patch в неинтерактивном режиме с поиском по контексту."""
    command = [
        executable,
        "--batch",
        "--forward",
        "--get=0",
        "--fuzz=2",
        "--remove-empty-files",
        "--no-backup-if-mismatch",
        "-p1",
        "-d",
        str(root),
    ]
    if dry_run:
        command.append("--dry-run")
    if verbose:
        command.append("--verbose")
    command.extend(["-i", "-"])

    env = os.environ.copy()
    env["LC_ALL"] = "C"
    env["PATCH_GET"] = "0"
    env["PATCH_VERSION_CONTROL"] = "none"
    return subprocess.run(
        command,
        input=patch_data,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
        check=False,
    )


def _patch_output(result: subprocess.CompletedProcess[bytes]) -> str:
    return (result.stdout + result.stderr).decode("utf-8", errors="replace").strip()


def _old_hunk_lines(hunk: bytes) -> list[tuple[bytes, bool]]:
    """Возвращает точные старые строки и пометки об удалении; разделитель diff — LF."""
    lines = BytesIO(hunk)
    header = lines.readline()
    match = _UNIFIED_HUNK.match(header)
    if match is None:
        return []
    try:
        old_left, new_left = (int(size or b"1") for size in match.groups())
    except ValueError:
        return []
    old_lines: list[tuple[bytes, bool]] = []
    previous_marker = b""
    for line in lines:
        if line.rstrip(b"\r\n") == b"\\ No newline at end of file":
            if previous_marker in (b" ", b"-"):
                old_line, removed = old_lines[-1]
                old_lines[-1] = (old_line.removesuffix(b"\n"), removed)
            previous_marker = b""
            continue
        if old_left == new_left == 0:
            break
        marker, text = line[:1], line[1:]
        if marker not in (b" ", b"-", b"+"):
            return []
        if header.endswith(b"\r\n") and text.endswith(b"\r\n"):
            text = text[:-2] + b"\n"
        if marker != b"+":
            old_left -= 1
            old_lines.append((text, marker == b"-"))
        if marker != b"-":
            new_left -= 1
        if old_left < 0 or new_left < 0:
            return []
        previous_marker = marker
    return old_lines if old_left == new_left == 0 else []


def _git_path_diagnostics(
    root: Path,
    prefix: bytes,
    sections: list[bytes],
    changes: list[PatchChange],
    by_name: dict[str, list[int]],
    output: str,
) -> list[dict]:
    failures = list(_GNU_PATH_FAILURE.finditer(output))
    if not failures:
        return []

    section_lines = []
    next_line = prefix.count(b"\n") + 1
    for section in sections:
        section_lines.append(next_line)
        next_line += section.count(b"\n")

    diagnostics = []
    for failure in failures:
        input_line, filename = failure.groups()
        if input_line is not None:
            line_number = int(input_line)
            index = bisect_right(section_lines, line_number) - 1
            if index < 0 or line_number > next_line:
                continue
            path = changes[index].old_path
            conflict_if_exists = False
            code = "source_file_missing"
            message = "Исходный файл отсутствует в рабочем дереве."
        else:
            indices = by_name.get(filename, [])
            if len(indices) != 1 or changes[indices[0]].old_path is not None:
                continue
            path = changes[indices[0]].new_path
            conflict_if_exists = True
            code = "destination_file_exists"
            message = "Патч создаёт файл, который уже существует в рабочем дереве."
        if path is None:
            continue
        try:
            if _target_path(root, path).exists() != conflict_if_exists:
                continue
        except (OSError, ValueError):
            continue
        diagnostics.append({"code": code, "path": path.as_posix(), "message": message})
    return diagnostics


def _git_diff_diagnostics(
    root: Path, patch: bytes, changes: list[PatchChange], stdout: bytes,
) -> list[dict]:
    prefix, *sections = _PATCH_SECTION.split(patch)
    if len(sections) != len(changes):
        return []

    # Имя из GNU patch используется только для поиска среди уже проверенных путей.
    by_name: dict[str, list[int]] = {}
    for index, change in enumerate(changes):
        names = {path.as_posix() for path in (change.old_path, change.new_path) if path is not None}
        display_names = names | {f"'{name}'" for name in names}
        if change.old_path and change.new_path and change.old_path != change.new_path:
            action = "copied" if change.is_copy else "renamed"
            destination = change.new_path.as_posix()
            suffix = f" ({action} from {change.old_path.as_posix()})"
            display_names.update((destination + suffix, f"'{destination}'" + suffix))
        for name in display_names:
            by_name.setdefault(name, []).append(index)

    output = os.fsdecode(stdout)
    diagnostics = _git_path_diagnostics(root, prefix, sections, changes, by_name, output)
    section_index = None
    hunks: list[bytes] = []
    original: list[bytes] = []
    for line in output.split("\n"):
        line = line.removesuffix("\r")
        if line.startswith("checking file "):
            indices = by_name.get(line.removeprefix("checking file "), [])
            section_index = indices[0] if len(indices) == 1 else None
            hunks = []
            original = []
            continue
        failed = _FAILED_HUNK.fullmatch(line)
        if failed is None or section_index is None:
            continue
        path = changes[section_index].old_path
        if path is None:
            continue
        if not hunks:
            hunks = _PATCH_HUNK.split(sections[section_index])[1:]
            try:
                target = _target_path(root, path)
                if not target.is_file():
                    continue
                original = list(BytesIO(target.read_bytes()))
            except (OSError, ValueError):
                section_index = None
                continue
        hunk, expected_line = (int(value) for value in failed.groups())
        if not 1 <= hunk <= len(hunks):
            continue
        old_lines = _old_hunk_lines(hunks[hunk - 1])
        if not old_lines:
            continue
        old = [text for text, _removed in old_lines]
        removed = {text for text, is_removed in old_lines if is_removed and text.strip()}
        matches = [
            start + 1 for start in range(len(original) - len(old) + 1)
            if original[start : start + len(old)] == old
        ]
        if not matches:
            reason = "context_not_found"
            message = "Старый фрагмент не найден."
        elif len(matches) > 1:
            reason = "ambiguous_match"
            message = "Старый фрагмент найден в нескольких местах."
        else:
            reason = "exact_match_rejected"
            message = "Есть точное совпадение, но GNU patch отклонил hunk."
        diagnostics.append({
            "code": "hunk_not_applicable",
            "reason": reason,
            "message": message,
            "path": path.as_posix(),
            "hunk": hunk,
            "expected_line": expected_line,
            "matching_lines": matches,
            "line_hints": [number for number, text in enumerate(original, 1) if text in removed],
        })
    return diagnostics


def _write_unpack_report(
    report_path: Path | str,
    *,
    status: str,
    patch_format: str,
    patch_sha256: str | None = None,
    changes: list[PatchChange] | None = None,
    diagnostics: list[dict] | None = None,
    reserved_paths: set[Path] | None = None,
) -> None:
    """Записывает результат; автоматический отчёт не перезаписывает существующие файлы."""
    report = {
        "schema": "pyencase.patch-report.v1",
        "status": status,
        "format": patch_format,
        "patch_sha256": patch_sha256,
        "files": [
            {
                "operation": change.kind,
                "old_path": change.old_path.as_posix() if change.old_path else None,
                "new_path": change.new_path.as_posix() if change.new_path else None,
            }
            for change in (changes or [])
        ],
        "diagnostics": diagnostics or [],
    }
    try:
        content = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
        destination = Path(report_path)
        if reserved_paths is None:
            destination = destination.expanduser().resolve()
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text(content, encoding="utf-8")
            return

        for index in count(1):
            candidate = destination if index == 1 else destination.with_suffix(f".{index}.json")
            if candidate in reserved_paths:
                continue
            try:
                with candidate.open("x", encoding="utf-8") as stream:
                    stream.write(content)
            except FileExistsError:
                continue
            print(f"[*] JSON-отчёт: {candidate}")
            return
    except (OSError, UnicodeError) as exc:
        print(f"[!] Не удалось записать JSON-отчёт {report_path}: {exc}")


def _unwrap_patch(patch: bytes) -> bytes:
    """Снимает UTF-8 BOM и внешнее Markdown-ограждение, не трогая строки патча."""
    patch = patch.removeprefix(BOM_UTF8)
    opening = _PATCH_FENCE.match(patch)
    if opening is None:
        return patch
    fence = opening[1]
    close_pattern = re.compile(rb"^" + re.escape(fence) + re.escape(fence[:1]) + rb"*[ \t]*\r?$", re.MULTILINE)
    closing = close_pattern.search(patch, opening.end())
    if closing is None:
        raise ValueError("Markdown-блок с патчем не закрыт.")
    if patch[closing.end():].strip(b" \t\r\n"):
        raise ValueError("После Markdown-блока с патчем есть лишний текст или ещё один блок.")
    return patch[opening.end():closing.start()]


def _feedback_excerpts(patch: bytes, diagnostics: list[dict]) -> list[str]:
    try:
        patch = _unwrap_patch(patch)
        changes = _parse_patch_changes(patch)
    except ValueError:
        return []
    sections = _PATCH_SECTION.split(patch)[1:]
    if len(sections) != len(changes):
        return []

    requested: dict[str, set[int]] = {}
    for diagnostic in diagnostics:
        path = diagnostic.get("path")
        hunks = diagnostic.get("hunks", [diagnostic.get("hunk")])
        if isinstance(path, str) and isinstance(hunks, list):
            requested.setdefault(path, set()).update(
                number for number in hunks if type(number) is int and number > 0
            )

    paths = [{str(path) for path in (change.old_path, change.new_path) if path is not None} for change in changes]
    unique_paths = {path for path in requested if sum(path in names for names in paths) == 1}
    excerpts = []
    for section, names in zip(sections, paths, strict=True):
        numbers = {number for path in names & unique_paths for number in requested[path]}
        if not numbers:
            continue
        header, *hunks = _PATCH_HUNK.split(section)
        selected = [body for number, body in enumerate(hunks, 1) if number in numbers]
        if selected:
            excerpts.append((header + b"".join(selected)).decode("utf-8", errors="backslashreplace"))
    return excerpts


def _feedback_source_context(selection: Sequence[str]) -> tuple[str, str]:
    path, first, last = selection
    try:
        start, end = int(first), int(last)
    except ValueError as exc:
        raise ValueError("начало и конец диапазона должны быть целыми числами.") from exc
    if not 1 <= start <= end:
        raise ValueError("строки диапазона должны быть положительными и идти по порядку.")

    relative = _safe_relative_path(path)
    target = _target_path(Path.cwd(), relative)
    if not target.is_file():
        raise ValueError(f"{relative}: нужен обычный текстовый файл.")
    with target.open(encoding="utf-8", newline="") as stream:
        selected = list(islice(stream, start - 1, end))
    if len(selected) != end - start + 1:
        raise ValueError(f"{relative}: диапазон {start}–{end} выходит за конец файла.")
    excerpt = "".join(selected)
    if "\x00" in excerpt:
        raise ValueError(f"{relative}: диапазон содержит двоичные данные.")

    label = f"{relative}, строки {start}–{end} (LINE_ENDING: {_line_ending(excerpt)})"
    if not excerpt.endswith(("\n", "\r")):
        label += ", последняя строка без перевода строки"
    return label, excerpt


def _feedback_code_block(content: str, language: str = "") -> list[str]:
    fence = "`" * max(3, 1 + max(map(len, re.findall(r"`+", content)), default=0))
    return [f"{fence}{language}", content.removesuffix("\n"), fence]


def _feedback_diagnostics(diagnostics: list[dict]) -> list[dict]:
    """Убирает из текста повторный вывод GNU patch, только если все отказы уже разобраны."""
    known_failures = sorted(
        f"Hunk #{item.get('hunk')} FAILED at {item.get('expected_line')}."
        for item in diagnostics if item.get("code") == "hunk_not_applicable"
    )
    if not known_failures:
        return diagnostics

    compact = []
    for item in diagnostics:
        message = item.get("message")
        if item.get("code") == "patch_not_applicable" and isinstance(message, str):
            failures = sorted(
                line for line in message.splitlines() if line and not _GNU_PATCH_INFO.fullmatch(line)
            )
            if failures == known_failures:
                continue
        compact.append(item)
    return compact


def patch_feedback(
    patch_path: Path,
    report_path: Path,
    *,
    output_path: Path | None = None,
    context: Sequence[str] | None = None,
    contexts: Sequence[Sequence[str]] = (),
) -> int:
    """Выводит диагностику, hunks и явно запрошенные строки исходника."""
    try:
        patch = patch_path.read_bytes()
        report = json.loads(report_path.read_text(encoding="utf-8"))
        if not isinstance(report, dict) or report.get("schema") != "pyencase.patch-report.v1":
            raise ValueError("ожидался отчёт pyencase.patch-report.v1.")
        if report.get("patch_sha256") != hashlib.sha256(patch).hexdigest():
            raise ValueError("SHA-256 патча не совпадает с отчётом.")
        if report.get("status") == "apply_failed":
            raise ValueError("запись могла начаться; сначала проверь рабочее дерево и git status.")
        if report.get("status") != "rejected":
            raise ValueError("для обратной связи нужен отчёт со статусом rejected.")
        diagnostics = report.get("diagnostics")
        if not isinstance(diagnostics, list) or not diagnostics or not all(isinstance(item, dict) for item in diagnostics):
            raise ValueError("отчёт не содержит диагностики.")
        selections = (context, *contexts) if context is not None else contexts
        source_contexts = [_feedback_source_context(selection) for selection in selections]
    except (OSError, ValueError) as exc:
        print(f"[!] Не удалось собрать обратную связь: {exc}")
        return 1

    lines = [
        f"Патч отклонён. SHA-256 исходного патча: {report['patch_sha256']}.",
        "Исправь только указанные изменения в исходном патче и верни новый полный патч.",
        "Если исходного патча нет в переписке, запроси его.",
        "",
        "Диагностика:",
    ]
    lines.extend(
        json.dumps(diagnostic, ensure_ascii=False, separators=(",", ":"))
        for diagnostic in _feedback_diagnostics(diagnostics)
    )

    excerpts = _feedback_excerpts(patch, diagnostics)
    if excerpts:
        lines.extend(["", "Фрагменты исходного патча (номера hunks относятся к полному патчу):"])
        for excerpt in excerpts:
            lines.extend(_feedback_code_block(excerpt, "diff"))
    else:
        lines.extend(["", "Отчёт не указывает однозначный фрагмент патча."])

    for label, excerpt in source_contexts:
        lines.extend(["", f"Текущий исходник: {label}.", *_feedback_code_block(excerpt)])

    feedback = "\n".join(lines) + "\n"
    if output_path is None:
        print(feedback, end="")
        return 0

    try:
        with output_path.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(feedback)
    except (OSError, UnicodeError) as exc:
        print(f"[!] Не удалось сохранить обратную связь: {exc}")
        return 1
    print(f"[*] Обратная связь: {output_path}")
    return 0


def unpack_code(
    patch_path: Path | str,
    dest_path: Path | str = ".",
    *,
    dry_run: bool = False,
    verbose: bool = False,
    report_path: Path | str | None = None,
) -> int:
    """Проверяет и применяет Git Diff или упрощённый Context Diff."""
    patch_input = Path(patch_path).absolute()
    patch_file = patch_input.resolve()
    root = Path(dest_path).resolve()
    context_format = False
    patch_format = "unknown"
    patch_sha256: str | None = None
    changes: list[PatchChange] = []

    def report(status: str, *diagnostics: dict) -> None:
        destination = report_path
        reserved_paths = None
        if destination is None:
            if status not in {"rejected", "apply_failed"} or not patch_input.name:
                return
            destination = patch_input.parent.resolve() / f"{patch_input.name}.report.json"
            reserved_paths = {
                root.joinpath(*relative.parts)
                for change in changes
                for relative in (change.old_path, change.new_path)
                if relative is not None
            }
        _write_unpack_report(
            destination,
            status=status,
            patch_format=patch_format,
            patch_sha256=patch_sha256,
            changes=changes,
            diagnostics=list(diagnostics),
            reserved_paths=reserved_paths,
        )

    action = "Проверка" if dry_run else "Применение"
    print(f"[*] {action} патча: {patch_file} -> {root}")

    if not root.is_dir():
        message = f"Каталог проекта не найден: {root}"
        print(f"[!] {message}")
        report("rejected", {"code": "project_directory_missing", "message": message})
        return 1
    if not patch_file.is_file():
        message = f"Файл патча не найден: {patch_file}"
        print(f"[!] {message}")
        report("rejected", {"code": "patch_file_missing", "message": message})
        return 1

    patch_tool = _find_gnu_patch()
    if patch_tool is None:
        message = "GNU patch не найден в PATH."
        print(f"[!] {message} Установи GNU patch (macOS Homebrew: gpatch).")
        report("rejected", {"code": "gnu_patch_missing", "message": message})
        return 1
    executable, version = patch_tool

    try:
        patch = patch_file.read_bytes()
        patch_sha256 = hashlib.sha256(patch).hexdigest()
        patch = _unwrap_patch(patch)
        context_format = is_context_diff(patch)
        patch_format = "context_diff" if context_format else "git_diff"
        changes = _parse_patch_changes(patch)
        _validate_patch_paths(root, changes)
        if context_format:
            patch = normalize_context_diff(patch, root, changes)
            changes = _parse_patch_changes(patch)
            _validate_patch_paths(root, changes)
        patch_for_gnu = patch if context_format else _quote_gnu_patch_headers(patch)
    except ContextDiffError as exc:
        print(f"[!] Патч отклонён до обращения к GNU patch: {exc}")
        report("rejected", exc.to_report())
        return 1
    except (OSError, UnicodeError, ValueError) as exc:
        print(f"[!] Патч отклонён до обращения к GNU patch: {exc}")
        report("rejected", {"code": "invalid_patch", "message": str(exc)})
        return 1

    if verbose:
        print(f"[*] {version}; fuzz=2")
        if context_format:
            print("[*] Context Diff разрешён в Git Unified Diff по точным совпадениям.")
        for change in changes:
            print(f"  {change.label}")

    # Сначала проверяем весь набор; до успешной проверки исходный проект не меняется.
    check = _run_gnu_patch(executable, patch_for_gnu, root, dry_run=True, verbose=verbose)
    check_output = _patch_output(check)
    if check.returncode:
        message = check_output or "GNU patch не смог применить патч."
        print("[!] GNU patch не смог найти подходящий контекст:")
        print(message)
        diagnostics = []
        if not context_format:
            diagnostics = _git_diff_diagnostics(root, patch, changes, check.stdout)
        report("rejected", *diagnostics, {"code": "patch_not_applicable", "message": message})
        return 1

    if dry_run:
        if verbose and check_output:
            print(check_output)
        print(f"[✓] Патч применим; затронуто файлов: {len(changes)}. Изменения не внесены.")
        report("dry_run_passed")
        return 0

    applied = _run_gnu_patch(executable, patch_for_gnu, root, dry_run=False, verbose=verbose)
    applied_output = _patch_output(applied)
    if applied.returncode:
        message = applied_output or "GNU patch завершился с ошибкой."
        print("[!] GNU patch завершился с ошибкой:")
        print(message)
        report("apply_failed", {"code": "patch_apply_failed", "message": message})
        return 1
    if verbose and applied_output:
        print(applied_output)

    # -E удаляет намеренно пустые результаты ADD/UPDATE/RENAME/COPY; восстанавливаем их.
    try:
        for change in changes:
            if change.new_path is None:
                continue
            target = _target_path(root, change.new_path)
            if not target.exists():
                target.parent.mkdir(parents=True, exist_ok=True)
                target.touch()
    except OSError as exc:
        message = f"Патч применён, но не удалось восстановить пустой файл: {exc}"
        print(f"[!] {message}")
        report("apply_failed", {"code": "empty_file_restore_failed", "message": str(exc)})
        return 1

    print(f"[✓] Патч применён; затронуто файлов: {len(changes)}")
    report("applied")
    return 0
