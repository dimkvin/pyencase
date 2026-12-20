"""Read project packages without running the target interpreter or importing its code."""

import json
import tomllib
from importlib.metadata import distributions
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import url2pathname

from packaging.utils import canonicalize_name

from ._env import venv_dir


def _lock(root):
    for folder in (root, *root.parents):
        try:
            data = tomllib.loads((folder / "uv.lock").read_text(encoding="utf-8"))
        except FileNotFoundError:
            continue
        members = set(data.get("manifest", {}).get("members", []))
        paths = {(folder / p["source"]["editable"]).resolve()
                 for p in data.get("package", [])
                 if p["name"] in members and "editable" in p["source"]}
        if folder == root or root in paths:
            pypi = {(canonicalize_name(p["name"]), p["version"])
                    for p in data.get("package", [])
                    if p["source"].get("registry", "").rstrip("/") == "https://pypi.org/simple"}
            return folder, paths, pypi
    return root, set(), set()


def inventory(root: Path) -> str:
    root = root.resolve()
    try:
        folder, members, pypi = _lock(root)
    except (OSError, ValueError, KeyError, TypeError):
        return "Не удалось прочитать uv.lock. Проверь файл проекта."
    env = venv_dir(folder)
    sites = [p for p in [env / "Lib/site-packages", *env.glob("lib/python*/site-packages")] if p.is_dir()]
    if not sites:
        return f"{env}\nОкружение ещё не создано."
    rows = []
    for dist in distributions(path=list(map(str, sites))):
        try:
            name, version = dist.name, dist.version
            if not name or not version:
                continue
            source = json.loads(dist.read_text("direct_url.json") or "{}")
            url = urlsplit(source.get("url", ""))
            path = None
            if url.scheme == "file" and not url.netloc:
                path = Path(url2pathname(url.path)).resolve()
            tags = []
            if path in members:
                tags.append("WORKSPACE")
            if source.get("dir_info", {}).get("editable"):
                tags.append("EDITABLE")
            if not source and (canonicalize_name(name), version) in pypi:
                tags.append("PyPI*")
            label = " ".join(tags) or ("LOCAL" if path else "URL" if source else "—")
            row = f"{name:<22} {version:<12} {label}"
            rows.append((path is None, name.lower(), row + (f"\n  ↳ {path}" if path else "")))
        except (OSError, ValueError, AttributeError, TypeError):
            continue
    header = f"{env}\nПакетов: {len(rows)} · * источник по uv.lock\n\n"
    return header + "\n".join(row for _, _, row in sorted(rows))
