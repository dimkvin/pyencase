"""Панель pyencase и пошаговый выпуск пакета. Зависимости только для extra tui."""

import asyncio
import os
import subprocess
import sys
import tomllib
from pathlib import Path

import keyring
from rich.markdown import Markdown
from rich.text import Text
from textual.app import App, ComposeResult
from textual.screen import ModalScreen
from textual.theme import Theme
from textual.containers import Horizontal, VerticalScroll
from textual.widgets import Button, Checkbox, Collapsible, Footer, Input, OptionList, Static

from . import __version__, _chime, _uv
from ._bootstrap import READY_ENV
from ._diag import STATE_ENV
from ._packages import inventory
from ._sync_screen import SyncScreen
from ._publish import INDEXES, Release

HOME = {
    "Обзор": ("", "Проверь каталог и настройки. Команды запускаются из этого каталога."),
    "Окружение": ("upgrade --sync-only", "Установить зависимости проекта без обновления версий и подмодулей. "
                   "Посторонние пакеты в .venv могут быть удалены."),
    "Обновление": ("upgrade", "Обновить версии зависимостей в uv.lock и синхронизировать .venv без Git."),
    "Диагностика": ("doctor", "Проверить окружение и системные инструменты. Загрузчик может установить зависимости."),
    "Запуск": ("run", "Подготовить окружение и запустить приложение с обычным вводом и выводом."),
    "Сборка": ("build", "Скомпилировать приложение через Nuitka для этой ОС."),
    "Установщик": ("make", "Собрать приложение и системный пакет для этой ОС."),
    "Portable": ("make_nuitka_onefile", "Подготовить переносимую сборку в каталоге portable."),
    "Публикация": ("publish", "Открыть мастер. Ничего не отправляется автоматически."),
    "Git Sync": ("git-sync", "Сравнить две локальные истории и скопировать серию патчей в новую ветку."),
    "Журнал": ("", "История этой сессии и последние сообщения output/pyencase.log."),
}
STEPS = [
    ("Проект", "Имя определяет, что введут после pip install. Поиск передаёт индексу только имя проекта. "
     "Ответ 404 не гарантирует, что имя свободно."),
    ("Метаданные", "Это сведения из pyproject.toml. Проверь публичные адреса, лицензию и зависимости. "
     "Ниже — локальный предпросмотр README; на сайте вёрстка может отличаться."),
    ("Сборка", "Wheel устанавливается напрямую, sdist содержит исходники. Сборка выполняет код проекта. "
     "При необходимости загрузятся uv, его Python и зависимости. Архивы останутся во временной папке."),
    ("Проверка", "Twine проверяет описание. Просмотри оба архива: поиск по именам файлов не гарантирует "
     "отсутствие секретов. Любое исправление требует повторной сборки."),
    ("Установка", "Установим wheel и зависимости во временное окружение, проверим зависимости, версию "
     "и импорт консольных точек входа. Это выполняет код; окружение не является песочницей."),
    ("Отправка", "TestPyPI и PyPI имеют разные аккаунты и токены. Загруженные файлы нельзя заменить. "
     "При сбое проверь сайт: один из файлов мог уже загрузиться."),
    ("Результат", "Проверка сравнивает SHA-256 обоих файлов с ответом индекса. Обновление индекса может занять время."),
]


def system_store():
    """Не используем plaintext-файлы и произвольные плагины в качестве системного хранилища."""
    backend = keyring.get_keyring()
    if type(backend).__module__ not in {"keyring.backends.Windows", "keyring.backends.macOS",
                                       "keyring.backends.SecretService", "keyring.backends.kwallet"}:
        raise RuntimeError("Нет поддерживаемого системного хранилища. Отключи сохранение и введи токен вручную.")
    return backend


class About(ModalScreen):
    BINDINGS = [("escape", "dismiss", "Закрыть")]
    DEFAULT_CSS = """
    About { align: center middle; }
    About > VerticalScroll {
        width: 36; height: auto; max-height: 100%; padding: 1 2;
        background: #090e20; color: #dfeaff; border: round #65f4e3; align-horizontal: center;
    }
    About Static { width: 100%; text-align: center; }
    About #signature { width: 16; text-align: left; color: #ffdc8a; margin: 1 7; }
    About #sound { height: 1; padding: 0; border: none; width: 100%; }
    """

    def compose(self):
        with VerticalScroll():
            yield Static(f"pyencase {__version__}")
            yield Static(
                "        ▄▄\n"
                "  ▄▄    ██    ▄\n"
                "   ▀██▄ ██ ▄██\n"
                " [#65f4e3]█▄[/]  ██ ████▀\n"
                " [#65f4e3]█▀[/]  ██ ████▄\n"
                "  ▄███▀ ██ ▀██\n"
                "  ▀▀    ██    ▀\n"
                "        ▀", id="signature")
            if self.app.theme == "christmas":
                yield Static("[#ffd67b]★ С Рождеством! ★[/]")
            elif self.app.theme == "new-year":
                yield Static("[#91eaff]❄ С Новым годом! ❄[/]")
            yield Static("© 2026 dimkvin · MIT")
            yield Checkbox("Звук при успехе", self.app.sound, id="sound")
            yield Button("Закрыть · Esc", id="close-about")

    def on_checkbox_changed(self, event: Checkbox.Changed):
        event.stop()
        if event.value == self.app.sound:
            return
        self.app.sound = event.value
        if event.value:
            _chime.play()
        try:
            self.app.sound_file.parent.mkdir(parents=True, exist_ok=True)
            self.app.sound_file.write_text("on" if event.value else "off", encoding="utf-8")
        except OSError:
            self.notify("Звук изменён только для этого сеанса.", severity="warning")

    def on_button_pressed(self, event: Button.Pressed):
        event.stop()
        self.dismiss()


class Panel(App):
    BINDINGS = [
        ("f1", "about", "О программе"),
        ("f2", "home", "Панель"), ("f3", "publish", "Выпуск"), ("f4", "log", "Журнал"),
        ("f6", "change_theme", "Тема"), ("f8", "next", "Далее"), ("f10", "quit", "Выход"),
    ]
    CSS = """
    Screen { background: $background; color: $text; }
    #brand { height: 2; background: $panel; color: $text-primary; padding: 0 2; content-align: left middle; text-style: bold; }
    #body { height: 1fr; }
    #menu { width: 22; padding: 1 0; border: none; background: $surface; }
    #menu:blur > .option-list--option-highlighted { background: $panel; color: $text-accent; }
    #meter { height: 1; background: $panel; color: $text-success; padding-left: 2; }
    Collapsible { padding: 0; background: $surface; border: none; }
    #menu > .option-list--option { padding: 0 1; }
    #menu > .option-list--option-highlighted { background: $primary; color: auto; text-style: bold; }
    #pane { padding: 0 2; }
    #pane:focus {
        padding: 0 2 0 1;
        border-left: heavy $accent;
        background: $surface;
    }
    #pane:focus #title { background: $accent; color: auto; }
    #pane:focus #explain { color: $text; }
    #title { color: $text-accent; text-style: bold; }
    #explain { color: $text-muted; margin: 1 0; }
    #details { color: $text; }
    #index { color: $text-accent; }
    #status { height: auto; max-height: 3; padding: 0 1; background: $panel; color: $text-success; }
    #status.error { color: $text-error; }
    #actions { height: 3; background: $surface; align: right middle; }
    Button { min-width: 10; margin-right: 1; background: $panel; color: $text; }
    #close-about { width: 16; margin: 1 7 0 7; }
    Button:focus, #primary:focus, #index:focus, #load:focus, #remember:focus,
    CollapsibleTitle:focus { background: $accent; color: auto; text-style: bold underline; }
    #primary { background: $primary; color: auto; }
    #primary.danger { background: $error; }
    #primary.danger:focus { background: $error-lighten-1; color: auto; }
    #stars { color: $text-accent; text-align: center; height: 1; }
    Input, Checkbox { width: 100%; }
    #index, #load, #remember, #token, #confirm { height: 1; border: none; margin: 0; padding: 0 1; }
    #token:focus, #confirm:focus {
        background: $panel;
        border-left: heavy $accent;
        padding: 0 1 0 0;
    }
    #phrase { color: $text-accent; }
    Footer { background: $surface; }
    """ + SyncScreen.PANEL_CSS

    def __init__(self, root, publish=False):
        super().__init__()
        self.register_theme(Theme("pyencase", primary="#478cf0", accent="#ffcd55",
                                  background="#090f20", foreground="#e4ecff", surface="#101b32",
                                  panel="#203861", success="#49daca", error="#b43152"))
        self.register_theme(Theme("christmas", primary="#21775f", accent="#ffd67b",
                                  background="#071e1c", foreground="#f2fff9", surface="#0c2927",
                                  panel="#15443b", success="#66f1c0", error="#cc365b"))
        self.register_theme(Theme("new-year", primary="#6754ba", accent="#91eaff",
                                  background="#100e2b", foreground="#f2efff", surface="#181937",
                                  panel="#302656", success="#64eddc", error="#c53565"))
        self.theme_file = Path(os.getenv("XDG_CONFIG_HOME") or Path.home() / ".config") / "pyencase/theme"
        self.sound_file = self.theme_file.with_name("sound")
        try:
            self.sound = self.sound_file.read_text(encoding="utf-8").strip() == "on"
        except (OSError, UnicodeError):
            self.sound = False
        try:
            saved = self.theme_file.read_text(encoding="utf-8").strip()
        except (OSError, UnicodeError):
            saved = ""
        self.theme = saved if saved in self.available_themes else "pyencase"
        self.initial_theme = self.theme
        self.root = root
        self.publishing = publish
        self.step = 0
        self.release = None
        self.index = "TestPyPI"
        self.busy = False
        self.logging_view = False
        self.uploaded = set()
        self.confirmed = set()
        self.history = []
        self.frames = 0
        self.project = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8")).get("project", {})

    def compose(self) -> ComposeResult:
        yield Static(id="brand", markup=False)
        yield Static(id="meter", markup=False)
        with Horizontal(id="body"):
            yield OptionList(id="menu", markup=False)
            with VerticalScroll(id="pane"):
                for name in ("title", "explain", "details", "stars"):
                    yield Static(id=name, markup=False)
                for i in range(2):
                    with Collapsible(title="Архив", id=f"file{i}"):
                        yield Static(id=f"members{i}", markup=False)
                yield Button(id="index")
                yield Input(placeholder="API-токен • pypi-…", password=True, id="token")
                yield Checkbox("Сохранить в системном хранилище", id="remember")
                yield Button("Загрузить сохранённый токен", id="load")
                yield Static(id="phrase", markup=False)
                yield Input(placeholder="Введи строку подтверждения", id="confirm")
                yield Static(id="preview", markup=False)
        yield Static(id="status", markup=False)
        with Horizontal(id="actions"):
            yield Button("← Назад", id="back")
            yield Button(id="secondary")
            yield Button(id="primary")
            yield Button("Далее →", id="next")
        yield Footer(show_command_palette=False)

    def on_unmount(self):
        if self.theme != self.initial_theme:
            try:
                self.theme_file.parent.mkdir(parents=True, exist_ok=True)
                self.theme_file.write_text(self.theme + "\n", encoding="utf-8")
            except OSError:
                pass

    def on_mount(self):
        self.show_mode(self.publishing)
        self.watch(self, "theme", self.refresh_brand, init=False)
        self.set_interval(0.13, self.animate_stars)

    def refresh_brand(self):
        name = self.project.get("name", self.root.name)
        symbol = {"christmas": "★ ", "new-year": "❄ "}.get(self.theme, "❯_")
        title = Text(f"{symbol}  pyencase  {__version__}    │    {name}   {self.project.get('version', '')}    │    "
                     + (self.index if self.publishing else "ПРОЕКТ"))
        if self.theme in ("christmas", "new-year"):
            christmas = self.theme == "christmas"
            colors = ("#ffd67b", "#ff8092", "#66f1c0") if christmas else ("#91eaff", "#d2baff", "#ffcb79")
            title.stylize(colors[0], 0, 1)
            if len(title) + 16 <= self.size.width:
                for i, glyph in enumerate("●─★─●─★─●" if christmas else "✧ · ❄ · ✧"):
                    title.append(("   " if not i else "") + glyph, style=colors[i % 3])
        self.screen_stack[0].query_one("#brand", Static).update(title)

    def animate_stars(self):
        if self.frames:
            self.frames -= 1
            frames = ["", "·   ✧     ·    ✦    ·", "✧  ˚  ·    ✦   ˚  ✧", "· ✦  +    ·    + ✦ ·"]
            self.query_one("#stars", Static).update(frames[self.frames % 4])

    def message(self, text, error=False):
        self.query_one("#status", Static).set_class(error, "error").update(str(text))

    def show_mode(self, publish):
        if self.busy:
            return
        if publish and self.release is None:
            try:
                self.release = Release(self.root)
            except (ValueError, TypeError, KeyError) as e:
                self.show_mode(False)
                self.message(f"Нужны статические [project].name и version: {e}", True)
                return
        self.publishing = publish
        menu = self.query_one("#menu", OptionList)
        items = [title for title, _ in STEPS] if publish else list(HOME)
        menu.clear_options().add_options([f"{i:02}  {name}" for i, name in enumerate(items, 1)])
        self.go(0)
        menu.focus()

    def action_about(self):
        if not self.busy and self.screen is self.screen_stack[0]:
            self.push_screen(About())

    def action_home(self):
        self.show_mode(False)

    def action_publish(self):
        self.show_mode(True)

    def action_log(self):
        if not self.busy:
            self.go(self.step, log=not self.logging_view)

    def action_next(self):
        if not self.busy:
            self.go(self.step + 1)

    def metadata(self):
        labels = {"name": "Пакет", "version": "Версия", "requires-python": "Python",
                  "description": "Описание", "license": "Лицензия", "authors": "Авторы",
                  "urls": "Ссылки", "dependencies": "Зависимости", "optional-dependencies": "Дополнения",
                  "classifiers": "Классификаторы", "scripts": "Команды"}
        lines = []
        for key, value in self.project.items():
            if isinstance(value, dict):
                value = [f"{k}: {', '.join(v) if isinstance(v, list) else v}" for k, v in value.items()]
            if isinstance(value, list):
                value = "".join("\n  • " + (", ".join(v.values()) if isinstance(v, dict) else str(v)) for v in value)
            lines.append(f"{labels.get(key, key)}: {value}")
        return "\n".join(lines)

    def on_option_list_option_selected(self, event):
        if not self.busy:
            self.go(event.option_index)

    def clear_credentials(self):
        for field in ("token", "confirm"):
            self.query_one("#" + field, Input).value = ""
        self.query_one("#remember", Checkbox).value = False

    def go(self, step, log=False):
        r = self.release
        count = len(STEPS) if self.publishing else len(HOME)
        self.step = step = max(0, min(step, count - 1))
        self.logging_view = log
        self.clear_credentials()
        self.query_one("#menu", OptionList).highlighted = step
        self.refresh_brand()
        self.query_one("#meter", Static).update("  ".join(
            ("━━━━" if i <= step else "┄┄┄┄") for i in range(count)))
        for i in range(2):
            self.query_one(f"#file{i}").display = False
        self.message("↑↓ и Enter — выбрать раздел   ·   Tab — перейти к кнопкам")
        self.query_one("#pane").scroll_home(animate=False)
        self.query_one("#preview", Static).update("")
        sending = self.publishing and step == 5 and not log
        for widget in ("token", "remember", "load", "phrase", "confirm"):
            self.query_one("#" + widget).display = sending
        self.query_one("#index").display = self.publishing and step in (0, 5) and not log
        self.query_one("#index", Button).label = f"Индекс: {self.index}  ⇄"
        self.query_one("#stars").display = self.publishing and step == 6 and not log
        primary = secondary = details = ""
        if log or (not self.publishing and step == len(HOME) - 1):
            title, explanation = "Журнал", "F4 — открыть или закрыть журнал текущего сеанса."
            lines = self.history + (r.log if r else [])
            path = self.root / "output" / "pyencase.log"
            if path.is_file():
                with path.open("rb") as stream:
                    stream.seek(max(0, path.stat().st_size - 10000))
                    lines = [stream.read().decode(errors="replace"), *lines]
            details = "\n".join(lines) or "Здесь появятся команды и результаты проверок."
        elif not self.publishing:
            title = list(HOME)[step]
            cmd, explanation = HOME[title]
            if cmd:
                details = "git format-patch → git am" if cmd == "git-sync" else f"❯ pyencase {cmd}"
                if cmd == "upgrade --sync-only":
                    details += "\n\n" + inventory(self.root)
                primary = "Открыть" if cmd in ("publish", "git-sync") else "Выполнить"
            else:
                details = (f"{self.root}\n\nPython   {sys.version.split()[0]}\nuv       {_uv.find_uv(self.root) or 'не найден'}"
                           f"\n\n{self.project.get('description', '')}\n\nF3  →  Мастер публикации Python-пакета")
        else:
            title, explanation = STEPS[step]
            if step == 0:
                name = self.project.get("name", self.root.name)
                details = f"{self.root}\n\n{name}  →  {r.name}=={r.version}\n{r.url(self.index)}"
                primary = "Проверить имя"
            elif step == 1:
                details = self.metadata() + "\n\nREADME\n"
                try:
                    self.query_one("#preview", Static).update(Markdown(r.readme()))
                except (ValueError, OSError) as exc:
                    details += str(exc)
            elif step in (2, 3):
                primary = ("Пересобрать" if r.files else "Собрать") if step == 2 else "Twine check"
                if r.files:
                    details = f"{r.directory}\n"
                    for i, f in enumerate(r.files):
                        details += f"\n{f.path.name}  ·  {f.size:,} B\nSHA-256: {f.digest}\n"
                        details += "".join(f"⚠ {w}\n" for w in f.warnings)
                        if step == 3:
                            archive = self.query_one(f"#file{i}", Collapsible)
                            archive.title = f"{'Wheel' if not i else 'Исходники'}  ·  {len(f.members)} файлов"
                            archive.display = True
                            self.query_one(f"#members{i}", Static).update("\n".join(f.members))
                    if step == 2:
                        secondary = "Состав"
                else:
                    details = "Сначала создай wheel и архив исходников на шаге 03."
            elif step == 4:
                primary = "Тест установки"
                details = "✓ Twine check" if r.checked else "Сначала проверь архивы на шаге 04."
                if r.tested:
                    details += "\n✓ Установка, зависимости и импорт точек входа"
            elif step == 5:
                primary = "Отправить" if self.index not in self.uploaded else ""
                details = f"{INDEXES[self.index][1]}\n" + "\n".join(f.path.name for f in r.files)
                if not r.tested:
                    details += "\nСначала пройди шаги 03–05."
                elif self.index in self.uploaded:
                    details += "\nЗагрузка уже выполнена. Дальше — сверка файлов."
                self.query_one("#phrase", Static).update(f"Для отправки введи: {r.confirmation(self.index)}")
            else:
                primary = "Сверить SHA-256"
                details = r.url(self.index)
                if self.index in self.confirmed:
                    index = "--index-url https://test.pypi.org/simple/ " if self.index == "TestPyPI" else ""
                    details += (f"\n\n✓ Оба файла опубликованы. Поздравляю!\n\n"
                                f"uv pip install {index}{r.name}=={r.version}")
                    if index:
                        details += "\nНа TestPyPI могут отсутствовать зависимости."
        self.query_one("#title", Static).update(f"{step+1:02}/{count:02}  {title}")
        self.query_one("#explain", Static).update(explanation)
        self.query_one("#details", Static).update(details)
        for key, label in (("primary", primary), ("secondary", secondary)):
            button = self.query_one("#" + key, Button)
            button.label = label
            button.display = bool(label)
        self.query_one("#primary").set_class(sending, "danger")
        self.query_one("#primary").disabled = bool(self.publishing and (
            (step == 3 and not r.files) or (step == 4 and not r.checked)
            or (sending and not r.tested) or (step == 6 and not r.files)))
        self.query_one("#next").display = step < count - 1 and not log
        self.query_one("#back").display = step > 0 or log

    def run_cli(self, command):
        # Повторный запуск через тот же загрузчик сохраняет интерактивный ввод.
        env = os.environ.copy()
        for key in (READY_ENV, STATE_ENV):
            env.pop(key, None)
        with self.suspend():
            result = subprocess.run([sys.executable, str(Path(__file__).with_name("__main__.py")), *command.split()],
                                    cwd=self.root, env=env)
            if self.sound and result.returncode == 0 and command in {"build", "make", "make_nuitka_onefile"}:
                _chime.play()
            input("\nEnter — вернуться к панели")
        line = f"pyencase {command} → {result.returncode}"
        self.history.append(line)
        if command == "upgrade --sync-only":
            self.go(self.step)
        self.message(line, result.returncode != 0)

    async def on_button_pressed(self, event: Button.Pressed):
        if self.busy:
            return
        action = event.button.id
        if action in ("back", "next", "secondary", "index"):
            if action == "index":
                self.index = "PyPI" if self.index == "TestPyPI" else "TestPyPI"
                self.go(self.step)
            elif self.logging_view:
                self.go(self.step)
            else:
                self.go(self.step + (-1 if action == "back" else 1))
            return
        if not self.publishing:
            cmd = list(HOME.values())[self.step][0]
            if cmd == "git-sync":
                self.push_screen(SyncScreen(self.root))
            elif cmd == "publish":
                self.action_publish()
            elif cmd:
                self.run_cli(cmd)
            return

        self.busy = True
        self.query_one("#body").disabled = self.query_one("#actions").disabled = True
        self.message("Выполняется…  Не закрывай окно.")
        r, step, index = self.release, self.step, self.index
        account = f"pyencase:{index}:{r.name}"
        try:
            if action == "load":
                token = await asyncio.to_thread(lambda: system_store().get_password(account, "__token__"))
                if not token:
                    raise ValueError("Для этого индекса и проекта токен не сохранён.")
                self.query_one("#token", Input).value = token
                self.message("Токен получен из системного хранилища.")
                return
            if step == 0:
                self.message(await asyncio.to_thread(r.lookup, index))
                return
            if step in (2, 3, 4):
                if step == 2:
                    self.confirmed.clear()
                await asyncio.to_thread({2: r.build, 3: r.check, 4: r.test}[step])
                self.go(step)
                self.message({2: "Сборка готова. Открой состав архивов.", 3: "Проверка пройдена.",
                              4: "Пакет установлен и проверен во временном окружении."}[step])
                if self.sound and step == 2:
                    _chime.play()
                return
            if step == 5 and index not in self.uploaded:
                token = self.query_one("#token", Input).value.strip()
                confirmation = self.query_one("#confirm", Input).value
                remember = self.query_one("#remember", Checkbox).value
                self.clear_credentials()
                if remember:
                    store = await asyncio.to_thread(system_store)
                await asyncio.to_thread(r.upload, index, confirmation, token)
                self.uploaded.add(index)
                self.go(6)
                if remember:
                    try:
                        await asyncio.to_thread(store.set_password, account, "__token__", token)
                    except Exception:
                        self.message("Загружено, но токен не сохранён. Сверь SHA-256.", True)
                        return
            if self.step == 6:
                await asyncio.to_thread(r.lookup, index, verify=True)
                self.confirmed.add(index)
                self.go(6)
                self.frames = 12
                self.message("Файлы на сайте совпадают с локальными.")
                if self.sound:
                    _chime.play()
        except Exception as exc:
            self.message("Не удалось прочитать системное хранилище." if action == "load" else str(exc)[-240:], True)
        finally:
            self.query_one("#body").disabled = self.query_one("#actions").disabled = False
            self.busy = False


def launch(root: Path, *, publish=False):
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        print("Нужен интерактивный терминал.", file=sys.stderr)
        return 1
    try:
        Panel(root, publish).run()
    except (OSError, ValueError) as exc:
        print(f"Проверь pyproject.toml в каталоге проекта: {exc}", file=sys.stderr)
        return 1
    return 0
