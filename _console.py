"""
Консоль pyencase: цветной вывод (shell), запуск процессов с "подслушиванием" их вывода
(run_tee), коды выхода/исключения перезапуска (EXIT_RESTART/RestartRequested).

Модуль (как и _diag/_sysdeps/_uv/_env/_bootstrap - всё, что работает ДО того, как
поднято окружение проекта) написан синтаксисом, понятным уже Python 3.8: без
match, без `X | Y` в выражениях времени выполнения, без скобочных with. Причина -
лончер обязан дожить до понятной диагностики даже на СИСТЕМНОМ python старше того,
что нужен самому pyencase (Debian 11 - 3.9, Ubuntu 20.04 - 3.8): иначе первым, что
увидит человек на свежем клоне, будет SyntaxError на `match` вместо "поставь
python 3.11+ или дай uv скачать его сам". Из зависимостей - только стандартная
библиотека (colorama, если есть, подхватывается необязательно).
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import NamedTuple

for _stream in (sys.stdout, sys.stderr):
    # без консоли (лог в файл, pipe, CI) Windows подставляет вместо UTF-8 текущую
    # ANSI-кодовую страницу (напр. cp1251) - shell.print ниже печатает не только
    # кириллицу, но и рамки из box-drawing символов, которых там нет -
    # UnicodeEncodeError и падение сборки посреди самого первого вывода
    _reconfigure = getattr(_stream, "reconfigure", None)
    if _reconfigure is not None and (getattr(_stream, "encoding", "") or "").lower() != "utf-8":
        _reconfigure(encoding="utf-8", errors="replace")

try:
    import colorama

    colorama.init()
    # без этого ANSI-цвета shell.print ниже на голом cmd.exe (без VT100) печатаются
    # как есть - буквально "\x1b[0;33m" посреди текста, выглядит как будто вывод
    # оборван/сломан. colorama транслирует их в нативные вызовы консоли на Windows,
    # на Linux/современных терминалах это уже no-op (там ANSI и так работает)
except ImportError:
    pass


class shell:
    "строковые терминальные юниты"

    @dataclass
    class palette:
        "палитра цветов терминала"

        # Regular Colors
        Black: str = "\033[0;30m"  # Black
        Red: str = "\033[0;31m"  # Red
        Green: str = "\033[0;32m"  # Green
        Yellow: str = "\033[0;33m"  # Yellow
        Blue: str = "\033[0;34m"  # Blue
        Purple: str = "\033[0;35m"  # Purple
        Cyan: str = "\033[0;36m"  # Cyan
        White: str = "\033[0;37m"  # White
        # Bold
        BBlack: str = "\033[1;30m"  # Black
        BRed: str = "\033[1;31m"  # Red
        BGreen: str = "\033[1;32m"  # Green
        BYellow: str = "\033[1;33m"  # Yellow
        BBlue: str = "\033[1;34m"  # Blue
        BPurple: str = "\033[1;35m"  # Purple
        BCyan: str = "\033[1;36m"  # Cyan
        BWhite: str = "\033[1;37m"  # White
        # Underline
        UBlack: str = "\033[4;30m"  # Black
        URed: str = "\033[4;31m"  # Red
        UGreen: str = "\033[4;32m"  # Green
        UYellow: str = "\033[4;33m"  # Yellow
        UBlue: str = "\033[4;34m"  # Blue
        UPurple: str = "\033[4;35m"  # Purple
        UCyan: str = "\033[4;36m"  # Cyan
        UWhite: str = "\033[4;37m"  # White
        # Background
        On_Black: str = "\033[40m"  # Black
        On_Red: str = "\033[41m"  # Red
        On_Green: str = "\033[42m"  # Green
        On_Yellow: str = "\033[43m"  # Yellow
        On_Blue: str = "\033[44m"  # Blue
        On_Purple: str = "\033[45m"  # Purple
        On_Cyan: str = "\033[46m"  # Cyan
        On_White: str = "\033[47m"  # White
        # High Intensity
        IBlack: str = "\033[0;90m"  # Black
        IRed: str = "\033[0;91m"  # Red
        IGreen: str = "\033[0;92m"  # Green
        IYellow: str = "\033[0;93m"  # Yellow
        IBlue: str = "\033[0;94m"  # Blue
        IPurple: str = "\033[0;95m"  # Purple
        ICyan: str = "\033[0;96m"  # Cyan
        IWhite: str = "\033[0;97m"  # White
        # Bold High Intensity
        BIBlack: str = "\033[1;90m"  # Black
        BIRed: str = "\033[1;91m"  # Red
        BIGreen: str = "\033[1;92m"  # Green
        BIYellow: str = "\033[1;93m"  # Yellow
        BIBlue: str = "\033[1;94m"  # Blue
        BIPurple: str = "\033[1;95m"  # Purple
        BICyan: str = "\033[1;96m"  # Cyan
        BIWhite: str = "\033[1;97m"  # White
        # High Intensity backgrounds
        On_IBlack: str = "\033[0;100m"  # Black
        On_IRed: str = "\033[0;101m"  # Red
        On_IGreen: str = "\033[0;102m"  # Green
        On_IYellow: str = "\033[0;103m"  # Yellow
        On_IBlue: str = "\033[0;104m"  # Blue
        On_IPurple: str = "\033[0;105m"  # Purple
        On_ICyan: str = "\033[0;106m"  # Cyan
        On_IWhite: str = "\033[0;107m"  # White
        NC: str = "\033[0m"  # No Color

    @dataclass
    class fillers:
        "заполнители для терминала"

        caption: str = "\t======\t"
        warning: str = "\t!!!!!!\t"

    _log_file = None
    _log_path: Path | None = None
    _ansi_re = re.compile(r"\033\[[0-9;]*m")

    @staticmethod
    def enable_file_log(path: Path):
        """Начать дублировать весь shell.print ещё и в файл (см. proj_conf_init -
        включается сразу, как только известен корень проекта, до первого же print).
        Цвета (ANSI-коды) в файл не пишем - там от них никакого толку, только мусор"""

        if shell._log_path is not None and shell._log_path == path:
            return
            # лончер (_bootstrap) включает лог раньше, чем proj_conf_init дойдёт до
            # тех же строк - второй раз тот же файл не открываем (иначе двойной заголовок)

        path.parent.mkdir(parents=True, exist_ok=True)
        shell._log_path = path
        shell._log_file = open(path, "a", encoding="utf-8")
        shell._log_file.write(f"\n===== {datetime.now()} =====\n")
        shell._log_file.flush()

    @staticmethod
    def print(text: str, color: str = "", fillers: str = ""):
        "Красивая печать в коммандной строке + дублирование в файл лога, если он включён"
        for sto4ka in str(text).splitlines():
            line = f"{color}{datetime.now()}|{fillers}{sto4ka}{color}{fillers}{shell.palette.NC}"
            print(line, flush=True)
            # flush - иначе в pipe/CI-логе (stdout блочный) наши строки всплывают ПОСЛЕ
            # вывода дочерних процессов (uv, nuitka), запущенных между ними

            if shell._log_file is not None:
                shell._log_file.write(shell._ansi_re.sub("", line) + "\n")
                shell._log_file.flush()
                # flush сразу - сборка может упасть где-то посреди, лог всё равно
                # должен показать, что успело произойти ДО падения

    @staticmethod
    def log_raw(text: str):
        """Дописать в файл лога кусок ЧУЖОГО вывода как есть (без времени и рамок) -
        так в лог попадает вывод uv/nuitka/git, который run_tee показывает на
        экране живьём. Цвета и "\\r"-перерисовки прогресс-баров вычищаем"""

        if shell._log_file is None:
            return

        shell._log_file.write(strip_ansi(text))
        shell._log_file.flush()


######################## ======================== запуск процессов ======================== ########################

EXIT_RESTART = 75
"""код выхода "исправил причину - запусти меня сначала под чистую" (EX_TEMPFAIL из
sysexits.h - реальный процесс с таким кодом больше нигде в pyencase не завершается).
Его понимает только владелец цикла перезапуска (_bootstrap.main) - наружу, в
Makefile/CI, этот код не выходит никогда"""


class RestartRequested(Exception):
    """Поднять там, где причина сбоя ИСПРАВЛЕНА (доустановили пакет, пересинхронизировали
    окружение...), а продолжать текущий процесс бессмысленно - он мог уже
    подхватить старое состояние. Ловится в _cli.run_cli и превращается в
    EXIT_RESTART - дальше владелец цикла перезапускает pyencase с самого начала"""


class TeeResult(NamedTuple):
    "результат run_tee: код возврата и хвост всего, что процесс напечатал"

    returncode: int
    output: str


_TAIL_LIMIT = 200_000
"хвост вывода, который run_tee держит в памяти для разбора ошибок - вывод Nuitka на десятки мегабайт целиком копить незачем"


def strip_ansi(text: str) -> str:
    """убрать из чужого вывода ANSI-коды и следы перерисовки строки ("\\r") - остаётся
    последняя дорисованная версия каждой строки. Нужен и для разбора вывода по
    образцам (см. _diag), и для лога: прогресс-бар uv/git иначе размножается в
    тысячи строк-мусора"""

    text = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", text).replace("\r\n", "\n")

    lines = []
    for line in text.split("\n"):
        segments = [segment for segment in line.split("\r") if segment]
        lines.append(segments[-1] if segments else "")

    return "\n".join(lines)


_URL_CREDENTIALS = re.compile(r"(\b[a-z][a-z0-9+.-]*://)[^/@\s:]+(?::[^/@\s]*)?@", re.IGNORECASE)


def mask_secrets(text: str) -> str:
    """спрятать логин/токен из URL вида https://ТОКЕН@хост/... - git печатает такие
    URL сабмодулей как есть (в .gitmodules проекта токен доступа лежит прямо в
    ссылке), а вывод копируется в лог, багрепорты и чаты"""

    return _URL_CREDENTIALS.sub(r"\1***@", text)


def run_tee(command, *, cwd=None, env=None) -> TeeResult:
    """Запустить процесс, показывая его вывод ЖИВЬЁМ (как обычный run) и одновременно
    копя хвост вывода - чтобы потом по нему поставить диагноз (uv не достучался до
    сети, gcc не найден, git отверг токен...). Голый run(capture_output=True) для
    этого не годится: молчит всё время работы - а uv sync качает PySide6 минутами,
    Nuitka собирает десятки минут, и человек справедливо решит, что всё зависло.

    В настоящем терминале (POSIX) процесс получает pty, а не pipe: тогда он сам
    считает себя "в терминале" и рисует свои живые прогресс-бары (uv, git, Nuitka
    отключают их, когда stdout - pipe). Без терминала (лог в файл, CI) и на
    Windows - обычный pipe, тот же вывод, только без перерисовок.

    stdin процесса - пустой: ничего интерактивного ему спрашивать нельзя
    (git без GIT_TERMINAL_PROMPT=0 иначе мог бы молча повиснуть на запросе пароля).
    FileNotFoundError (нет самого бинарника) не глушим - вызывающий решает сам"""

    if os.name == "posix" and sys.stdout.isatty() and hasattr(sys.stdout, "buffer"):
        return _run_tee_pty(command, cwd, env)

    return _run_tee_pipe(command, cwd, env)


def _keep_tail(buffer: bytearray, chunk: bytes):
    buffer += chunk
    if len(buffer) > _TAIL_LIMIT * 2:
        del buffer[:-_TAIL_LIMIT]


def _finish_tee(process, buffer: bytearray) -> TeeResult:
    return TeeResult(process.wait(), bytes(buffer[-_TAIL_LIMIT:]).decode("utf-8", errors="replace"))


def _run_tee_pipe(command, cwd, env) -> TeeResult:
    process = subprocess.Popen(
        command,
        cwd=cwd,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    buffer = bytearray()

    try:
        assert process.stdout is not None  # stdout=PIPE выше
        for raw in iter(process.stdout.readline, b""):
            text = mask_secrets(raw.decode("utf-8", errors="replace"))
            _keep_tail(buffer, text.encode("utf-8"))
            sys.stdout.write(text)
            sys.stdout.flush()
            shell.log_raw(text)
    except KeyboardInterrupt:
        process.terminate()
        raise

    return _finish_tee(process, buffer)


def _run_tee_pty(command, cwd, env) -> TeeResult:
    import fcntl
    import pty
    import select
    import struct
    import termios

    master, slave = pty.openpty()
    columns, rows = shutil.get_terminal_size()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", rows, columns, 0, 0))
    # без размера ребёнок считает терминал 80x24 и ломает свои же прогресс-бары

    try:
        process = subprocess.Popen(
            command,
            cwd=cwd,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=slave,
            stderr=slave,
            close_fds=True,
        )
    finally:
        os.close(slave)

    buffer = bytearray()
    stdout = sys.stdout.buffer

    def pump(chunk: bytes):
        text = mask_secrets(chunk.decode("utf-8", errors="replace"))
        chunk = text.encode("utf-8")
        _keep_tail(buffer, chunk)
        stdout.write(chunk)
        stdout.flush()
        shell.log_raw(text)

    try:
        while True:
            ready, _, _ = select.select([master], [], [], 0.2)

            if ready:
                try:
                    chunk = os.read(master, 65536)
                except OSError:
                    break
                    # Linux отдаёт EIO вместо EOF, когда закрылся последний конец pty
                if not chunk:
                    break
                pump(chunk)

            elif process.poll() is not None:
                # ребёнок завершился, а слейв держит внук-демон (sccache-подобный) -
                # ждать вечного EOF нельзя, вычитываем что осталось и выходим
                while select.select([master], [], [], 0)[0]:
                    try:
                        chunk = os.read(master, 65536)
                    except OSError:
                        break
                    if not chunk:
                        break
                    pump(chunk)
                break
    except KeyboardInterrupt:
        process.terminate()
        raise
    finally:
        os.close(master)

    return _finish_tee(process, buffer)
