"""Two local histories and a disposable git-am preview."""
import asyncio
import tomllib
from pathlib import Path

from rich.text import Text
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, Input, OptionList, Static

from ._git_sync import Preview, history, rename


class SyncScreen(ModalScreen):
    BINDINGS = [("escape", "close", "Назад")]
    PANEL_CSS = """
    SyncScreen { background: #090f20; color: #e4ecff; }
    SyncScreen Horizontal { height: auto; }
    SyncScreen #graphs { height: 1fr; }
    SyncScreen Vertical { width: 1fr; }
    SyncScreen Input, SyncScreen Button {
        height: 1; border: none; padding: 0 1; margin: 0 1 0 0;
        background: #203861; color: #deedff;
    }
    SyncScreen Input, SyncScreen Input:focus { width: 1fr; border: none; height: 1; }
    SyncScreen Button { min-width: 6; }
    SyncScreen Button:focus, SyncScreen Input:focus { background: #ffcd55; color: #090f20; border: none; }
    SyncScreen OptionList { height: 1fr; background: #101b32; border: solid #203861; }
    SyncScreen OptionList:focus, SyncScreen VerticalScroll:focus { border: solid #ffcd55; }
    SyncScreen #report { height: 6; border: solid #203861; }
    SyncScreen #heading, SyncScreen #train { color: #76ddff; height: 1; }
    SyncScreen #apply { background: #006d79; }
    SyncScreen #apply:focus { background: #ffcd55; }
    """

    def __init__(self, root):
        super().__init__()
        self.root = root
        self.preview = None
        self.loaded = None
        self.pending = None
        self.busy = False

    def compose(self):
        yield Static(" Git Sync   ·   Enter: начало → конец слева, база справа   ·   Esc: назад", id="heading")
        with Horizontal(id="graphs"):
            for side, label in (("src", "Откуда"), ("dst", "Куда")):
                with Vertical():
                    yield Static(f" {label}  ·  каталог и ветка / хеш")
                    yield Input(str(self.root), id=side)
                    yield Input("HEAD", id=side+"ref")
                    yield OptionList(id=side+"log", markup=False)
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
            yield Input(placeholder="Ветка Б", id="new")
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

    def draw(self):
        lo, hi = sorted((self.start, self.end))
        for side, rows, other in (("src", self.left, self.right), ("dst", self.right, self.left)):
            graph = self.query_one("#"+side+"log", OptionList)
            patches = {r.patch for r in other if r.patch}
            for i, c in enumerate(rows):
                selected = lo <= i <= hi if side == "src" else i == self.base
                mark = "●" if selected else "◆" if c.merge else "│"
                twin = c.patch in patches
                label = Text(f"{mark} {'≈' if twin else ' '} {c.oid[:8]} {c.title}",
                             style="bold #ffcd55" if selected else "#49daca" if twin else "",
                             no_wrap=True, overflow="ellipsis")
                label.truncate(max(18, graph.content_size.width - 4), overflow="ellipsis")
                if i < graph.option_count:
                    graph.replace_option_prompt_at_index(i, label)
                else:
                    graph.add_option(label)
        train = "─".join("●" for _ in range(min(hi-lo+1, 10)))
        self.query_one("#train", Static).update(
            f" {self.left[hi].oid[:8]} {train} {self.left[lo].oid[:8]}  ({hi-lo+1})"
            f"  →  {self.right[self.base].oid[:8]}   ·   ≈ совпадение")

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
            self.base = i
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
        self.busy = True
        self.disabled = True
        try:
            src, dst, left, right = self.fields()
            pending = self.pending
            if key != "apply":
                self.invalidate()
            if key == "read":
                self.report("Сопоставляю патчи…")
                rows = await asyncio.gather(asyncio.to_thread(history, src, left),
                                            asyncio.to_thread(history, dst, right, compare_in=src))
                self.left, self.right = rows
                self.loaded = self.fields()
                self.start = self.end = self.base = 0
                self.picking = False
                for graph in self.query(OptionList):
                    graph.clear_options()
                self.draw()
                self.report("До 100 коммитов по первому родителю. ≈ — похожие изменения по patch-id, "
                            "◆ — слияние. Enter слева дважды выбирает границы включительно.")
            elif key == "try":
                if self.loaded != self.fields():
                    raise ValueError("Сначала загрузи графы.")
                lo, hi = sorted((self.start, self.end))
                self.report("Применяю патчи во временном клоне…")
                self.preview = await asyncio.to_thread(
                    Preview, src, dst, self.left[lo:hi+1][::-1], self.right[self.base].oid,
                    self.value("branch"), self.emails())
                lines = [f"{a[:10]} → {b[:10]}  {mail}" for a, b, mail in self.preview.mapping]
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
        except Exception as exc:
            self.report(f"Ошибка: {exc}")
        finally:
            self.disabled = False
            self.busy = False
