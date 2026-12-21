"""Two local histories and a disposable git-am preview."""
import asyncio
import tomllib
from pathlib import Path

from rich.text import Text
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, Input, OptionList, Static
from textual.widgets.option_list import Option

from ._git_sync import LinkMismatch, Preview, branches, history, rename


class BranchPicker(ModalScreen):
    BINDINGS = [("escape", "cancel", "Назад")]

    def __init__(self, path, choices, current):
        super().__init__()
        self.path = path
        self.choices = choices
        self.current = current
        self.matches = []

    def compose(self):
        with Vertical(id="picker"):
            yield Static(f"Ветки · {self.path}", markup=False)
            yield Input(placeholder="Поиск по части имени…", id="filter")
            yield OptionList(id="choices", markup=False)
            yield Button("Отмена (Esc)", id="cancel")

    def on_mount(self):
        self.filter_choices("")
        self.query_one(Input).focus()

    def filter_choices(self, value):
        self.matches = [(ref, label) for ref, label in self.choices if value.casefold() in ref.casefold()]
        options = self.query_one(OptionList)
        options.clear_options()
        if self.matches:
            options.add_options([label for _, label in self.matches])
            options.highlighted = next((i for i, (ref, _) in enumerate(self.matches)
                                        if ref == self.current), 0)
        else:
            options.add_option(Option("Нет совпадений", disabled=True))

    def on_input_changed(self, event):
        self.filter_choices(event.value)

    def on_key(self, event):
        if isinstance(self.focused, Input) and event.key in ("up", "down"):
            event.stop()
            options = self.query_one(OptionList)
            if event.key == "up":
                options.action_cursor_up()
            else:
                options.action_cursor_down()

    def on_input_submitted(self):
        index = self.query_one(OptionList).highlighted
        if self.matches and index is not None:
            self.dismiss(self.matches[index][0])

    def on_option_list_option_selected(self, event):
        self.dismiss(self.matches[event.option_index][0])

    def action_cancel(self):
        self.dismiss(None)

    def on_button_pressed(self, event):
        event.stop()
        self.action_cancel()


class Destination(OptionList):
    # Reserve room above the tip without moving the rows as the mouse travels.
    SKY = 2

    def on_mouse_move(self, event):
        row = event.style.meta.get("option")
        self.screen.follow(row - self.SKY if row is not None and row >= self.SKY else None)

    def on_leave(self):
        self.screen.follow(None)

    def on_blur(self):
        self.screen.follow(None)


class SyncScreen(ModalScreen):
    BINDINGS = [("escape", "close", "Назад"), ("f6", "app.change_theme", "Тема")]
    PANEL_CSS = """
    BranchPicker { align: center middle; background: $background 65%; }
    BranchPicker #picker { width: 90%; max-width: 100; height: 85%; border: round $accent;
                           background: $surface; padding: 0 1; }
    BranchPicker Static { height: 1; color: $text-accent; }
    BranchPicker OptionList { height: 1fr; }
    BranchPicker Button { height: 1; border: none; }
    SyncScreen { background: $background; color: $text; }
    SyncScreen Horizontal { height: auto; }
    SyncScreen #graphs { height: 1fr; }
    SyncScreen Vertical { width: 1fr; }
    SyncScreen Input, SyncScreen Button {
        height: 1; border: none; padding: 0 1; margin: 0 1 0 0;
        background: $panel; color: $text;
    }
    SyncScreen Input, SyncScreen Input:focus { width: 1fr; border: none; height: 1; }
    SyncScreen Button { min-width: 6; }
    SyncScreen Button:focus, SyncScreen Input:focus { background: $accent; color: auto; border: none; }
    SyncScreen OptionList { height: 1fr; background: $surface; border: solid $panel; }
    SyncScreen OptionList:focus, SyncScreen VerticalScroll:focus { border: solid $accent; }
    SyncScreen #report { height: 6; border: solid $panel; }
    SyncScreen #heading, SyncScreen #train { color: $text-primary; height: 1; }
    SyncScreen #apply { background: $primary; color: auto; }
    SyncScreen #apply:focus { background: $accent; }
    """

    def __init__(self, root):
        super().__init__()
        self.root = root
        self.preview = None
        self.loaded = None
        self.pending = None
        self.busy = False
        self.hover = None
        self.offer_bridge = False

    def compose(self):
        yield Static(" Git Sync · Enter: границы слева, база справа · F6: тема · Esc: назад", id="heading")
        with Horizontal(id="graphs"):
            for side, label in (("src", "Откуда"), ("dst", "Куда")):
                with Vertical():
                    yield Static(f" {label}  ·  каталог и ветка / хеш")
                    yield Input(str(self.root), id=side)
                    with Horizontal():
                        yield Input("HEAD", id=side+"ref")
                        yield Button("Ветки ▾", id="pick-"+side+"ref")
                    yield (Destination if side == "dst" else OptionList)(id=side+"log", markup=False)
        yield Static(" ≈ одинаковый патч   ● выбранный коммит   ◆ merge", id="train", markup=False)
        with Horizontal():
            yield Input("sync/import", id="branch", tooltip="Новая ветка")
            yield Input(placeholder="Профиль почты (необязательно)", id="profile")
            yield Button("Графы", id="read")
            yield Button("Проба", id="try")
            yield Button("Создать ветку", id="apply", disabled=True)
        with VerticalScroll(id="report"):
            yield Static("Укажи доверенные локальные репозитории и нажми «Графы». "
                         "Проба применяет патчи во временном клоне.", id="result", markup=False)
        yield Static(" Ветки справа · отдельно от переноса · второе нажатие подтверждает")
        with Horizontal():
            yield Input(placeholder="Ветка A", id="old")
            yield Button("A ▾", id="pick-old")
            yield Input(placeholder="Ветка Б", id="new")
            yield Button("Б ▾", id="pick-new")
            yield Button("A → Б", id="move")
            yield Button("A ⇄ Б", id="swap")
            yield Button("Назад", id="leave")

    def value(self, key):
        return self.query_one("#"+key, Input).value.strip()

    def paths(self):
        return tuple(Path(self.value(key)).expanduser().resolve() for key in ("src", "dst"))

    def fields(self):
        return (*self.paths(), self.value("srcref"), self.value("dstref"))

    def report(self, message):
        self.query_one("#result", Static).update(message)
        self.query_one("#report").scroll_home(animate=False)

    def invalidate(self):
        self.pending = None
        if self.offer_bridge:
            self.offer_bridge = False
            self.query_one("#try", Button).label = "Проба"
        if self.preview:
            self.preview.close()
            self.preview = None
            self.query_one("#apply").disabled = True

    def action_close(self):
        if not self.busy:
            self.invalidate()
            self.dismiss()

    def on_input_changed(self, event):
        self.invalidate()
        if self.loaded and self.fields() != self.loaded:
            self.loaded = None
            for graph in self.query(OptionList):
                graph.clear_options()
            self.query_one("#train", Static).update(" Обнови графы")

    def follow(self, index):
        if self.busy or not self.loaded or self.hover == index:
            return
        previous, self.hover = self.hover, index
        self.draw({self.base if i is None else i for i in (previous, index)})

    def on_option_list_option_highlighted(self, event):
        if event.option_list.id == "dstlog" and event.option_list.has_focus:
            self.follow(event.option_index - Destination.SKY)

    def draw(self, update=None):
        lo, hi = sorted((self.start, self.end))
        count = hi-lo+1
        cursor = self.base if self.hover is None else self.hover
        for side, rows, other in (("src", self.left, self.right), ("dst", self.right, self.left)):
            if update and side == "src":
                continue
            graph = self.query_one("#"+side+"log", OptionList)
            patches = {r.patch for r in other if r.patch}
            offset = Destination.SKY if side == "dst" else 0
            for i in range(-offset, len(rows)):
                if update and not any(anchor-count <= i <= anchor for anchor in update):
                    continue
                distance = cursor - i
                balloon = side == "dst" and 0 < distance <= count
                node = "●" if cursor == self.base else "○"
                if i < 0:
                    sky = f"  {node}" if balloon else " "
                    if balloon and i == -offset and count > distance:
                        sky += f" ↑ ещё {count-distance}"
                    if i + offset >= graph.option_count:
                        graph.add_option(Option(sky, disabled=True))
                    else:
                        graph.replace_option_prompt_at_index(i+offset, sky)
                    continue
                c = rows[i]
                selected = lo <= i <= hi if side == "src" else i == self.base
                mark = "◆" if c.merge else "●" if selected else "│"
                floating = side == "dst" and i == cursor
                if floating:
                    mark = "●─╯" if selected else "◇┄╯"
                elif side == "dst":
                    mark += " " + (node if balloon else " ")
                twin = c.patch in patches
                label = Text(f"{mark} {'≈' if twin else ' '} {c.oid[:8]} {c.title}",
                             style="bold underline" if floating else "bold" if selected else "italic" if twin else "",
                             no_wrap=True, overflow="ellipsis")
                label.truncate(max(18, graph.content_size.width - 4), overflow="ellipsis")
                if i+offset < graph.option_count:
                    graph.replace_option_prompt_at_index(i+offset, label)
                else:
                    graph.add_option(label)
        hint = "Enter / клик — закрепить" if cursor != self.base else "база закреплена"
        self.query_one("#train", Static).update(
            f" {self.left[hi].oid[:8]}…{self.left[lo].oid[:8]} ({count})"
            f" → {self.right[cursor].oid[:8]} · {hint}")

    def on_option_list_option_selected(self, event):
        if self.busy or not self.loaded:
            return
        self.invalidate()
        i = event.option_index
        if event.option_list.id == "srclog":
            if not self.picking:
                self.start = i
            self.end = i
            self.picking = not self.picking
        else:
            i -= Destination.SKY
            self.base = i
        self.hover = None
        self.draw()
        row, other = ((self.left[i], self.right) if event.option_list.id == "srclog"
                      else (self.right[i], self.left))
        twins = [c.oid[:10] for c in other if c.patch and c.patch == row.patch]
        hint = "Выбери конец диапазона или оставь один коммит." if self.picking else "Выбери базу и нажми «Проба»."
        self.report(f"{row.oid[:10]} {row.title}\n≈ {', '.join(twins) or '—'} · {hint}")

    def emails(self):
        key = self.value("profile")
        if not key:
            return {}
        path = Path.home() / ".config/pyencase/emails.toml"
        data = tomllib.loads(path.read_text(encoding="utf-8")).get(key)
        if not isinstance(data, dict) or not all(isinstance(v, str) for v in data.values()):
            raise ValueError(f"В {path} нет подходящего профиля {key}.")
        return data

    async def on_button_pressed(self, event):
        event.stop()
        key = event.button.id
        if self.busy:
            return
        if key == "leave":
            self.action_close()
            return
        if key.startswith("pick-"):
            field = key.removeprefix("pick-")
            entry = self.query_one("#"+field, Input)
            repo = self.paths()[0 if field == "srcref" else 1]
            self.pending = None
            try:
                choices = await asyncio.to_thread(branches, repo, local_only=field in ("old", "new"))
            except (OSError, ValueError) as exc:
                self.report(f"Не удалось прочитать ветки: {exc}")
                return
            if not choices:
                self.report("В этом репозитории пока нет веток.")
                return

            def choose(ref):
                if ref:
                    entry.value = ref
                    entry.cursor_position = len(ref)
            self.app.push_screen(BranchPicker(repo, choices, entry.value), choose)
            return
        self.busy = True
        self.disabled = True
        try:
            src, dst, left, right = self.fields()
            pending = self.pending
            align = self.offer_bridge
            if key != "apply":
                self.invalidate()
            if key == "read":
                self.report("Сопоставляю патчи…")
                rows = await asyncio.gather(asyncio.to_thread(history, src, left),
                                            asyncio.to_thread(history, dst, right, compare_in=src))
                self.left, self.right = rows
                self.loaded = self.fields()
                self.start = self.end = self.base = 0
                self.hover = None
                self.picking = False
                for graph in self.query(OptionList):
                    graph.clear_options()
                self.draw()
                self.report("≈ — похожие изменения, состояние файлов может отличаться. ◆ — слияние. "
                            "Выбери границы слева, наведи мышь на базу справа и закрепи кликом.")
            elif key == "try":
                if self.loaded != self.fields():
                    raise ValueError("Сначала загрузи графы.")
                lo, hi = sorted((self.start, self.end))
                self.report("Применяю патчи во временном клоне…")
                self.preview = await asyncio.to_thread(
                    Preview, src, dst, self.left[lo:hi+1][::-1], self.right[self.base].oid,
                    self.value("branch"), self.emails(), align=align)
                lines = [f"{a[:10]} → {b[:10]}  {mail}" for a, b, mail in self.preview.mapping]
                if self.preview.bridge:
                    lines.insert(0, "Дополнительный коммит · " + self.preview.bridge)
                self.report(f"Новая ветка: {dst} · {self.preview.ref}\n" + "\n".join(lines))
                self.query_one("#apply").disabled = False
            elif key == "apply" and self.preview:
                await asyncio.to_thread(self.preview.install)
                self.report(f"Создана {self.preview.ref} → {self.preview.tip[:12]}. Рабочие файлы не менялись.")
                self.invalidate()
            elif key in ("move", "swap"):
                old, new = self.value("old"), self.value("new")
                if not old or not new or old == new:
                    raise ValueError("Введи два разных имени веток.")
                self.pending = (key, dst, old, new)
                if pending != self.pending:
                    self.report(f"{dst}\n{old} {'⇄' if key == 'swap' else '→'} {new}. "
                                "Нажми ту же кнопку ещё раз для подтверждения.")
                    return
                self.pending = None
                await asyncio.to_thread(rename, dst, old, new, key == "swap")
                self.loaded = None
                self.report("Имена изменены локально. Обнови графы.")
        except LinkMismatch as exc:
            self.offer_bridge = True
            self.query_one("#try", Button).label = "Проба с мостом"
            self.report(str(exc))
        except Exception as exc:
            self.report(f"Ошибка: {exc}")
        finally:
            self.disabled = False
            self.busy = False
