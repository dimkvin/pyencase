"""Local, first-parent patch transfer. Only install() creates a destination ref."""

import os
import re
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4


def git(repo, *args, data=b""):
    env = {k: v for k, v in os.environ.items() if k not in {
        "GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR",
        "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_NAMESPACE",
    }}
    env.update(GIT_TERMINAL_PROMPT="0", GIT_NO_REPLACE_OBJECTS="1")
    result = subprocess.run(
        ["git", "-c", f"core.hooksPath={os.devnull}", "-c", "commit.gpgSign=false",
         "-c", "color.ui=false", *args], cwd=repo, input=data, capture_output=True,
        env=env, timeout=120,
    )
    if result.returncode:
        raise ValueError((result.stderr or result.stdout).decode(errors="replace").strip()[-1500:])
    return result.stdout


def text(repo, *args):
    return git(repo, *args).decode(errors="replace").rstrip("\n")


def branches(repo, *, local_only=False):
    """List local and already fetched remote branches without contacting a remote."""
    namespaces = ["refs/heads"] if local_only else ["refs/heads", "refs/remotes"]
    lines = text(repo, "for-each-ref", "--sort=refname", "--sort=-HEAD",
                 "--format=%(HEAD)%09%(refname)%09%(symref)", *namespaces)
    choices = []
    for line in lines.splitlines():
        head, ref, symbolic = line.split("\t")
        if symbolic:
            continue
        remote = ref.startswith("refs/remotes/")
        name = ref.split("/", 2)[2]
        kind = "удалённая" if remote else "текущая" if head == "*" else "локальная"
        choices.append((ref if remote else name, f"{'●' if head == '*' else ' '} {name}  ·  {kind}"))
    return choices


@dataclass(frozen=True)
class Commit:
    oid: str
    title: str
    merge: bool
    patch: str


def history(repo, ref, *, compare_in=None):
    tip = text(repo, "rev-parse", "--verify", "--end-of-options", f"{ref}^{{commit}}")
    args = ("log", "--first-parent", "-100")
    rows = text(repo, *args, "--format=%H%x09%P%x09%d %s", tip, "--")
    diff = git(repo, *args, "--format=commit %H", "-p", "--no-renames", "--no-ext-diff",
               "--no-textconv", "--no-merges", tip, "--")
    # patch-id parses commit headers using the receiving repository's object format.
    # Use temporary sequence numbers for those headers across SHA-1/SHA-256 repos.
    receiver = compare_in or repo
    width = 64 if text(receiver, "rev-parse", "--show-object-format") == "sha256" else 40
    original = {}

    def marker(match):
        key = f"{len(original)+1:0{width}x}"
        original[key] = match[1].decode()
        return b"commit " + key.encode()

    diff = re.sub(rb"(?m)^commit ([0-9a-f]{40,64})$", marker, diff)
    ids = git(receiver, "patch-id", "--stable", data=diff)
    patches = {original[key]: patch for patch, key in (line.split() for line in ids.decode().splitlines())
               if key in original}
    commits = []
    for row in rows.split("\n"):
        oid, parents, title = row.split("\t", 2)
        commits.append(Commit(oid, title.strip(), " " in parents, patches.get(oid, "")))
    return commits


def branch_ref(repo, name):
    if not name or name.startswith("-"):
        raise ValueError("Укажи имя локальной ветки.")
    ref = "refs/heads/" + name
    git(repo, "check-ref-format", ref)
    return ref


def rename(repo, old, new, swap=False):
    """Keep branch config and reflogs with their histories, including during a swap."""
    refs = [branch_ref(repo, n) for n in (old, new)]
    busy = text(repo, "worktree", "list", "--porcelain").splitlines()
    if any("branch " + ref in busy for ref in refs):
        raise ValueError("Сначала освободи ветки во всех рабочих каталогах.")
    if not swap:
        git(repo, "branch", "-m", old, new)
        return
    temp = "pyencase-swap-" + uuid4().hex
    git(repo, "branch", "-m", old, temp)
    try:
        git(repo, "branch", "-m", new, old)
        try:
            git(repo, "branch", "-m", temp, new)
        except Exception:
            git(repo, "branch", "-m", old, new)
            raise
    except Exception:
        git(repo, "branch", "-m", temp, old)
        raise


class LinkMismatch(ValueError):
    """Only the old gitlink differs; an explicit bridge commit is possible."""


def _bridge(source, tmp, first, align):
    parent = text(source, "show", "-s", "--format=%P", first)
    if not parent:
        return None

    def tree(repo, rev):
        return {path: meta for line in git(repo, "ls-tree", "-rz", rev).split(b"\0")
                if line for meta, path in [line.split(b"\t", 1)]}

    expected = tree(source, parent)
    actual = tree(tmp, "HEAD")
    if expected.keys() != actual.keys():
        return None
    changes = [p for p in expected if expected[p] != actual[p]]
    if len(changes) != 1:
        return None
    path = changes[0]
    if not all(t[path].startswith(b"160000 commit ") for t in (expected, actual)):
        return None
    after = tree(source, first).get(path)
    if not after or not after.startswith(b"160000 commit ") or after in (actual[path], expected[path]):
        return None
    old, wanted, new = (entry.split()[-1].decode() for entry in (actual[path], expected[path], after))
    name = os.fsdecode(path)
    if not align:
        raise LinkMismatch(
            f"{first[:10]} · подмодуль {name}: в базе {old[:10]}, патч ждёт {wanted[:10]} → {new[:10]}.\n"
            "Остальные файлы совпадают. «Проба с мостом» добавит отдельный коммит смены ссылки "
            "перед серией только во временном клоне.")
    git(tmp, "update-index", "--add", "--cacheinfo", "160000", wanted, name)
    git(tmp, "commit", "-m", f"chore: align {name} with source patch base {wanted[:12]}")
    return f"{name}: {old[:10]} → {wanted[:10]} · {text(tmp, 'rev-parse', '--short', 'HEAD')}"


class Preview:
    def __init__(self, source, target, commits, base, branch, emails=None, *, align=False):
        self.target = target
        self.ref = branch_ref(target, branch)
        if text(target, "for-each-ref", "--format=%(refname)", self.ref):
            raise ValueError("Выбери новое имя ветки.")
        if not commits or any(c.merge for c in commits):
            raise ValueError("Выбери непустой линейный диапазон без merge-коммитов.")
        self.temp = tempfile.TemporaryDirectory(prefix="pyencase-sync-")
        self.repo = Path(self.temp.name)
        self.mapping = []
        try:
            self._apply(source, commits, base, emails or {}, align)
        except Exception:
            self.close()
            raise

    def _apply(self, source, commits, base, emails, align):
        tmp = self.repo
        git(self.target, "clone", "--shared", "--no-checkout", "--quiet",
            "--", str(self.target.resolve()), str(tmp))
        git(tmp, "checkout", "--detach", base)
        for key in ("user.name", "user.email"):
            value = text(self.target, "config", "--get", key)
            git(tmp, "config", key, value)
        self.bridge = _bridge(source, tmp, commits[0].oid, align)
        for c in commits:
            patch = git(source, "format-patch", "--stdout", "-1", "-k", "--binary",
                        "--no-signature", "--no-renames", "--no-ext-diff", c.oid, "--")
            if not patch:
                raise ValueError(f"{c.oid[:10]}: пустой коммит, перенос остановлен.")
            try:
                git(tmp, "am", "-k", "--no-3way", "--no-gpg-sign", data=patch)
            except ValueError as exc:
                details = str(exc).split("hint:")[0].strip()
                raise ValueError(f"{c.oid[:10]}: патч не применился. Проба отменена. "
                                 f"Проверь базу и уже перенесённые изменения.\n{details}") from exc
            name, mail = text(tmp, "show", "-s", "--format=%an%n%ae").split("\n", 1)
            if mail in emails:
                mail = emails[mail]
                if not re.fullmatch(r"[^<>\s@]+@[^<>\s@]+", mail):
                    raise ValueError("Проверь адрес в профиле.")
                git(tmp, "commit", "--amend", "--no-edit", f"--author={name} <{mail}>")
            self.mapping.append((c.oid, text(tmp, "rev-parse", "HEAD"), mail))
        self.tip = self.mapping[-1][1]

    def install(self):
        git(self.target, "fetch", "--no-tags", "--no-write-fetch-head", "--no-recurse-submodules",
            "--no-auto-maintenance", str(self.repo), self.tip)
        git(self.target, "update-ref", "--no-deref", self.ref, self.tip, "")

    def close(self):
        self.temp.cleanup()
