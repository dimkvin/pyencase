"""
Упаковка/распаковка всего кода проекта в один текстовый файл (pack_code/
unpack_code) - для пересылки целиком, без архиватора.
"""

import os
import re

from pathlib import Path
from datetime import datetime


# === НАСТРОЙКИ ===

# Бинарные расширения, которые точно не нужны в текстовом дампе
BINARY_EXTENSIONS = {
    # Изображения
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".bmp",
    ".svg",
    ".ico",
    ".webp",
    # Шрифты
    ".ttf",
    ".ttc",
    ".otf",
    ".woff",
    ".woff2",
    # Документы (бинарные)
    ".pdf",
    ".docx",
    ".xlsx",
    ".xls",
    ".ods",
    ".odt",
    ".pptx",
    # Прочие бинарники
    ".exe",
    ".dll",
    ".so",
    ".dylib",
    ".pyc",
    ".pyo",
    ".class",
    ".zip",
    ".tar",
    ".gz",
    ".7z",
    ".rar",
    ".drawio",  # хотя это XML, но обычно большой и не нужен
    ".old",  # бэкапы
}

# Папки, которые всегда исключаем (даже если нет в .gitignore)
ALWAYS_EXCLUDE_DIRS = {
    ".git",
    "__pycache__",
    ".venv",
    "venv",
    "env",
    "node_modules",
    ".mypy_cache",
    ".pytest_cache",
    "build",
    "dist",
    ".tox",
    "eggs",
    ".eggs",
}

# Выходной файл
OUTPUT_FILE = "project_dump.txt"

# Маркеры для формата дампа (используются и в pack, и в unpack)
_FILE_SEP = "=" * 80
_FILE_PREFIX = "FILE: "


# === ПАРСЕР .gitignore ===


def load_gitignore(root_path: Path) -> list:
    """Загружает паттерны из .gitignore"""
    patterns = []
    gitignore_path = root_path / ".gitignore"

    if not gitignore_path.exists():
        print(f"[!] .gitignore не найден в {root_path}")
        return patterns

    with open(gitignore_path, "r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            line = line.strip()
            # Пропускаем пустые строки и комментарии
            if not line or line.startswith("#"):
                continue
            patterns.append(line)

    print(f"[+] Загружено {len(patterns)} паттернов из .gitignore")
    return patterns


def is_ignored_by_gitignore(rel_path: Path, patterns: list) -> bool:
    """Проверяет, попадает ли путь под паттерны .gitignore"""

    import fnmatch

    path_str = str(rel_path)

    for pattern in patterns:
        # Убираем ведущий /
        pattern_clean = pattern.lstrip("/")

        # Если паттерн заканчивается на / — это директория
        if pattern_clean.endswith("/"):
            pattern_clean = pattern_clean.rstrip("/")
            # Проверяем, является ли любая часть пути этой директорией
            for part in rel_path.parts:
                if fnmatch.fnmatch(part, pattern_clean):
                    return True
            continue

        # Проверяем полное совпадение пути
        if fnmatch.fnmatch(path_str, pattern_clean):
            return True

        # Проверяем только имя файла
        if fnmatch.fnmatch(rel_path.name, pattern_clean):
            return True

        # Проверяем с ** (рекурсивный матч)
        if "**" in pattern_clean:
            regex = pattern_clean.replace("**/", "(.*/)?").replace("**", ".*")
            regex = regex.replace("*", "[^/]*")
            if re.match(f"^{regex}$", path_str):
                return True

    return False


# === ОСНОВНАЯ ЛОГИКА PACK ===


def is_binary_file(file_path: Path) -> bool:
    """Определяет, является ли файл бинарным (сначала по расширению, потом по содержимому)"""
    # По расширению — быстрая проверка, без чтения диска
    if file_path.suffix.lower() in BINARY_EXTENSIONS:
        return True
    # По содержимому (проверяем первые байты на нулевые)
    try:
        with open(file_path, "rb") as f:
            chunk = f.read(8192)
            if b"\x00" in chunk:
                return True
    except Exception:
        return True
    return False


def collect_files(root_path: Path, gitignore_patterns: list):
    """Собирает все текстовые файлы проекта"""
    files = []
    excluded_count = 0
    binary_count = 0

    for dirpath, dirnames, filenames in os.walk(root_path):
        dir_path = Path(dirpath)
        rel_dir = dir_path.relative_to(root_path)

        # Исключаем директории
        dirnames[:] = [
            d
            for d in dirnames
            if d not in ALWAYS_EXCLUDE_DIRS
            and not is_ignored_by_gitignore(rel_dir / d, gitignore_patterns)
        ]

        for filename in filenames:
            file_path = dir_path / filename
            rel_path = file_path.relative_to(root_path)

            # Пропускаем сам дамп
            if filename == OUTPUT_FILE:
                continue

            # Проверяем gitignore
            if is_ignored_by_gitignore(rel_path, gitignore_patterns):
                excluded_count += 1
                continue

            # Пропускаем бинарники
            if is_binary_file(file_path):
                binary_count += 1
                continue

            files.append((rel_path, file_path))

    print(f"[+] Найдено файлов: {len(files)}")
    print(f"[!] Исключено по .gitignore: {excluded_count}")
    print(f"[!] Пропущено бинарников: {binary_count}")

    return sorted(files, key=lambda x: x[0])


def generate_tree(files: list) -> str:
    """Генерирует красивое дерево из списка файлов"""
    # Строим вложенный словарь
    tree = {}
    for rel_path, _ in files:
        parts = rel_path.parts
        current = tree
        for part in parts:
            if part not in current:
                current[part] = {}
            current = current[part]

    lines = ["."]

    def render(node, prefix=""):
        items = sorted(node.items())
        for i, (name, subtree) in enumerate(items):
            is_last_item = i == len(items) - 1
            connector = "└── " if is_last_item else "├── "
            lines.append(f"{prefix}{connector}{name}")
            if subtree:
                extension = "    " if is_last_item else "│   "
                render(subtree, prefix + extension)

    render(tree)
    return "\n".join(lines)


def pack_code(root_path: Path, output_path: Path):
    """
    Упаковывает весь проект в один текстовый файл (project_dump.txt).
    Формат позволяет однозначно распаковать обратно через unpack_code().
    """
    print(f"[*] Упаковка проекта: {root_path}")

    # Загружаем .gitignore
    gitignore_patterns = load_gitignore(root_path)
    # Исключаем сам выходной файл
    try:
        gitignore_patterns.append(str(output_path.relative_to(root_path)))
    except ValueError:
        pass

    # Собираем файлы
    files = collect_files(root_path, gitignore_patterns)

    if not files:
        print("[!] Не найдено ни одного файла для упаковки")
        return

    # Генерируем tree
    tree_str = generate_tree(files)

    # Пишем дамп
    with open(output_path, "w", encoding="utf-8") as out:
        # Заголовок
        out.write(f"{_FILE_SEP}\n")
        out.write(f"ДАМП ПРОЕКТА: {root_path.name}\n")
        out.write(f"Дата: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
        out.write(f"Всего файлов: {len(files)}\n")
        out.write(f"{_FILE_SEP}\n\n")

        # Дерево
        out.write("=== СТРУКТУРА ПРОЕКТА ===\n")
        out.write(tree_str)
        out.write("\n\n")

        # Разделитель перед содержимым
        out.write(f"{_FILE_SEP}\n")
        out.write("=== СОДЕРЖИМОЕ ФАЙЛОВ ===\n")
        out.write(f"{_FILE_SEP}\n")

        # Содержимое файлов
        for rel_path, abs_path in files:
            out.write(f"\n{_FILE_SEP}\n")
            out.write(f"{_FILE_PREFIX}{rel_path}\n")
            out.write(f"{_FILE_SEP}\n")

            try:
                with open(abs_path, "r", encoding="utf-8", errors="replace") as f:
                    content = f.read()
                out.write(content)
                # Гарантируем что каждый файл заканчивается \n
                # чтобы следующий маркер FILE: был на новой строке
                if not content.endswith("\n"):
                    out.write("\n")
            except Exception as e:
                out.write(f"[ОШИБКА ЧТЕНИЯ: {e}]\n")

    # Размер выходного файла
    size_mb = output_path.stat().st_size / (1024 * 1024)
    print(f"\n[✓] Готово! Файл: {output_path}")
    print(f"[✓] Размер: {size_mb:.2f} MB")
    print(f"[✓] Файлов в дампе: {len(files)}")


# === ОСНОВНАЯ ЛОГИКА UNPACK ===


def unpack_code(dump_path: Path | str, dest_path: Path | str = "."):
    """
    Распаковывает project_dump.txt обратно в структуру папок и файлов.

    dump_path: путь к project_dump.txt
    dest_path: куда распаковывать (по умолчанию — текущая директория)

    Пример:
        unpack_code("project_dump.txt", "/tmp/restored_project")
    """
    dump_path = Path(dump_path)
    dest_path = Path(dest_path)

    print(f"[*] Распаковка: {dump_path} -> {dest_path}")

    if not dump_path.exists():
        print(f"[!] Файл не найден: {dump_path}")
        return

    with open(dump_path, "r", encoding="utf-8") as f:
        content = f.read()

    # Парсим блоки файлов по маркерам
    # Формат блока:
    #   \n========...========\n
    #   FILE: path/to/file\n
    #   ========...========\n
    #   <содержимое файла>
    sep_escaped = re.escape(_FILE_SEP)
    prefix_escaped = re.escape(_FILE_PREFIX)

    pattern = re.compile(
        rf"\n{sep_escaped}\n"  # верхний разделитель
        rf"{prefix_escaped}(.+?)\n"  # FILE: путь
        rf"{sep_escaped}\n"  # нижний разделитель
        rf"(.*?)"  # содержимое (лениво)
        rf"(?=\n{sep_escaped}\n{prefix_escaped}|\Z)",  # до следующего FILE: или конца
        re.DOTALL,
    )

    matches = pattern.findall(content)

    if not matches:
        print("[!] Не найдено ни одного файла в дампе (возможно, неверный формат)")
        return

    dest_path.mkdir(parents=True, exist_ok=True)

    created_files = 0
    created_dirs = set()
    errors = 0

    for rel_path_str, file_content in matches:
        rel_path = Path(rel_path_str.strip())

        # Защита от path traversal (../../etc/passwd)
        if ".." in rel_path.parts:
            print(f"[!] Пропущен подозрительный путь: {rel_path}")
            errors += 1
            continue

        abs_path = dest_path / rel_path

        # Создаём папки (кэшируем чтобы не дергать mkdir каждый раз)
        parent_dir = abs_path.parent
        if parent_dir not in created_dirs:
            parent_dir.mkdir(parents=True, exist_ok=True)
            created_dirs.add(parent_dir)

        # Убираем trailing newline, который pack_code добавлял для выравнивания маркеров
        if file_content.endswith("\n"):
            file_content = file_content[:-1]

        # Пишем файл
        try:
            with open(abs_path, "w", encoding="utf-8") as f:
                f.write(file_content)
            created_files += 1
        except Exception as e:
            print(f"[!] Ошибка записи {rel_path}: {e}")
            errors += 1

    print(f"\n[✓] Распаковано {created_files} файлов в {dest_path}")
    if errors:
        print(f"[!] Ошибок: {errors}")
