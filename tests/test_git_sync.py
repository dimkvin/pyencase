import asyncio
import shutil

import pytest

from pyencase._git_sync import LinkMismatch, Preview, branches, git, history, rename, text

pytestmark = pytest.mark.skipif(not shutil.which("git"), reason="Git required")


def commit(repo, value):
    (repo / "data").write_text(value + "\n")
    git(repo, "add", "data")
    git(repo, "commit", "-m", value)


@pytest.fixture
def pair(tmp_path):
    src, dst = tmp_path / "source repo", tmp_path / "destination"
    for repo in (src, dst):
        repo.mkdir()
        git(repo, "init", "-b", "main")
        git(repo, "config", "user.name", repo.name)
        git(repo, "config", "user.email", "test@example.org")
        commit(repo, "base")
    commit(src, "one")
    commit(src, "two")
    return src, dst


def test_transfer_and_branch_names(pair):
    src, dst = pair
    a = history(src, "main")
    b = history(dst, "main")
    assert a[-1].patch == b[0].patch and a[-1].oid != b[0].oid
    (dst / "data").write_text("dirty")
    p = Preview(src, dst, a[:2][::-1], b[0].oid, "new", {"test@example.org": "public@example.org"})
    try:
        assert text(dst, "branch", "--list", "new") == ""
        p.install()
        assert text(dst, "rev-parse", "new") == p.tip
        assert text(dst, "show", "new:data") == "two"
        assert text(dst, "show", "new~:data") == "one"
        assert text(dst, "show", "-s", "--format=%ae", "new") == "public@example.org"
        assert text(dst, "rev-parse", "HEAD") == b[0].oid
        assert (dst / "data").read_text() == "dirty"
        with pytest.raises(ValueError):
            p.install()
    finally:
        p.close()
    git(dst, "branch", "old")
    rename(dst, "new", "old", True)
    rename(dst, "old", "copy")
    assert text(dst, "rev-parse", "copy") == p.tip
    assert text(dst, "rev-parse", "new") == b[0].oid
    with pytest.raises(ValueError):
        rename(dst, "main", "renamed")


def test_compare_across_object_formats(pair, tmp_path):
    source, _ = pair
    other = tmp_path / "other"
    other.mkdir()
    fmt = "sha1" if text(source, "rev-parse", "--show-object-format") == "sha256" else "sha256"
    git(other, "init", "--object-format=" + fmt)
    git(other, "config", "user.name", "Other")
    git(other, "config", "user.email", "other@example.org")
    commit(other, "base")
    for left, right in ((source, other), (other, source)):
        base = history(left, "HEAD")[-1]
        assert base.patch and base.patch == history(right, "HEAD", compare_in=left)[-1].patch


def test_conflict_leaves_no_branch(pair):
    src, dst = pair
    commit(dst, "incompatible")
    with pytest.raises(ValueError, match="патч"):
        Preview(src, dst, history(src, "HEAD")[1:2], history(dst, "HEAD")[0].oid, "new")
    assert text(dst, "status", "--porcelain") == ""
    assert not text(dst, "branch", "--list", "new")


def test_bridge_requires_consent_and_identical_other_files(pair):
    src, dst = pair
    old, wanted, new = [c.oid for c in history(src, "HEAD")]

    def link(repo, oid):
        git(repo, "update-index", "--add", "--cacheinfo", "160000", oid, "tools/lib")
        git(repo, "commit", "-m", "update lib")

    git(src, "checkout", "--detach", new)
    link(src, wanted)
    link(src, new)
    link(dst, old)
    base = text(dst, "rev-parse", "HEAD")
    series = history(src, "HEAD")[:1]
    with pytest.raises(LinkMismatch, match="tools/lib"):
        Preview(src, dst, series, base, "copy")
    p = Preview(src, dst, series, base, "copy", align=True)
    try:
        assert p.bridge and wanted[:10] in p.bridge
        assert text(p.repo, "rev-parse", "HEAD^{tree}") == text(src, "rev-parse", "HEAD^{tree}")
        assert text(p.repo, "rev-parse", "HEAD~2") == base
        assert not text(dst, "branch", "--list", "copy")
    finally:
        p.close()
    commit(dst, "different")
    with pytest.raises(ValueError, match="патч не применился"):
        Preview(src, dst, series, text(dst, "rev-parse", "HEAD"), "copy", align=True)


def test_branch_choices(pair):
    repo, _ = pair
    git(repo, "branch", "backup/pre-work-sync-20261221")
    git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    git(repo, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
    local = ["main", "backup/pre-work-sync-20261221"]
    assert [ref for ref, _ in branches(repo, local_only=True)] == local
    assert [ref for ref, _ in branches(repo)] == [*local, "refs/remotes/origin/main"]


def test_mouse_transfer(pair, monkeypatch, tmp_path):
    pytest.importorskip("textual")
    pytest.importorskip("keyring")
    from pyencase._tui import HOME, Panel
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))

    async def drive():
        src, dst = pair
        commit(dst, "another")
        git(dst, "branch", "backup/pre-work-sync-20261221")
        (src / "pyproject.toml").write_text('[project]\nname="demo"\nversion="1"')
        app = Panel(src)
        async with app.run_test(size=(80, 24)) as pilot:
            app.go(list(HOME).index("Git Sync"))
            await pilot.pause()
            await pilot.click("#primary")
            screen = app.screen
            await pilot.press("f6")
            assert app.screen is not screen
            await pilot.press("escape")
            assert app.screen is screen
            app.theme = "textual-light"
            screen.query_one("#dst").value = str(dst)
            await pilot.pause()
            await pilot.click("#pick-dstref")
            await pilot.press(*"back", "enter")
            assert screen.value("dstref") == "backup/pre-work-sync-20261221"
            assert screen.value("srcref") == "HEAD"
            await pilot.click("#pick-old")
            await pilot.click("#choices", offset=(3, 1))
            assert screen.value("old") == "main"
            await pilot.click("#read")
            await pilot.pause()
            await pilot.click("#srclog", offset=(4, 2))
            await pilot.click("#srclog", offset=(4, 1))
            graph = screen.query_one("#dstlog")
            await pilot.hover("#dstlog", offset=(4, graph.SKY + 2))
            await pilot.pause()
            assert screen.hover == 1 and screen.base == 0
            assert all("○" in str(graph.get_option_at_index(i).prompt) for i in (1, 2))
            assert "закрепить" in str(screen.query_one("#train").content)
            await pilot.click("#dstlog", offset=(4, graph.SKY + 2))
            assert screen.base == 1
            assert all("●" in str(graph.get_option_at_index(i).prompt) for i in (1, 2))
            assert "●─╯" in str(graph.get_option_at_index(3).prompt)
            await pilot.click("#try")
            await pilot.pause()
            assert screen.preview and len(screen.preview.mapping) == 2, screen.query_one("#result").content
            screen.query_one("#branch").value = "different"
            await pilot.pause()
            assert not screen.preview and screen.query_one("#apply").disabled
            await pilot.press("escape")
        assert Panel(src).theme == "textual-light"

    asyncio.run(drive())
