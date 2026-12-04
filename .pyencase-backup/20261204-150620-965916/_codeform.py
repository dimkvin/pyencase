"""
Упаковка текстовых файлов проекта и безопасный обмен изменениями с ИИ.

Поддерживаются три формата:
- legacy-дамп прежнего формата (читается для обратной совместимости);
- AI snapshot v1 (создаётся через `pack_code --ai`);
- AI changeset v1 (создаётся агентом и применяется через `unpack_code`).

AI snapshot содержит SHA-256 каждого файла и контрольную сумму всего набора.
AI changeset применяется только к тому состоянию проекта, из которого сделан
snapshot. Перед записью проверяются базовая контрольная сумма, пути и хеши.
Изменяемые файлы по умолчанию копируются в `.pyencase-backup/`.
"""

from __future__ import annotations

import fnmatch
import hashlib
import os
import re
import shutil
import stat
import tempfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Iterable

# === НАСТРОЙКИ ===

BINARY_EXTENSIONS = {
    ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".svg", ".ico", ".webp",
    ".ttf", ".ttc", ".otf", ".woff", ".woff2",
    ".pdf", ".docx", ".xlsx", ".xls", ".ods", ".odt", ".pptx",
    ".exe", ".dll", ".so", ".dylib", ".pyc", ".pyo", ".class",
    ".zip", ".tar", ".gz", ".7z", ".rar", ".drawio", ".old",
}

ALWAYS_EXCLUDE_DIRS = {
    ".git", "__pycache__", ".venv", "venv", "env", "node_modules",
    ".mypy_cache", ".pytest_cache", "build", "dist", ".tox", "eggs",
    ".eggs", ".pyencase-backup",
}

OUTPUT_FILE = "project_dump.txt"
_FILE_SEP = "=" * 80
_FILE_PREFIX = "FILE: "
_AI_FORMAT_SNAPSHOT = "PYENCASE SNAPSHOT: 1"
_AI_FORMAT_CHANGESET = "PYENCASE CHANGESET: 1"
_HASH_RE = re.compile(r"^[0-9a-f]{64}$")


@dataclass(frozen=True)
class Change:
    """Одна операция changeset."""

    op: str
    path: str | None = None
    source: str | None = None
    destination: str | None = None
    expected: str | None = None
    content: str | None = None


# === ПАРСЕР .gitignore ===


def load_gitignore(root_path: Path) -> list[str]:
    """Загружает простые паттерны из .gitignore (поддержка как в прежнем pyencase)."""
    patterns: list[str] = []
    gitignore_path = root_path / ".gitignore"
    if not gitignore_path.exists():
        print(f"[!] .gitignore не найден в {root_path}")
        return patterns

    try:
        lines = gitignore_path.read_text(encoding="utf-8", errors="ignore").splitlines()
    except OSError as exc:
        print(f"[!] Не удалось прочитать .gitignore: {exc}")
        return patterns

    for line in lines:
        line = line.strip()
        if line and not line.startswith("#"):
            patterns.append(line)
    print(f"[+] Загружено {len(patterns)} паттернов из .gitignore")
    return patterns


def is_ignored_by_gitignore(rel_path: Path, patterns: list[str]) -> bool:
    """Проверяет путь по поддерживаемому подмножеству синтаксиса .gitignore."""
    path_str = rel_path.as_posix()
    for pattern in patterns:
        if pattern.startswith("!"):
            # Отрицания в старом упрощённом парсере не поддерживаются.
            continue
        pattern_clean = pattern.lstrip("/")
        if pattern_clean.endswith("/"):
            directory_pattern = pattern_clean.rstrip("/")
            if any(fnmatch.fnmatch(part, directory_pattern) for part in rel_path.parts):
                return True
            continue
        if fnmatch.fnmatch(path_str, pattern_clean) or fnmatch.fnmatch(rel_path.name, pattern_clean):
            return True
        if "**" in pattern_clean:
            regex = pattern_clean.replace("**/", "(.*/)?").replace("**", ".*")
            regex = regex.replace("*", "[^/]*")
            if re.match(f"^{regex}$", path_str):
                return True
    return False


# === СБОР ФАЙЛОВ ===


def is_binary_file(file_path: Path) -> bool:
    """Быстрая эвристика: расширение и нулевые байты в первых 8 KiB."""
    if file_path.suffix.lower() in BINARY_EXTENSIONS:
        return True
    try:
        with file_path.open("rb") as stream:
            return b"\x00" in stream.read(8192)
    except OSError:
        return True


def collect_files(root_path: Path, gitignore_patterns: list[str]):
    """Собирает текстовые файлы, не переходя по symlink-каталогам/файлам."""
    files: list[tuple[Path, Path]] = []
    excluded_count = 0
    binary_count = 0

    for dirpath, dirnames, filenames in os.walk(root_path, followlinks=False):
        dir_path = Path(dirpath)
        rel_dir = dir_path.relative_to(root_path)
        kept_dirs = []
        for dirname in dirnames:
            candidate = dir_path / dirname
            rel_candidate = rel_dir / dirname
            if candidate.is_symlink() or dirname in ALWAYS_EXCLUDE_DIRS or is_ignored_by_gitignore(
                rel_candidate, gitignore_patterns
            ):
                excluded_count += 1
                continue
            kept_dirs.append(dirname)
        dirnames[:] = kept_dirs

        for filename in filenames:
            file_path = dir_path / filename
            rel_path = file_path.relative_to(root_path)
            if filename in {OUTPUT_FILE, ".git"} or file_path.is_symlink():
                excluded_count += 1
                continue
            if is_ignored_by_gitignore(rel_path, gitignore_patterns):
                excluded_count += 1
                continue
            if is_binary_file(file_path):
                binary_count += 1
                continue
            files.append((rel_path, file_path))

    files.sort(key=lambda item: item[0].as_posix())
    print(f"[+] Найдено файлов: {len(files)}")
    print(f"[!] Исключено по .gitignore/служебным правилам: {excluded_count}")
    print(f"[!] Пропущено бинарников: {binary_count}")
    return files


def generate_tree(files: list[tuple[Path, Path]]) -> str:
    """Генерирует дерево файлов."""
    tree: dict = {}
    for rel_path, _ in files:
        current = tree
        for part in rel_path.parts:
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


# === ХЕШИ И AI SNAPSHOT ===


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _read_utf8(path: Path) -> tuple[str, bytes]:
    """Читает файл без потери байтов; невалидный UTF-8 не маскируется заменами."""
    data = path.read_bytes()
    return data.decode("utf-8"), data


def _manifest_id(entries: Iterable[tuple[str, str]]) -> str:
    """Стабильный хеш списка относительных путей и SHA-256 их содержимого."""
    digest = hashlib.sha256()
    for rel_path, file_hash in sorted(entries, key=lambda item: item[0]):
        digest.update(rel_path.encode("utf-8"))
        digest.update(b"\0")
        digest.update(file_hash.encode("ascii"))
        digest.update(b"\n")
    return digest.hexdigest()


def _snapshot_entries(files: list[tuple[Path, Path]]) -> tuple[list[tuple[str, Path, str, str]], str]:
    entries: list[tuple[str, Path, str, str]] = []
    hashes: list[tuple[str, str]] = []
    for rel_path, abs_path in files:
        content, data = _read_utf8(abs_path)
        rel = rel_path.as_posix()
        if "\n" in rel or "\r" in rel or rel != rel.strip():
            raise ValueError(f"путь нельзя безопасно представить в текстовом формате: {rel!r}")
        file_hash = _sha256(data)
        entries.append((rel, abs_path, content, file_hash))
        hashes.append((rel, file_hash))
    return entries, _manifest_id(hashes)


def _new_separator(base_hash: str) -> str:
    # Контент-зависимый маркер практически исключает случайное совпадение с кодом.
    return f"@@PYENCASE-FILE-{base_hash}@@"


def _write_ai_snapshot(root_path: Path, output_path: Path, files: list[tuple[Path, Path]]) -> int:
    try:
        entries, base_hash = _snapshot_entries(files)
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        print(f"[!] AI snapshot не создан: файл нельзя безопасно представить в формате: {exc}")
        return 1

    separator = _new_separator(base_hash)
    tree = generate_tree(files)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with output_path.open("w", encoding="utf-8", newline="\n") as out:
            out.write(f"{_AI_FORMAT_SNAPSHOT}\n")
            out.write(f"PROJECT: {root_path.name}\n")
            out.write(f"BASE: {base_hash}\n")
            out.write(f"SEPARATOR: {separator}\n")
            out.write(f"FILES: {len(entries)}\n\n")
            out.write("=== СТРУКТУРА ПРОЕКТА ===\n")
            out.write(tree)
            out.write("\n\n=== СОДЕРЖИМОЕ ФАЙЛОВ ===\n")
            for rel, _abs_path, content, file_hash in entries:
                out.write(f"\n{separator}\n")
                out.write(f"FILE: {rel}\n")
                out.write(f"SHA256: {file_hash}\n")
                out.write(f"{separator}\n")
                out.write(content)
    except OSError as exc:
        print(f"[!] Не удалось записать snapshot: {exc}")
        return 1

    size_mb = output_path.stat().st_size / (1024 * 1024)
    print(f"[✓] AI snapshot создан: {output_path} ({size_mb:.2f} MB)")
    print(f"[✓] Файлов: {len(entries)}")
    print(f"[✓] BASE: {base_hash}")
    return 0


def pack_code(root_path: Path | str, output_path: Path | str, *, ai: bool = False) -> int:
    """Упаковывает проект. `ai=True` создаёт snapshot с манифестом и хешами."""
    root_path = Path(root_path).resolve()
    output_path = Path(output_path).resolve()
    print(f"[*] Упаковка проекта: {root_path}")
    if not root_path.is_dir():
        print(f"[!] Каталог проекта не найден: {root_path}")
        return 1

    patterns = load_gitignore(root_path)
    try:
        output_relative = output_path.relative_to(root_path)
        if ai and output_relative.name != OUTPUT_FILE:
            print(
                f"[!] AI snapshot внутри проекта должен называться {OUTPUT_FILE}; "
                "для другого имени сохрани его за пределами проекта"
            )
            return 1
        patterns.append(output_relative.as_posix())
    except ValueError:
        pass
    files = collect_files(root_path, patterns)
    if not files:
        print("[!] Не найдено ни одного файла для упаковки")
        return 1

    if ai:
        return _write_ai_snapshot(root_path, output_path, files)

    # Старый формат оставлен для совместимости со старыми инструментами.
    tree_str = generate_tree(files)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with output_path.open("w", encoding="utf-8", newline="\n") as out:
            out.write(f"{_FILE_SEP}\n")
            out.write(f"ДАМП ПРОЕКТА: {root_path.name}\n")
            out.write(f"Дата: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
            out.write(f"Всего файлов: {len(files)}\n")
            out.write(f"{_FILE_SEP}\n\n")
            out.write("=== СТРУКТУРА ПРОЕКТА ===\n")
            out.write(tree_str)
            out.write("\n\n")
            out.write(f"{_FILE_SEP}\n=== СОДЕРЖИМОЕ ФАЙЛОВ ===\n{_FILE_SEP}\n")
            for rel_path, abs_path in files:
                try:
                    content, _ = _read_utf8(abs_path)
                except (OSError, UnicodeDecodeError) as exc:
                    print(f"[!] Пропущен {rel_path}: {exc}")
                    continue
                out.write(f"\n{_FILE_SEP}\n{_FILE_PREFIX}{rel_path.as_posix()}\n{_FILE_SEP}\n")
                out.write(content)
                # В старом формате разделитель требует перевода строки после тела.
                if content and not content.endswith("\n"):
                    out.write("\n")
    except OSError as exc:
        print(f"[!] Не удалось записать дамп: {exc}")
        return 1

    size_mb = output_path.stat().st_size / (1024 * 1024)
    print(f"[✓] Готово! Файл: {output_path}")
    print(f"[✓] Размер: {size_mb:.2f} MB")
    print(f"[✓] Файлов в дампе: {len(files)}")
    return 0


# === ПАРСИНГ И ПРОВЕРКА ПУТЕЙ ===


def _header_value(text: str, key: str) -> str | None:
    match = re.search(rf"(?m)^{re.escape(key)}: (.*)$", text)
    return match.group(1).strip() if match else None


def _safe_relative_path(raw_path: str) -> PurePosixPath:
    """Проверяет путь из дампа до обращения к файловой системе."""
    if raw_path != raw_path.strip() or "\n" in raw_path or "\r" in raw_path:
        raise ValueError("пробелы по краям и переводы строк в пути запрещены")
    raw_path = raw_path.replace("\\", "/")
    if not raw_path or "\x00" in raw_path:
        raise ValueError("пустой путь или NUL в пути")
    windows_path = PureWindowsPath(raw_path)
    posix_path = PurePosixPath(raw_path)
    if posix_path.is_absolute() or windows_path.is_absolute() or windows_path.drive:
        raise ValueError("абсолютные пути и пути с диском запрещены")
    if any(part in ("", ".", "..") for part in raw_path.split("/")):
        raise ValueError("путь содержит недопустимый компонент")
    return posix_path


def _target_path(root: Path, raw_path: str) -> Path:
    """Возвращает путь внутри root и блокирует выход через symlink-компоненты."""
    rel = _safe_relative_path(raw_path)
    root_resolved = root.resolve()
    target = root_resolved.joinpath(*rel.parts)
    current = root_resolved
    for part in rel.parts:
        current = current / part
        if current.is_symlink():
            raise ValueError(f"символьные ссылки в целевом пути запрещены: {raw_path}")
    resolved_parent = target.parent.resolve()
    try:
        resolved_parent.relative_to(root_resolved)
    except ValueError as exc:
        raise ValueError(f"путь выходит за пределы каталога назначения: {raw_path}") from exc
    return target


def _parse_snapshot(text: str) -> tuple[str, str, list[tuple[str, str, str]]]:
    if not text.startswith(_AI_FORMAT_SNAPSHOT + "\n"):
        raise ValueError("неверный заголовок AI snapshot")
    base_hash = _header_value(text, "BASE")
    separator = _header_value(text, "SEPARATOR")
    if not base_hash or not _HASH_RE.fullmatch(base_hash):
        raise ValueError("в snapshot отсутствует корректный BASE")
    if separator != _new_separator(base_hash):
        raise ValueError("SEPARATOR не соответствует BASE")
    file_count = _header_value(text, "FILES")
    if file_count is None or not file_count.isdigit():
        raise ValueError("в snapshot отсутствует корректное количество файлов")

    pattern = re.compile(
        rf"\n{re.escape(separator)}\nFILE: ([^\n]+)\nSHA256: ([0-9a-f]{{64}})\n"
        rf"{re.escape(separator)}\n(.*?)"
        rf"(?=\n{re.escape(separator)}\nFILE: |\Z)",
        re.DOTALL,
    )
    entries: list[tuple[str, str, str]] = []
    for raw_path, expected_hash, content in pattern.findall(text):
        if _sha256(content.encode("utf-8")) != expected_hash:
            raise ValueError(f"SHA256 не совпадает для файла {raw_path}")
        entries.append((raw_path, expected_hash, content))
    if not entries:
        raise ValueError("в snapshot не найдено ни одного файла")
    if len(entries) != int(file_count):
        raise ValueError(f"в snapshot ожидалось {file_count} файлов, найдено {len(entries)}")
    if len({item[0] for item in entries}) != len(entries):
        raise ValueError("в snapshot повторяются пути файлов")
    actual_base = _manifest_id((raw_path, file_hash) for raw_path, file_hash, _ in entries)
    if actual_base != base_hash:
        raise ValueError("BASE snapshot не соответствует манифесту файлов")
    return base_hash, separator, entries


def _parse_changeset(text: str) -> tuple[str, str, list[Change]]:
    if not text.startswith(_AI_FORMAT_CHANGESET + "\n"):
        raise ValueError("неверный заголовок AI changeset")
    base_hash = _header_value(text, "BASE")
    separator = _header_value(text, "SEPARATOR")
    if not base_hash or not _HASH_RE.fullmatch(base_hash):
        raise ValueError("в changeset отсутствует корректный BASE")
    if separator != _new_separator(base_hash):
        raise ValueError("SEPARATOR не соответствует BASE")

    pattern = re.compile(
        rf"\n{re.escape(separator)}\nOP: (ADD|UPDATE|DELETE|RENAME)\n"
        rf"((?:[A-Z_]+: [^\n]*\n)*){re.escape(separator)}\n(.*?)"
        rf"(?=\n{re.escape(separator)}\nOP: |\Z)",
        re.DOTALL,
    )
    changes: list[Change] = []
    for operation, metadata_text, content in pattern.findall(text):
        metadata: dict[str, str] = {}
        for line in metadata_text.splitlines():
            if ": " not in line:
                raise ValueError(f"неверная строка метаданных changeset: {line}")
            key, value = line.split(": ", 1)
            if key in metadata:
                raise ValueError(f"повтор метаданных {key}")
            metadata[key] = value.strip()
        expected_keys = {
            "ADD": {"FILE", "EXPECT"},
            "UPDATE": {"FILE", "EXPECT"},
            "DELETE": {"FILE", "EXPECT"},
            "RENAME": {"FROM", "TO", "EXPECT"},
        }[operation]
        if set(metadata) != expected_keys:
            raise ValueError(f"для {operation} нужны метаданные: {', '.join(sorted(expected_keys))}")
        expected = metadata["EXPECT"]
        if operation == "ADD":
            if expected != "ABSENT":
                raise ValueError("для ADD значение EXPECT должно быть ABSENT")
            changes.append(Change(op=operation, path=metadata["FILE"], expected=expected, content=content))
        elif operation in {"UPDATE", "DELETE"}:
            if not _HASH_RE.fullmatch(expected):
                raise ValueError(f"для {operation} EXPECT должен быть SHA-256")
            if operation == "DELETE" and content:
                raise ValueError("DELETE не должен содержать тело файла")
            changes.append(Change(op=operation, path=metadata["FILE"], expected=expected,
                                  content=content if operation == "UPDATE" else None))
        else:
            if not _HASH_RE.fullmatch(expected):
                raise ValueError("для RENAME EXPECT должен быть SHA-256")
            if content:
                raise ValueError("RENAME не должен содержать тело файла")
            changes.append(Change(op=operation, source=metadata["FROM"],
                                  destination=metadata["TO"], expected=expected))
    if not changes:
        raise ValueError("в changeset не найдено ни одной операции")
    return base_hash, separator, changes


def _current_manifest(root: Path, exclude: set[Path] | None = None) -> tuple[str, dict[str, str]]:
    patterns = load_gitignore(root)
    files = collect_files(root, patterns)
    excluded = {item.resolve() for item in (exclude or set())}
    hashes: dict[str, str] = {}
    for rel_path, abs_path in files:
        if abs_path.resolve() in excluded:
            continue
        hashes[rel_path.as_posix()] = _sha256(abs_path.read_bytes())
    return _manifest_id(hashes.items()), hashes


def _backup_path(root: Path) -> Path:
    backup_parent = root.resolve() / ".pyencase-backup"
    if backup_parent.is_symlink():
        raise ValueError("каталог .pyencase-backup не должен быть символьной ссылкой")
    if backup_parent.exists() and not backup_parent.is_dir():
        raise ValueError("путь .pyencase-backup существует и не является каталогом")
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    base = backup_parent / stamp
    candidate = base
    suffix = 1
    while candidate.exists():
        candidate = base.with_name(f"{base.name}-{suffix}")
        suffix += 1
    return candidate


def _write_text_atomic(target: Path, content: str) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    # Замена через временный файл не должна превращать исполняемый скрипт
    # в файл с правами 0600 (это стандартный режим NamedTemporaryFile).
    mode = stat.S_IMODE(target.stat().st_mode) if target.exists() else 0o644
    temp_name = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", newline="", dir=target.parent,
            prefix=f".{target.name}.", suffix=".pyencase-tmp", delete=False,
        ) as stream:
            temp_name = stream.name
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temp_name, mode)
        os.replace(temp_name, target)
    finally:
        if temp_name and os.path.exists(temp_name):
            try:
                os.unlink(temp_name)
            except OSError:
                pass


def _backup_files(root: Path, paths: Iterable[Path], backup: bool) -> Path | None:
    existing = [path for path in paths if path.exists()]
    if not backup or not existing:
        return None
    backup_root = _backup_path(root)
    for path in existing:
        relative = path.relative_to(root.resolve())
        target = backup_root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)
    print(f"[+] Резервные копии: {backup_root}")
    return backup_root


def _restore_snapshot(
    root: Path,
    entries: list[tuple[str, str, str]],
    *,
    dry_run: bool,
    backup: bool,
) -> int:
    try:
        plans: list[tuple[Path, str]] = []
        for raw_path, _file_hash, content in entries:
            target = _target_path(root, raw_path)
            plans.append((target, content))
        if dry_run:
            for target, _content in plans:
                print(f"[DRY-RUN] WRITE {target.relative_to(root.resolve()).as_posix()}")
            return 0
        root.mkdir(parents=True, exist_ok=True)
        _backup_files(root, [target for target, _ in plans], backup)
        for target, content in plans:
            _write_text_atomic(target, content)
        print(f"[✓] Восстановлено файлов: {len(plans)}")
        return 0
    except (OSError, ValueError) as exc:
        print(f"[!] Восстановление snapshot остановлено: {exc}")
        return 1


def _apply_changeset(
    root: Path,
    base_hash: str,
    changes: list[Change],
    *,
    dump_path: Path,
    dry_run: bool,
    backup: bool,
) -> int:
    try:
        if not root.is_dir():
            raise ValueError(f"каталог проекта не существует: {root}")
        current_base, manifest = _current_manifest(root, exclude={dump_path})
        if current_base != base_hash:
            raise ValueError(
                "проект отличается от исходного snapshot (BASE mismatch). "
                "Не применяю изменения: создай новый pack_code --ai или восстанови исходное состояние."
            )

        touched: set[str] = set()
        plans: list[tuple[Change, Path, Path | None]] = []
        for change in changes:
            if change.op in {"ADD", "UPDATE", "DELETE"}:
                assert change.path is not None
                target = _target_path(root, change.path)
                key = change.path.replace("\\", "/")
                if key in touched:
                    raise ValueError(f"несколько операций затрагивают один путь: {key}")
                touched.add(key)
                actual_hash = manifest.get(key)
                if change.op == "ADD":
                    if actual_hash is not None or target.exists():
                        raise ValueError(f"ADD: файл уже существует: {key}")
                else:
                    if actual_hash is None:
                        raise ValueError(f"{change.op}: файл отсутствует в исходном snapshot: {key}")
                    if actual_hash != change.expected:
                        raise ValueError(f"{change.op}: SHA256 исходного файла не совпадает: {key}")
                plans.append((change, target, None))
            elif change.op == "RENAME":
                assert change.source is not None and change.destination is not None
                source = _target_path(root, change.source)
                destination = _target_path(root, change.destination)
                source_key = change.source.replace("\\", "/")
                destination_key = change.destination.replace("\\", "/")
                if source_key in touched or destination_key in touched:
                    raise ValueError("несколько операций затрагивают один и тот же путь")
                touched.update((source_key, destination_key))
                if manifest.get(source_key) != change.expected:
                    raise ValueError(f"RENAME: исходный файл отсутствует или SHA256 не совпадает: {source_key}")
                if destination_key in manifest or destination.exists():
                    raise ValueError(f"RENAME: целевой путь уже существует: {destination_key}")
                plans.append((change, source, destination))

        if dry_run:
            for change, target, destination in plans:
                if change.op == "RENAME":
                    assert destination is not None
                    print(f"[DRY-RUN] RENAME {target.relative_to(root.resolve())} -> {destination.relative_to(root.resolve())}")
                else:
                    print(f"[DRY-RUN] {change.op} {target.relative_to(root.resolve())}")
            return 0

        backup_candidates = [target for change, target, _destination in plans if change.op != "ADD"]
        backup_root = _backup_files(root.resolve(), backup_candidates, backup)

        applied: list[tuple[Change, Path, Path | None]] = []
        try:
            for change, target, destination in plans:
                if change.op in {"ADD", "UPDATE"}:
                    assert change.content is not None
                    _write_text_atomic(target, change.content)
                elif change.op == "DELETE":
                    target.unlink()
                elif change.op == "RENAME":
                    assert destination is not None
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    target.rename(destination)
                applied.append((change, target, destination))
        except Exception:
            # Откатываем уже выполненные операции в обратном порядке из сохранённых копий.
            if backup:
                rollback_root = backup_root
            else:
                rollback_root = None
            for change, target, destination in reversed(applied):
                try:
                    if change.op == "ADD":
                        target.unlink(missing_ok=True)
                    elif change.op == "RENAME" and destination is not None:
                        if destination.exists():
                            target.parent.mkdir(parents=True, exist_ok=True)
                            destination.rename(target)
                    elif rollback_root is not None:
                        relative = target.relative_to(root.resolve())
                        saved = rollback_root / relative
                        if saved.exists():
                            target.parent.mkdir(parents=True, exist_ok=True)
                            shutil.copy2(saved, target)
                except OSError:
                    pass
            raise

        print(f"[✓] Применено операций: {len(plans)}")
        return 0
    except (OSError, ValueError) as exc:
        print(f"[!] Changeset не применён: {exc}")
        return 1


def _unpack_legacy(text: str, dest_path: Path, *, dry_run: bool, backup: bool) -> int:
    """Читает прежний формат; удаление/переименование в нём не поддерживаются."""
    pattern = re.compile(
        rf"\n{re.escape(_FILE_SEP)}\n{re.escape(_FILE_PREFIX)}(.+?)\n"
        rf"{re.escape(_FILE_SEP)}\n(.*?)(?=\n{re.escape(_FILE_SEP)}\n{re.escape(_FILE_PREFIX)}|\Z)",
        re.DOTALL,
    )
    matches = pattern.findall(text)
    if not matches:
        print("[!] Не найдено ни одного файла в дампе (возможно, неверный формат)")
        return 1

    try:
        plans: list[tuple[Path, str]] = []
        seen: set[str] = set()
        for raw_path, content in matches:
            rel = _safe_relative_path(raw_path)
            key = rel.as_posix()
            if key in seen:
                raise ValueError(f"повтор пути в дампе: {key}")
            seen.add(key)
            # Старый pack_code добавлял один LF перед разделителем для файлов без LF.
            # Сохраняем прежнее поведение распаковки старых дампов.
            if content.endswith("\n"):
                content = content[:-1]
            plans.append((_target_path(dest_path, key), content))

        dest_path.mkdir(parents=True, exist_ok=True)
        if dry_run:
            for target, _content in plans:
                print(f"[DRY-RUN] WRITE {target.relative_to(dest_path.resolve())}")
            return 0
        _backup_files(dest_path.resolve(), [target for target, _ in plans], backup)
        for target, content in plans:
            _write_text_atomic(target, content)
        print(f"[✓] Распаковано файлов: {len(plans)} в {dest_path}")
        return 0
    except (OSError, ValueError) as exc:
        print(f"[!] Распаковка остановлена: {exc}")
        return 1


def unpack_code(
    dump_path: Path | str,
    dest_path: Path | str = ".",
    *,
    dry_run: bool = False,
    backup: bool = True,
) -> int:
    """Распаковывает legacy dump, AI snapshot или применяет AI changeset."""
    dump_path = Path(dump_path)
    dest_path = Path(dest_path)
    print(f"[*] Распаковка: {dump_path} -> {dest_path}")
    if not dump_path.is_file():
        print(f"[!] Файл не найден: {dump_path}")
        return 1
    try:
        with dump_path.open("r", encoding="utf-8", newline="") as stream:
            text = stream.read()
    except (OSError, UnicodeDecodeError) as exc:
        print(f"[!] Не удалось прочитать дамп как UTF-8: {exc}")
        return 1

    if text.strip() == "NO_CHANGES":
        print("[✓] Изменений нет")
        return 0

    if text.startswith(_AI_FORMAT_SNAPSHOT + "\n"):
        try:
            _base_hash, _separator, entries = _parse_snapshot(text)
        except ValueError as exc:
            print(f"[!] Некорректный AI snapshot: {exc}")
            return 1
        return _restore_snapshot(dest_path, entries, dry_run=dry_run, backup=backup)

    if text.startswith(_AI_FORMAT_CHANGESET + "\n"):
        try:
            base_hash, _separator, changes = _parse_changeset(text)
        except ValueError as exc:
            print(f"[!] Некорректный AI changeset: {exc}")
            return 1
        return _apply_changeset(
            dest_path,
            base_hash,
            changes,
            dump_path=dump_path.resolve(),
            dry_run=dry_run,
            backup=backup,
        )

    # Старые дампы на Windows могли содержать CRLF в служебных разделителях.
    legacy_text = text.replace("\r\n", "\n").replace("\r", "\n")
    return _unpack_legacy(legacy_text, dest_path, dry_run=dry_run, backup=backup)
