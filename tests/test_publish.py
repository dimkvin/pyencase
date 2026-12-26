import asyncio
import io
import json
import subprocess
import tarfile
import zipfile

import pytest

pytest.importorskip("packaging")
from pyencase import _publish as pub


def test_workspace_inventory(tmp_path, monkeypatch):
    from pyencase._packages import inventory

    monkeypatch.delenv("UV_PROJECT_ENVIRONMENT", raising=False)
    member = tmp_path / "tools/my pkg"
    member.mkdir(parents=True)
    (tmp_path / "uv.lock").write_text("""
[manifest]
members = ["my-pkg"]
[[package]]
name = "my-pkg"
version = "1"
source = { editable = "tools/my pkg" }
[[package]]
name = "example"
version = "2"
source = { registry = "https://pypi.org/simple" }
""")
    assert "ещё не создано" in inventory(member)
    for name, version in (("my_pkg", "1"), ("example", "2"), ("other", "3")):
        info = tmp_path / ".venv/Lib/site-packages" / f"{name}-{version}.dist-info"
        info.mkdir(parents=True)
        (info / "METADATA").write_text(f"Name: {name}\nVersion: {version}\n")
        if name == "my_pkg":
            (info / "direct_url.json").write_text(json.dumps({
                "url": member.as_uri(), "dir_info": {"editable": True}}))
    result = inventory(member)
    assert "WORKSPACE EDITABLE" in result and str(member.resolve()) in result
    assert result.count("PyPI*") == 1 and "Пакетов: 3" in result


@pytest.fixture
def release(tmp_path, monkeypatch):
    (tmp_path / "pyproject.toml").write_text('[project]\nname="My_Pkg"\nversion="1.2.0"\n')
    r = pub.Release(tmp_path)
    monkeypatch.setattr(pub.tempfile, "mkdtemp", lambda **kw: str(tmp_path))

    def build(args, **kw):
        assert "build" in args
        with zipfile.ZipFile(tmp_path / "my_pkg-1.2.0-py3-none-any.whl", "w") as archive:
            archive.writestr("my_pkg/__init__.py", "")
            archive.writestr("my_pkg.dist-info/licenses/LICENSE", "MIT")
        with tarfile.open(tmp_path / "my_pkg-1.2.0.tar.gz", "w:gz") as archive:
            archive.addfile(tarfile.TarInfo("my_pkg-1.2.0/LICENSE"))

    with monkeypatch.context() as patch:
        patch.setattr(r, "command", build)
        patch.setattr(pub._uv, "find_uv", lambda root: "/fake/uv")
        r.build()
    return r


def test_missing_uv_respects_offline_and_explicit_path(release, monkeypatch):
    monkeypatch.setattr(pub._uv, "find_uv", lambda root: None)
    installs = []
    monkeypatch.setattr(pub._uv, "install_uv", lambda root: installs.append(root) or str(root / "uv"))
    monkeypatch.delenv("PYENCASE_UV", raising=False)
    monkeypatch.setenv("UV_OFFLINE", "1")
    with pytest.raises(ValueError, match="Автономный"):
        release.build()
    monkeypatch.delenv("UV_OFFLINE")
    monkeypatch.setenv("PYENCASE_UV", "missing")
    with pytest.raises(ValueError, match="PYENCASE_UV"):
        release.build()
    assert not installs
    monkeypatch.delenv("PYENCASE_UV")
    assert release.uv() == str(release.root / "uv")
    assert installs == [release.root]


def test_review_and_tamper_detection(release):
    wheel = release.files[0]
    assert "my_pkg/__init__.py" in wheel.members
    assert not wheel.warnings
    with zipfile.ZipFile(wheel.path, "a") as archive:
        archive.writestr("config/.env", "private")
        archive.writestr("../foo", "escape")
    assert len(pub.inspect_archive(wheel.path).warnings) == 2
    with pytest.raises(ValueError, match="изменился"):
        release.check()


def test_upload_requires_exact_target_and_does_not_log_secrets(release, monkeypatch):
    calls = []

    def run(args, **kwargs):
        calls.append((args, kwargs))
        return subprocess.CompletedProcess(args, 0, stdout="pypi-secret")

    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setenv("TWINE_REPOSITORY_URL", "https://example.invalid")
    token = "pypi-secret"
    phrase = "TestPyPI my-pkg==1.2.0"
    with pytest.raises(ValueError):
        release.upload("TestPyPI", phrase, token)
    release.checked = release.tested = True
    with pytest.raises(ValueError):
        release.upload("PyPI", phrase, token)
    with pytest.raises(ValueError):
        release.upload("TestPyPI", phrase, "")
    assert not calls
    release.upload("TestPyPI", phrase, token)
    (args, kwargs), = calls
    assert "https://test.pypi.org/legacy/" in args
    assert not any(token in str(v) for v in args + release.log)
    assert kwargs["env"]["TWINE_PASSWORD"] == token
    assert "TWINE_REPOSITORY_URL" not in kwargs["env"]


def test_verify_requires_both_digests(release, monkeypatch):
    data = {"urls": []}
    monkeypatch.setattr(pub.urllib.request, "urlopen", lambda *a, **k: io.BytesIO(json.dumps(data).encode()))
    for file in release.files:
        with pytest.raises(ValueError):
            release.lookup("PyPI", verify=True)
        data["urls"].append({"filename": file.path.name, "digests": {"sha256": file.digest}})
    assert "SHA-256" in release.lookup("PyPI", verify=True)


def test_sound_is_quiet_and_optional(release, monkeypatch, tmp_path):
    import struct
    import wave
    pytest.importorskip("textual")
    pytest.importorskip("keyring")
    from pyencase._tui import Panel, _chime

    with wave.open(io.BytesIO(_chime.waveform())) as audio:
        assert audio.getnchannels() == 1 and audio.getsampwidth() == 2
        assert 0 < audio.getnframes() / audio.getframerate() <= 0.5
        samples = audio.readframes(audio.getnframes())
        assert 0 < max(abs(s) for s, in struct.iter_unpack("<h", samples)) < 2048
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    played = []
    monkeypatch.setattr(_chime, "play", lambda: played.append(True))

    async def drive():
        panel = Panel(release.root)
        assert not panel.sound
        async with panel.run_test(size=(80, 24)) as pilot:
            await pilot.press("f1")
            assert not played
            await pilot.click("#sound")
            assert panel.sound and Panel(release.root).sound
            await pilot.press("escape", "f1")
            await pilot.click("#sound")
            assert not Panel(release.root).sound
            assert len(played) == 1

    asyncio.run(drive())


def test_holiday_themes_persist_without_resetting_wizard(release, monkeypatch, tmp_path):
    pytest.importorskip("textual")
    pytest.importorskip("keyring")
    from pyencase._tui import Panel

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))

    async def drive():
        panel = Panel(release.root)
        async with panel.run_test(size=(80, 24)) as pilot:
            await pilot.press("f3", "f8")
            for theme in ("christmas", "new-year"):
                panel.theme = theme
                await pilot.pause()
                assert panel.step == 1
                await pilot.press("f1")
                await pilot.click("#close-about")
                assert panel.screen is panel.screen_stack[0]
        assert Panel(release.root).theme == "new-year"

    asyncio.run(drive())


def test_terminal_navigation_and_token_isolation(release, monkeypatch):
    pytest.importorskip("textual")
    pytest.importorskip("keyring")
    from pyencase._tui import Panel

    async def drive():
        panel = Panel(release.root)
        panel.release = release
        async with panel.run_test(size=(80, 24)) as pilot:
            await pilot.press("f1")
            assert panel.screen.query_one("#signature").visible
            await pilot.press("escape")
            await pilot.press("f1")
            await pilot.click("#close-about")
            assert panel.screen is panel.screen_stack[0]
            pane = panel.query_one("#pane")
            title = panel.query_one("#title")
            normal = title.styles.background
            width = pane.content_size.width
            await pilot.press("tab")
            assert panel.focused is pane
            assert pane.styles.border_left[0] == "heavy"
            assert title.styles.background != normal
            assert pane.content_size.width == width
            await pilot.press("shift+tab")
            assert title.styles.background == normal
            await pilot.press("f3", "f8")
            assert panel.step == 1
            panel.go(3)
            await pilot.pause()
            assert panel.query_one("#file0").display
            assert panel.query_one("#file1").display
            panel.go(5)
            await pilot.pause()
            assert panel.query_one("#primary").disabled
            assert panel.query_one("#token").password
            panel.query_one("#token").value = "pypi-secret"
            panel.query_one("#confirm").value = "TestPyPI my-pkg==1.2.0"
            assert panel.index == "TestPyPI"
            await pilot.click("#index")
            assert panel.index == "PyPI"
            assert not panel.query_one("#token").value
            assert not panel.query_one("#confirm").value
            assert not panel.query_one("#remember").value
            await pilot.press("f2")
            assert not panel.publishing

    asyncio.run(drive())
