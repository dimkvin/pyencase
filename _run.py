"""Запуск исходников с обычным stdin/stdout и сохранением хвоста stderr при сбое."""

import os
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from ._bootstrap import READY_ENV
from ._console import EXIT_RESTART, mask_secrets, strip_ansi
from ._diag import STATE_ENV, already_tried


def entrypoint(conf: dict) -> list[str]:
    root = Path(conf["project_dir"])
    src = root / conf.get("src_path", "src")
    explicit = conf.get("run")
    if explicit is not None:
        if not isinstance(explicit, str) or not explicit.strip():
            raise ValueError("tool.pyencase.run: укажи имя модуля или путь к .py")
        if explicit.endswith(".py"):
            script = root / explicit
            if not script.is_file():
                raise ValueError(f"Не найден скрипт: {script}")
            return [str(script)]
        if not all(part.isidentifier() for part in explicit.split(".")):
            raise ValueError(f"Некорректное имя модуля: {explicit}")
        return ["-m", explicit]

    module = (conf.get("modname") or "").replace("-", "_")
    for folder in (src, root):
        if module and ((folder / module / "__main__.py").is_file() or (folder / f"{module}.py").is_file()):
            return ["-m", module]
    for script in (root / "main.py", src / "main.py"):
        if script.is_file():
            return [str(script)]
    raise ValueError('Не найдена точка входа. Укажи run = "my_app" или run = "main.py" в [tool.pyencase].')


def show_error(text: str) -> None:
    """Запустить отдельный просмотрщик. Текст исключения никогда не попадает в команду оболочки."""
    viewer = Path(__file__).with_name("_trace.py")
    python = Path(sys.executable)
    if os.name == "nt" and python.name.lower() == "pythonw.exe":
        python = python.with_name("python.exe")
    prefix = []
    options = {}
    if os.name == "nt":
        options["creationflags"] = subprocess.CREATE_NEW_CONSOLE
    elif sys.platform != "darwin":
        if not (os.getenv("DISPLAY") or os.getenv("WAYLAND_DISPLAY")):
            return
        for name, flag in (("xdg-terminal-exec", ""), ("x-terminal-emulator", "-e"),
                           ("gnome-terminal", "--"), ("konsole", "-e"), ("xterm", "-e")):
            if path := shutil.which(name):
                prefix = [path, flag] if flag else [path]
                break
        else:
            return
    directory = Path(tempfile.mkdtemp(prefix="pyencase-"))
    trace = directory / "trace.txt"
    try:
        trace.write_text(text, encoding="utf-8")
        command = [str(python), "-I", str(viewer), str(trace)]
        if sys.platform == "darwin":
            script = directory / "trace.command"
            script.write_text("#!/bin/sh\nexec " + shlex.join(command) + "\n", encoding="utf-8")
            script.chmod(0o700)
            command = ["open", "-a", "Terminal", str(script)]
        subprocess.Popen([*prefix, *command], **options)
    except OSError:
        shutil.rmtree(directory, ignore_errors=True)
        raise


def run_project(conf: dict, arguments: list[str], *, terminal: bool) -> int:
    root = Path(conf["project_dir"])
    env = os.environ.copy()
    env.pop(STATE_ENV, None)
    env.pop(READY_ENV, None)
    src = root / conf.get("src_path", "src")
    if src.is_dir():
        env["PYTHONPATH"] = os.pathsep.join(filter(None, (str(src), env.get("PYTHONPATH"))))
    if sys.prefix != sys.base_prefix:
        env["VIRTUAL_ENV"] = sys.prefix
    env.setdefault("PYTHONIOENCODING", "utf-8")
    command = [sys.executable, *entrypoint(conf), *arguments]
    tail = bytearray()
    with subprocess.Popen(command, cwd=root, env=env, stderr=subprocess.PIPE) as process:
        assert process.stderr is not None
        try:
            while chunk := process.stderr.read1(8192):
                tail.extend(chunk)
                if len(tail) > 512 * 1024:
                    del tail[:-256 * 1024]
                if sys.stderr is not None:
                    if hasattr(sys.stderr, "buffer"):
                        sys.stderr.buffer.write(chunk)
                    else:
                        sys.stderr.write(chunk.decode("utf-8", errors="replace"))
                    sys.stderr.flush()
            code = process.wait()
        except KeyboardInterrupt:
            process.terminate()
            raise
    if code == EXIT_RESTART:
        already_tried("app-exit-75")
    if code and code not in (130, -2):
        details = strip_ansi(mask_secrets(tail.decode("utf-8", errors="replace")))
        message = f"pyencase run: {conf.get('modname') or root.name} — exit {code}"
        if sys.stderr is not None:
            print(message, file=sys.stderr)
        if terminal and not os.getenv("CI"):
            try:
                show_error(f"{message}\n\n{details}")
            except OSError as exc:
                if sys.stderr is not None:
                    print(f"Не удалось открыть терминал: {exc}", file=sys.stderr)
    return code if code >= 0 else 128 - code
