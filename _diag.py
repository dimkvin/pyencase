"""
Диагностика: "что не так" (Problem) и общий цикл "исправить -> перезапуститься"
(handle_problem). Работает до окружения проекта, поэтому - как и _console - только
синтаксис, понятный Python 3.8 (см. докстринг _console).

Каждая найденная проблема - это Problem: понятный заголовок, что именно увидели,
что сделать руками, и (если можно) heal - функция, которой pyencase пытается
исправить причину САМ. Удалось - handle_problem отдаёт EXIT_RESTART, и владелец
цикла (см. _bootstrap.main) запускает pyencase заново с самого начала, ровно как
после ручной правки. Не удалось (или это уже была вторая попытка исправить ТО ЖЕ,
и снова не помогло - см. already_tried) - подробный отчёт вместо бесконечного
цикла.
"""

from __future__ import annotations

import os
import re
import tempfile
from dataclasses import dataclass, field, replace
from typing import Callable, List, Optional, Tuple

from ._console import EXIT_RESTART, shell, strip_ansi

STATE_ENV = "PYENCASE_STATE"
"""путь к файлу, где владелец цикла перезапуска (_bootstrap.main) копит ключи уже
испробованных исправлений на ВСЕХ кругах и во всех дочерних процессах (лончер ->
python из .venv). Без него каждый перезапуск пробовал бы одно и то же заново"""

_tried_in_memory: set = set()
"запасной вариант без файла состояния (например pyencase вызвали без лончера, из теста) - в пределах одного процесса"


def new_state_file() -> str:
    "создать пустой файл состояния (владелец цикла зовёт один раз) и вернуть его путь"

    descriptor, path = tempfile.mkstemp(prefix="pyencase-state-", suffix=".txt")
    os.close(descriptor)

    return path


def already_tried(key: str) -> bool:
    """пробовали ли уже это исправление в текущем запуске (на любом круге) - и
    заодно ЗАПОМНИТЬ, что пробуем сейчас: первый вызов с ключом вернёт False и
    запишет его, второй - True. Именно это ловит "лечение не помогает, а мы
    крутимся по кругу" - см. handle_problem"""

    path = os.environ.get(STATE_ENV)

    if not path or not os.path.exists(path):
        if key in _tried_in_memory:
            return True
        _tried_in_memory.add(key)
        return False

    with open(path, "r", encoding="utf-8") as file:
        if key in file.read().split("\n"):
            return True

    with open(path, "a", encoding="utf-8") as file:
        file.write(key + "\n")

    return False


@dataclass
class Problem:
    "найденная проблема - см. докстринг модуля"

    key: str
    "стабильный идентификатор ЛЕЧЕНИЯ (не самой проблемы) - см. already_tried"
    title: str
    "одной строкой: что не так"
    details: str = ""
    "что именно увидели - хвост вывода упавшей команды и т.п."
    hints: List[str] = field(default_factory=list)
    "что сделать руками, если автоисправление невозможно или не помогло"
    heal: Optional[Callable[[], bool]] = None
    """автоисправление: True - причина устранена (нужен перезапуск), False - сделать
    ничего не смогли. Может бросить HealFailed - тогда отчёт берёт подробности
    оттуда (или, если задан follow_up, пробует следующее лечение)"""
    heal_note: str = ""
    "что pyencase собирается сделать САМ - печатается перед автоисправлением"


class HealFailed(Exception):
    """Автоисправление не удалось - и вот почему (details/hints), а если есть
    следующее возможное лечение того же сбоя (например: установка по TLS не
    прошла - пробуем с системными сертификатами) - оно в follow_up"""

    def __init__(self, details: str = "", hints: Optional[List[str]] = None, follow_up: Optional[Problem] = None):
        super().__init__(details)
        self.details = details
        self.hints = hints or []
        self.follow_up = follow_up


def report_problem(problem: Problem):
    "напечатать диагноз: что не так, что увидели, что делать руками"

    shell.print(problem.title, shell.palette.BIRed, shell.fillers.warning)

    if problem.details:
        shell.print("Что увидели:", shell.palette.BIYellow)
        for line in problem.details.strip("\n").splitlines():
            shell.print(f"    {line}", shell.palette.IYellow)

    if problem.hints:
        shell.print("Что сделать:", shell.palette.BIWhite)
        for number, hint in enumerate(problem.hints, 1):
            shell.print(f"  {number}. {hint}", shell.palette.BIWhite)

    log_path = shell._log_path
    if log_path is not None:
        shell.print(f"Полный вывод: {log_path}", shell.palette.Cyan)


def try_heal(problem: Problem) -> Tuple[bool, Problem]:
    """Пройти цепочку автоисправлений проблемы (само лечение, потом его follow_up и
    т.д.). (True, ...) - причина устранена; (False, итоговая_проблема) - нет:
    итоговая проблема уже без heal, готова для report_problem. Одно и то же лечение
    (по ключу) дважды не пробуем - см. already_tried"""

    while True:
        if problem.heal is not None and already_tried(problem.key):
            problem = replace(
                problem,
                title=f"{problem.title} (автоисправление уже пробовали - не помогло)",
                heal=None,
            )

        if problem.heal is None:
            return False, problem

        shell.print(problem.title, shell.palette.Yellow, shell.fillers.caption)
        if problem.heal_note:
            shell.print(problem.heal_note, shell.palette.Yellow)

        try:
            healed = problem.heal()
        except HealFailed as exc:
            if exc.follow_up is not None:
                # следующее лечение наследует диагноз этого сбоя: если оно не сработает
                # или его уже пробовали - в отчёте останется то, что увидели ЗДЕСЬ
                problem = replace(
                    exc.follow_up,
                    details=exc.follow_up.details or exc.details,
                    hints=exc.follow_up.hints or exc.hints,
                )
            else:
                # лечение не сработало: в отчёте и то, что видели ДО него (если
                # это было следующее лечение по цепочке - первопричина сбоя), и
                # что показало оно само; советы обоих без повторов
                problem = Problem(
                    key=problem.key + ":failed",
                    title=problem.title,
                    details="\n".join(part for part in (problem.details, exc.details) if part),
                    hints=problem.hints + [hint for hint in exc.hints if hint not in problem.hints],
                )
            continue

        if healed:
            return True, problem

        problem = replace(problem, heal=None)


def handle_problem(problem: Problem) -> int:
    """Что делать с найденной проблемой: если есть автоисправление и его ещё не
    пробовали - пробуем и просим перезапуск (EXIT_RESTART): владелец цикла начнёт
    pyencase с самого начала; иначе - подробный отчёт и код 1. Возвращает код
    возврата pyencase"""

    healed, problem = try_heal(problem)

    if not healed:
        report_problem(problem)
        return 1

    shell.print(
        "Исправлено - запускаю pyencase заново, с самого начала",
        shell.palette.BIGreen,
        shell.fillers.caption,
    )
    return EXIT_RESTART


def resolve_problem(problem: Problem) -> bool:
    """То же, что handle_problem, но БЕЗ перезапуска - для команд, у которых само
    исправление и есть их работа (upgrade: пересинхронизация окружения - это и есть
    команда, повторять её с начала незачем). True - сделано, False - отчёт напечатан"""

    healed, problem = try_heal(problem)

    if not healed:
        report_problem(problem)

    return healed


######################## ======================== разбор чужого вывода ======================== ########################

_PATTERNS = (
    (
        "ssl",
        r"certificate verify failed|SSL certificate problem|UnknownIssuer|invalid peer certificate|"
        r"self[- ]signed|CERTIFICATE_VERIFY_FAILED|SSLCertVerificationError|unable to get local issuer",
    ),
    (
        "dns",
        r"Could not resolve host|Name or service not known|Temporary failure in name resolution|"
        r"dns error|failed to lookup address|nodename nor servname|getaddrinfo|Errno -[23]\b",
    ),
    ("timeout", r"timed out|timeout|Timeout"),
    ("refused", r"[Cc]onnection refused"),
    (
        "network",
        r"error sending request|[Nn]etwork is unreachable|[Cc]onnection reset|No route to host|"
        r"Could not connect|Failed to connect|error trying to connect|unable to access|"
        r"Unable to connect|Failed to fetch|ConnectError|request or response body error",
    ),
    (
        "auth",
        r"Authentication failed|could not read Username|terminal prompts disabled|"
        r"HTTP status client error \(40[13]|40[13] (?:Unauthorized|Forbidden)|Permission denied \(publickey\)|"
        r"Host key verification failed|Invalid username or password|Access denied",
    ),
    ("permission", r"Permission denied|Operation not permitted|Access is denied|EACCES|os error 13"),
    ("disk", r"No space left on device|not enough space|os error 28|ENOSPC"),
    (
        "oom",
        r"cc1(?:plus)?: out of memory|[Oo]ut of memory|Cannot allocate memory|std::bad_alloc|"
        r"virtual memory exhausted|internal compiler error: Killed|Killed signal|heap space",
    ),
    (
        "build_failed",
        r"Failed to build|failed to build|error: command '.{0,40}' failed|"
        r"Microsoft Visual C\+\+ [\d.]+ or greater is required|gcc: command not found|"
        r"unable to execute '.{0,20}': No such file|fatal error: Python\.h|Python\.h: No such file",
    ),
    (
        "unresolvable",
        r"No solution found when resolving|requirements are unsatisfiable|not found in the cache|"
        r"network was disabled|Because .{0,80} was not found",
    ),
    (
        "no_python",
        r"No interpreter found|No Python .{0,40}found|[Pp]ython .{0,20}is not available|"
        r"Failed to (?:find|discover|download) .{0,30}[Pp]ython|python-downloads",
    ),
    (
        "broken_venv",
        r"not a valid Python environment|failed to (?:canonicalize|query Python)|"
        r"Broken symlink|failed to (?:remove|create) directory|Failed to inspect Python interpreter|"
        r"No such file or directory .{0,40}\.venv|bad interpreter",
    ),
)


def classify(output: str) -> List[str]:
    """Какие известные категории сбоя видны в выводе процесса - по порядку
    объявления в _PATTERNS. Цвета/перерисовки вычищаются сами"""

    text = strip_ansi(output)
    return [tag for tag, pattern in _PATTERNS if re.search(pattern, text)]


def last_lines(output: str, count: int = 12) -> str:
    "последние count непустых строк вывода - для блока 'что увидели'"

    lines = [line.rstrip() for line in strip_ansi(output).splitlines() if line.strip()]
    return "\n".join(lines[-count:])


def network_hints(tags: List[str], *, tool: str = "") -> List[str]:
    """Что сделать руками, когда сбой похож на сетевой (по тегам classify) - общий
    словарь советов для uv/git/скачивания, чтобы не переписывать их в каждой точке"""

    hints = []

    if "ssl" in tags:
        hints.append(
            "Сертификат сервера не принят - обычно это корпоративный прокси, подменяющий TLS, "
            "или самоподписанный сертификат. Добавь корневой сертификат в систему (Debian/Ubuntu: "
            "положить .crt в /usr/local/share/ca-certificates и выполнить sudo update-ca-certificates) "
            "или укажи его файл: export SSL_CERT_FILE=/путь/к/ca.pem"
        )
        if tool == "git":
            hints.append(
                "Только для внутреннего git-сервера с самоподписанным сертификатом (как в Makefile "
                "этого проекта): git -c http.sslVerify=false submodule update --init --recursive "
                "(или make sync) - осознанно отключает проверку, для чужих серверов так не делать"
            )
    if "dns" in tags:
        hints.append("Не находится адрес сервера (DNS): проверь интернет/VPN и что имя хоста написано верно")
    if "timeout" in tags or "refused" in tags or "network" in tags:
        hints.append(
            "Сервер не отвечает: проверь интернет/VPN (для внутренних серверов git.valcom.ru - "
            "корпоративная сеть), прокси (переменные HTTPS_PROXY/HTTP_PROXY) и что порт не закрыт файрволом"
        )
    if "auth" in tags:
        hints.append(
            "Сервер отверг учётные данные: токен доступа в URL (.gitmodules/.git/config) мог устареть "
            "или потерять права - выпусти новый и обнови URL (git submodule sync), либо проверь SSH-ключ"
        )
    if "disk" in tags:
        hints.append("Кончилось место на диске: освободи место (df -h) и повтори")
    if "permission" in tags:
        hints.append(
            "Нет прав на запись: возможно, папка создана другим пользователем (например, раньше "
            "запускали через sudo) - проверь владельца (ls -ld) и исправь: sudo chown -R $USER <папка>"
        )

    return hints
