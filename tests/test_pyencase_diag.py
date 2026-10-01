"""
_diag.py, _sysdeps.py, _console.py - цикл "исправить -> перезапуститься",
диагностика по выводу чужих процессов и предложение поставить системные пакеты.
"""

import os
import pty
import sys
import time

import pytest

from pyencase import _console, _diag, _sysdeps
from pyencase._console import EXIT_RESTART
from pyencase._diag import HealFailed, Problem


@pytest.fixture(autouse=True)
def fresh_ledger(monkeypatch, tmp_path):
    "у каждого теста своя память 'что уже пробовали' - иначе ключи одного теста ломают другой"

    monkeypatch.delenv(_diag.STATE_ENV, raising=False)
    monkeypatch.setattr(_diag, "_tried_in_memory", set())


######################## ======================== "уже пробовали" ======================== ########################


def test_already_tried_remembers_a_key_in_memory():
    assert _diag.already_tried("fix-a") is False
    assert _diag.already_tried("fix-a") is True
    assert _diag.already_tried("fix-b") is False


def test_already_tried_is_shared_through_the_state_file(monkeypatch):
    "лончер и его дети (другие процессы) делят один файл - иначе каждый круг пробовал бы одно и то же"

    path = _diag.new_state_file()
    monkeypatch.setenv(_diag.STATE_ENV, path)

    assert _diag.already_tried("fix-a") is False
    monkeypatch.setattr(_diag, "_tried_in_memory", set())  # 'другой процесс': своей памяти нет
    assert _diag.already_tried("fix-a") is True


######################## ======================== цепочка лечений ======================== ########################


def test_a_successful_heal_asks_for_a_restart():
    problem = Problem(key="ok", title="сломано", heal=lambda: True)

    assert _diag.handle_problem(problem) == EXIT_RESTART


def test_a_problem_without_a_heal_is_reported_with_code_1(capsys):
    problem = Problem(key="none", title="нечем лечить", details="деталь", hints=["сделай так"])

    assert _diag.handle_problem(problem) == 1

    out = capsys.readouterr().out
    assert "нечем лечить" in out and "деталь" in out and "сделай так" in out


def test_a_failed_heal_is_reported_with_its_own_reason(capsys):
    def heal():
        raise HealFailed("причина сбоя", ["подсказка лечения"])

    assert _diag.handle_problem(Problem(key="f", title="сломано", hints=["общий совет"], heal=heal)) == 1

    out = capsys.readouterr().out
    assert "причина сбоя" in out and "подсказка лечения" in out and "общий совет" in out


def test_follow_up_heal_runs_after_the_first_one_fails():
    calls = []

    def second():
        calls.append("second")
        return True

    def first():
        calls.append("first")
        raise HealFailed("нет", follow_up=Problem(key="second", title="запасной путь", heal=second))

    assert _diag.handle_problem(Problem(key="first", title="основной", heal=first)) == EXIT_RESTART
    assert calls == ["first", "second"]


def test_the_same_heal_is_never_tried_twice(capsys):
    "лечение не помогло, процесс перезапустили, проблема та же - второй раз то же самое не пробуем, а объясняем"

    calls = []
    problem = Problem(key="loop", title="одна и та же беда", hints=["руками"], heal=lambda: calls.append(1) or True)

    assert _diag.handle_problem(problem) == EXIT_RESTART
    assert _diag.handle_problem(problem) == 1
    assert calls == [1]
    assert "уже пробовали" in capsys.readouterr().out


def test_resolve_problem_heals_without_a_restart():
    "для upgrade: сама пересинхронизация и есть работа команды - перезапускать её с начала незачем"

    assert _diag.resolve_problem(Problem(key="r", title="t", heal=lambda: True)) is True
    assert _diag.resolve_problem(Problem(key="r2", title="t")) is False


######################## ======================== разбор вывода ======================== ########################


@pytest.mark.parametrize(
    "output, expected",
    [
        ("fatal: unable to access 'x': SSL certificate problem: self-signed certificate", "ssl"),
        ("error: invalid peer certificate: UnknownIssuer", "ssl"),
        ("fatal: Could not resolve host: git.example.ru", "dns"),
        ("dns error: failed to lookup address information", "dns"),
        ("Connection timed out after 10002 milliseconds", "timeout"),
        ("Connection refused (os error 111)", "refused"),
        ("remote: HTTP Basic: Access denied\nfatal: Authentication failed for 'https://x'", "auth"),
        ("git@host: Permission denied (publickey).", "auth"),
        ("OSError: [Errno 28] No space left on device", "disk"),
        ("cc1plus: out of memory allocating 65536 bytes", "oom"),
        ("Permission denied: '/proj/.venv/lib'", "permission"),
        ("fatal error: Python.h: No such file or directory", "build_failed"),
        ("error: No interpreter found for Python >=3.11", "no_python"),
        ("error: `/p/.venv` is not a valid Python environment", "broken_venv"),
        ("Because requests was not found in the cache", "unresolvable"),
    ],
)
def test_classify_recognises_known_failures(output, expected):
    assert expected in _diag.classify(output)


def test_classify_ignores_colours_and_progress_redraws():
    assert _diag.classify("\x1b[1;31mfatal:\x1b[0m Could not resolve host: x") == ["dns"]
    assert _diag.classify("all fine, nothing to see") == []


def test_last_lines_keeps_the_tail_without_blank_lines():
    output = "\n".join(f"line {number}" for number in range(30)) + "\n\n\n"

    assert _diag.last_lines(output, 3) == "line 27\nline 28\nline 29"


def test_network_hints_tell_what_to_do_for_each_class():
    text = "\n".join(_diag.network_hints(["ssl", "dns", "auth", "disk"], tool="git"))

    for expected in ("update-ca-certificates", "sslVerify=false", "DNS", "токен", "df -h"):
        assert expected in text


def test_git_ssl_hint_is_git_only():
    assert "sslVerify" not in "\n".join(_diag.network_hints(["ssl"], tool="uv"))


######################## ======================== консоль ======================== ########################


def test_secrets_in_urls_are_masked():
    assert (
        _console.mask_secrets("clone https://5bcd0818@git.example.ru:3000/x.git ok")
        == "clone https://***@git.example.ru:3000/x.git ok"
    )
    assert _console.mask_secrets("https://user:pa55@host/x") == "https://***@host/x"
    assert _console.mask_secrets("https://host/x@y") == "https://host/x@y", "@ в пути - не учётные данные"


def test_strip_ansi_leaves_only_the_last_redraw_of_a_line():
    assert _console.strip_ansi("\x1b[2K\rDownloading 10%\rDownloading 100%\r\nDone\n") == "Downloading 100%\nDone\n"


def test_run_tee_returns_code_and_output_and_masks_secrets(capsys):
    program = "import sys; print('https://TOPSECRET@h/x'); print('ошибка', file=sys.stderr); sys.exit(3)"

    result = _console.run_tee([sys.executable, "-c", program])

    assert result.returncode == 3
    assert "ошибка" in result.output and "https://***@h/x" in result.output
    assert "TOPSECRET" not in result.output and "TOPSECRET" not in capsys.readouterr().out


@pytest.mark.skipif(sys.platform == "win32", reason="pty - только POSIX")
def test_run_tee_in_a_terminal_gives_the_child_a_tty_and_does_not_wait_for_lingering_grandchildren(monkeypatch):
    """в настоящем терминале ребёнок получает pty (иначе uv/git/Nuitka прячут живые прогресс-бары и
    выглядят зависшими). А внук-демон, унаследовавший конец pty и переживший ребёнка (sccache-подобный
    фоновый сервер), не должен подвешивать нас до своей смерти - ждать вечного EOF нельзя"""

    master, slave = pty.openpty()
    monkeypatch.setattr(sys, "stdout", open(slave, "w", buffering=1))
    program = "import subprocess, sys; subprocess.Popen(['sleep', '3']); print('isatty', sys.stdout.isatty())"

    started = time.monotonic()
    result = _console.run_tee([sys.executable, "-c", program])
    elapsed = time.monotonic() - started

    os.close(master)
    assert "isatty True" in result.output
    assert result.returncode == 0
    assert elapsed < 2.5, "дождались внука вместо того, чтобы вернуться, когда завершился сам ребёнок"


def test_run_tee_does_not_hang_on_a_child_that_asks_for_input():
    "stdin ребёнка пуст: git/uv не должны молча висеть на вопросе, которого никто не увидит"

    result = _console.run_tee([sys.executable, "-c", "import sys; sys.exit(0 if sys.stdin.read() == '' else 1)"])

    assert result.returncode == 0


######################## ======================== системные пакеты ======================== ########################


@pytest.mark.parametrize(
    "release, binaries, expected",
    [
        ({"ID": "debian"}, ["apt-get"], "apt"),
        ({"ID": "linuxmint", "ID_LIKE": "ubuntu debian"}, ["apt-get"], "apt"),
        ({"ID": "fedora"}, ["dnf"], "dnf"),
        ({"ID": "arch"}, ["pacman"], "pacman"),
        ({"ID": "opensuse-leap", "ID_LIKE": "suse opensuse"}, ["zypper"], "zypper"),
        ({"ID": "mystery-os"}, ["pacman"], "pacman"),
        ({"ID": "mystery-os"}, [], None),
    ],
)
def test_package_manager_by_os_release_then_by_what_is_installed(monkeypatch, release, binaries, expected):
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(_sysdeps, "read_os_release", lambda: release)
    monkeypatch.setattr(_sysdeps.shutil, "which", lambda name: "/usr/bin/" + name if name in binaries else None)

    assert _sysdeps.package_manager() == expected


def test_logical_names_map_to_distro_package_names():
    assert _sysdeps.packages_for(["compiler", "patchelf", "python-headers"], "apt") == [
        "build-essential",
        "patchelf",
        "python3-dev",
    ]
    assert _sysdeps.packages_for(["compiler", "patchelf"], "dnf") == ["gcc", "gcc-c++", "make", "patchelf"]
    assert _sysdeps.packages_for(["python-headers"], "pacman") == [], (
        "в Arch заголовки идут вместе с python - отдельного пакета нет"
    )
    assert _sysdeps.packages_for(["compiler", "compiler"], "apt") == ["build-essential"]


def test_install_command_uses_sudo_only_when_needed(monkeypatch):
    monkeypatch.setattr(_sysdeps.shutil, "which", lambda name: "/usr/bin/sudo")

    monkeypatch.setattr(_sysdeps.os, "geteuid", lambda: 1000, raising=False)
    assert _sysdeps.install_command("apt", ["patchelf"]) == ["sudo", "apt-get", "install", "-y", "patchelf"]

    monkeypatch.setattr(_sysdeps.os, "geteuid", lambda: 0, raising=False)
    assert _sysdeps.install_command("apt", ["patchelf"]) == ["apt-get", "install", "-y", "patchelf"]


@pytest.fixture
def apt_machine(monkeypatch):
    monkeypatch.setattr(_sysdeps, "package_manager", lambda: "apt")
    monkeypatch.setattr(_sysdeps.os, "geteuid", lambda: 0, raising=False)


def test_offer_install_without_a_terminal_never_installs_and_gives_the_command(apt_machine, monkeypatch):
    ran = []
    monkeypatch.setattr(_sysdeps, "is_interactive", lambda: False)
    monkeypatch.setattr(_sysdeps, "run_tee", lambda *args, **kwargs: ran.append(args))

    with pytest.raises(HealFailed) as caught:
        _sysdeps.offer_install(["patchelf"])

    assert not ran, "без терминала спросить некого - sudo и пакеты ОС молча не трогаем"
    assert "apt-get install -y patchelf" in "\n".join(caught.value.hints)


def test_offer_install_declined_by_the_user_installs_nothing(apt_machine, monkeypatch):
    ran = []
    monkeypatch.setattr(_sysdeps, "is_interactive", lambda: True)
    monkeypatch.setattr("builtins.input", lambda prompt="": "n")
    monkeypatch.setattr(_sysdeps, "run_tee", lambda *args, **kwargs: ran.append(args))

    with pytest.raises(HealFailed, match="отклонена"):
        _sysdeps.offer_install(["patchelf"])

    assert not ran


def test_offer_install_confirmed_runs_the_exact_shown_command(apt_machine, monkeypatch):
    commands = []

    class Done:
        returncode = 0
        output = ""

    monkeypatch.setattr(_sysdeps, "is_interactive", lambda: True)
    monkeypatch.setattr("builtins.input", lambda prompt="": "y")
    monkeypatch.setattr(_sysdeps, "run_tee", lambda command, **kwargs: commands.append(command) or Done)

    assert _sysdeps.offer_install(["compiler", "patchelf"]) is True
    assert commands == [["apt-get", "install", "-y", "build-essential", "patchelf"]]


def test_offer_install_refreshes_a_stale_apt_index_and_retries(apt_machine, monkeypatch):
    commands = []

    class Result:
        def __init__(self, returncode, output=""):
            self.returncode, self.output = returncode, output

    answers = iter([Result(100, "E: Unable to locate package patchelf"), Result(0), Result(0)])
    monkeypatch.setattr(_sysdeps, "is_interactive", lambda: True)
    monkeypatch.setattr("builtins.input", lambda prompt="": "y")
    monkeypatch.setattr(_sysdeps, "run_tee", lambda command, **kwargs: commands.append(command[1]) or next(answers))

    assert _sysdeps.offer_install(["patchelf"]) is True
    assert commands == ["install", "update", "install"]


def test_offer_install_for_an_unknown_distro_explains_what_to_install(monkeypatch):
    monkeypatch.setattr(_sysdeps, "package_manager", lambda: None)

    with pytest.raises(HealFailed, match="автоматически нечем"):
        _sysdeps.offer_install(["patchelf"])
