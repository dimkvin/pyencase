"""Normalize line-context patches into ordinary Git Unified Diff."""

from __future__ import annotations

import difflib
import re
from collections.abc import Iterable
from io import StringIO
from pathlib import Path, PurePosixPath

_GIT_HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+\d+(?:,\d+)? @@")


class ContextDiffError(ValueError):
    """A context-diff failure with fields suitable for a machine-readable report."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        path: str | None = None,
        line_numbers: list[int] | None = None,
        hunks: list[int] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.path = path
        self.line_numbers = line_numbers or []
        self.hunks = hunks or []

    def to_report(self) -> dict:
        result = {"code": self.code, "message": str(self)}
        if self.path is not None:
            result["path"] = self.path
        if self.line_numbers:
            key = "line_hints" if self.code == "context_not_found" else "matching_lines"
            result[key] = self.line_numbers
        if self.hunks:
            result["hunks"] = self.hunks
        return result


def _split_text_lines(text: str, *, keepends: bool = False) -> list[str]:
    """Разбивает по LF, CRLF и CR, оставляя прочие символы Unicode внутри строки."""
    with StringIO(text, newline="") as stream:
        lines = stream.readlines()
    return lines if keepends else [line.rstrip("\r\n") for line in lines]


def is_context_diff(patch: bytes) -> bool:
    """Return True when at least one hunk uses count-free ``@@`` syntax."""
    text = patch.decode("utf-8", errors="surrogateescape")
    hunks = [line for line in _split_text_lines(text) if line.startswith("@@")]
    return bool(hunks) and any(not _GIT_HUNK.match(line) for line in hunks)


def _parse_context_sections(patch: bytes) -> list[list[list[tuple[str, str]]]]:
    text = patch.decode("utf-8", errors="strict")
    lines = _split_text_lines(text)
    sections: list[list[list[tuple[str, str]]]] = []
    index = 0

    while index < len(lines):
        while index < len(lines) and not lines[index]:
            index += 1
        if index >= len(lines):
            break
        if not lines[index].startswith("diff --git "):
            raise ValueError(f"ожидался заголовок diff --git, строка {index + 1}")
        index += 1

        # Пропускаем заголовки файла (режим, ---/+++, index и т. п.).
        while index < len(lines) and not lines[index].startswith(("@@", "diff --git ")):
            index += 1

        hunks: list[list[tuple[str, str]]] = []
        while index < len(lines) and lines[index].startswith("@@"):
            header = lines[index]
            if _GIT_HUNK.match(header):
                raise ValueError("нельзя смешивать Context Diff и обычные Git hunks")
            if header != "@@":
                raise ValueError(f"строка {index + 1}: заголовок Context Diff должен быть ровно '@@'.")
            index += 1
            body: list[tuple[str, str]] = []
            while index < len(lines) and not lines[index].startswith(("@@", "diff --git ")):
                line = lines[index]
                index += 1
                if line == "\\ No newline at end of file":
                    continue
                if not line or line[0] not in " +-":
                    raise ValueError(
                        f"неверная строка Context Diff в строке {index}: "
                        "каждая строка должна начинаться с пробела, '+' или '-'."
                    )
                body.append((line[0], line[1:]))
            if not body or not any(marker in "+-" for marker, _ in body):
                raise ValueError(f"пустой hunk или hunk без изменений: {header}")
            hunks.append(body)
        sections.append(hunks)

    return sections


def _line_parts(line: str) -> tuple[str, str]:
    if line.endswith("\r\n"):
        return line[:-2], "\r\n"
    if line.endswith("\n") or line.endswith("\r"):
        return line[:-1], line[-1:]
    return line, ""


def _preferred_ending(lines: list[str], start: int, end: int) -> str:
    for line in lines[start:end]:
        _body, ending = _line_parts(line)
        if ending:
            return ending
    for distance in range(len(lines) + 1):
        for position in (start - distance - 1, end + distance):
            if 0 <= position < len(lines):
                _body, ending = _line_parts(lines[position])
                if ending:
                    return ending
    return "\n"


def _locate_hunk(path: str, original: list[str], body: list[tuple[str, str]], number: int):
    old = [value for marker, value in body if marker in " -"]
    original_bodies = [_line_parts(line)[0] for line in original]

    if not old:
        if original:
            raise ContextDiffError(
                "missing_anchor",
                f"{path}: hunk не содержит старого текста или контекста; "
                "добавь несколько неизменённых строк для привязки.",
                path=path,
                hunks=[number],
            )
        positions = [0]
    else:
        positions = [
            start for start in range(len(original_bodies) - len(old) + 1)
            if original_bodies[start : start + len(old)] == old
        ]

    if not positions:
        removed = {value for marker, value in body if marker == "-" and value.strip()}
        hints = [index + 1 for index, value in enumerate(original_bodies) if value in removed]
        if hints:
            hint_text = (
                " Отдельные удаляемые строки встречаются на строках: "
                + ", ".join(str(line) for line in hints[:8])
                + (", …" if len(hints) > 8 else ".")
            )
        else:
            hint_text = " Ни одна удаляемая строка отдельно не совпала с файлом."
        raise ContextDiffError(
            "context_not_found",
            f"{path}: старый фрагмент не найден; снимок устарел или контекст изменился.{hint_text} "
            "Обнови снимок или уточни старый фрагмент.",
            path=path,
            line_numbers=hints[:8],
            hunks=[number],
        )
    if len(positions) > 1:
        line_numbers = ", ".join(str(position + 1) for position in positions[:8])
        if len(positions) > 8:
            line_numbers += ", …"
        raise ContextDiffError(
            "ambiguous_match",
            f"{path}: старый фрагмент найден {len(positions)} раз "
            f"(строки начала: {line_numbers}); добавь больше контекста, "
            "автоматический выбор запрещён.",
            path=path,
            line_numbers=[position + 1 for position in positions[:8]],
            hunks=[number],
        )

    start = positions[0]
    end = start + len(old)
    ending = _preferred_ending(original, start, end)
    replacement: list[str] = []
    old_index = 0
    for marker, value in body:
        if marker == " ":
            replacement.append(original[start + old_index])
            old_index += 1
        elif marker == "-":
            old_index += 1
        else:
            replacement.append(value + ending)

    if old_index != len(old):
        raise ValueError(f"{path}: внутренне некорректный hunk; не удалось сопоставить старые строки.")

    if replacement:
        # Внутри файла у каждой строки, кроме последней, должен быть разделитель.
        for position in range(len(replacement) - 1):
            line_body, line_ending = _line_parts(replacement[position])
            if not line_ending:
                replacement[position] = line_body + ending
        # Если hunk доходит до EOF, сохраняем исходное наличие завершающего перевода строки.
        if end == len(original) and old:
            _last_body, last_ending = _line_parts(original[end - 1])
            new_body, _new_ending = _line_parts(replacement[-1])
            replacement[-1] = new_body + last_ending

    return start, end, replacement


def _apply_update(path: str, source: str, hunks: list[list[tuple[str, str]]]) -> str:
    original = _split_text_lines(source, keepends=True)
    located = [
        (*_locate_hunk(path, original, hunk, number), number)
        for number, hunk in enumerate(hunks, 1)
    ]
    ordered = sorted(located, key=lambda item: item[0])
    for index in range(1, len(ordered)):
        previous, current = ordered[index - 1], ordered[index]
        same_empty_anchor = current[0] == previous[0] and (
            current[0] == current[1] or previous[0] == previous[1]
        )
        if current[0] < previous[1] or same_empty_anchor:
            raise ContextDiffError(
                "overlapping_hunks",
                f"{path}: hunks перекрываются; объедини изменения в один hunk.",
                path=path,
                line_numbers=[previous[0] + 1, current[0] + 1],
                hunks=sorted([previous[3], current[3]]),
            )

    result = list(original)
    for start, end, replacement, _number in reversed(ordered):
        result[start:end] = replacement
    return "".join(result)


def _quote_git_path(value: str) -> str:
    if not any(char.isspace() or char in '\\"' or ord(char) < 32 for char in value):
        return value
    escaped = []
    for char in value:
        if char == "\\":
            escaped.append("\\\\")
        elif char == '"':
            escaped.append('\\"')
        elif char == "\t":
            escaped.append("\\t")
        elif char == "\n":
            escaped.append("\\n")
        elif char == "\r":
            escaped.append("\\r")
        elif ord(char) < 32 or ord(char) == 127:
            escaped.append(f"\\{ord(char):03o}")
        else:
            escaped.append(char)
    return '"' + "".join(escaped) + '"'


def _make_git_patch(old_path, new_path, old_text: str, new_text: str) -> bytes:
    old_name = old_path.as_posix() if old_path is not None else new_path.as_posix()
    new_name = new_path.as_posix() if new_path is not None else old_path.as_posix()
    git_header = f"diff --git {_quote_git_path('a/' + old_name)} {_quote_git_path('b/' + new_name)}\n"
    mode_header = ""
    if old_path is None:
        mode_header = "new file mode 100644\n"
        from_name = "/dev/null"
    else:
        from_name = _quote_git_path("a/" + old_name)
    if new_path is None:
        mode_header = "deleted file mode 100644\n"
        to_name = "/dev/null"
    else:
        to_name = _quote_git_path("b/" + new_name)

    diff_lines = list(difflib.unified_diff(
        _split_text_lines(old_text, keepends=True),
        _split_text_lines(new_text, keepends=True),
        fromfile=from_name,
        tofile=to_name,
        n=3,
        lineterm="\n",
    ))
    output = [git_header, mode_header]
    for line in diff_lines:
        if line.startswith(("--- ", "+++ ", "@@")):
            output.append(line if line.endswith("\n") else line + "\n")
        elif line.startswith((" ", "+", "-")):
            if line.endswith("\n"):
                output.append(line)
            else:
                output.extend((line + "\n", "\\ No newline at end of file\n"))
        else:
            output.append(line if line.endswith("\n") else line + "\n")
    return "".join(output).encode("utf-8")


def normalize_context_diff(patch: bytes, root: Path, changes: Iterable[object]) -> bytes:
    """Resolve exact Context Diff matches and return a regular Git patch."""
    sections = _parse_context_sections(patch)
    change_list = list(changes)
    if len(sections) != len(change_list):
        raise ValueError("число файлов в Context Diff не совпадает с разобранными заголовками.")

    normalized: list[bytes] = []
    seen_paths: set[PurePosixPath] = set()
    for change, hunks in zip(change_list, sections, strict=True):
        old_path = change.old_path
        new_path = change.new_path
        identity = old_path if old_path is not None else new_path
        if identity in seen_paths:
            raise ValueError(f"{identity}: файл указан в нескольких секциях; объедини изменения в одну.")
        if identity is not None:
            seen_paths.add(identity)
        if old_path is not None and new_path is not None and old_path != new_path:
            raise ValueError(f"переименование {old_path} -> {new_path} в Context Diff не поддерживается; используй delete + add.")

        old_file = root.joinpath(*old_path.parts) if old_path is not None else None
        new_file = root.joinpath(*new_path.parts) if new_path is not None else None
        if old_file is not None:
            if not old_file.is_file():
                if old_file.exists():
                    raise ValueError(f"{old_path}: исходный путь не является обычным файлом.")
                raise ContextDiffError(
                    "source_file_missing",
                    f"{old_path}: исходный файл отсутствует в рабочем дереве.",
                    path=str(old_path),
                )
            try:
                old_text = old_file.read_bytes().decode("utf-8")
            except UnicodeDecodeError as exc:
                raise ValueError(f"{old_path}: Context Diff поддерживает только UTF-8 текстовые файлы.") from exc
        else:
            old_text = ""

        if old_path is None:
            if new_file is None:
                raise ValueError("в патче отсутствует путь нового файла.")
            if new_file.exists():
                raise ContextDiffError(
                    "destination_file_exists",
                    f"{new_path}: патч создаёт файл, который уже существует в рабочем дереве.",
                    path=str(new_path),
                )
            if len(hunks) > 1 or any(marker != "+" for marker, _ in (hunks[0] if hunks else [])):
                raise ValueError(f"{new_path}: новый файл должен содержать один hunk только со строками '+'.")
            new_text = "".join(value + "\n" for marker, value in (hunks[0] if hunks else []))
        elif new_path is None:
            if not old_text:
                raise ValueError(f"{old_path}: удаление пустого файла выполняй обычным Git Diff.")
            if not hunks:
                raise ValueError(f"{old_path}: для удаления файла нужен hunk со всем его содержимым.")
            new_text = _apply_update(str(old_path), old_text, hunks)
            if new_text:
                raise ValueError(f"{old_path}: удаление должно явно покрывать всё содержимое файла.")
        else:
            if not hunks:
                raise ValueError(f"{old_path}: для изменения файла отсутствуют hunks.")
            new_text = _apply_update(str(old_path), old_text, hunks)
            if new_text == old_text:
                raise ValueError(f"{old_path}: Context Diff не содержит фактических изменений.")

        normalized.append(_make_git_patch(old_path, new_path, old_text, new_text))

    return b"".join(normalized)
