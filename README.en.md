<p align="center"><img src="docs/pyencase.svg" width="112" alt="pyencase"></p>
<h1 align="center">pyencase</h1>
<p align="center">
  <strong>From a fresh checkout to a native installer</strong><br>
  <a href="README.md">Русская версия</a> ·
  <a href="example_pyproject.toml">Configuration example</a> ·
  <a href="CHANGELOG.md">Changelog</a> ·
  <a href="https://github.com/dimkvin/pyencase/issues">Issues</a>
</p>
<p align="center">
  <a href="https://web.tribute.tg/d/X1v"><img src="docs/coffee.svg" width="196" alt="Buy Dmitry a coffee via Tribute"></a>
</p>

pyencase prepares Python environments, runs applications from source and builds native packages for Linux, Windows and macOS. It supports Qt resource generation, Nuitka, PyInstaller and multiple build targets. [DiskStream](https://github.com/dimkvin/DiskStream) is an example of a project using it.

## Installation

Run commands from the **application project directory**, next to its `pyproject.toml`. Only run code from repositories you trust. Dependency installation, build hooks and the application can execute arbitrary code.

### Standalone command

With Git and [uv](https://docs.astral.sh/uv/getting-started/installation/), install the tool with its own Python and isolated dependencies:

```bash
uv tool install --managed-python --python 3.13 git+https://github.com/dimkvin/pyencase.git
pyencase run
```

If needed, run `uv tool update-shell` and reopen the terminal. For the dashboard, choose the `[tui]` installation below.

### Git submodule

To pin pyencase to a project, add it once and commit the submodule reference:

```bash
git submodule add https://github.com/dimkvin/pyencase.git tools/pyencase
python3 -m tools.pyencase run
```

For an existing checkout, use `git submodule update --init --recursive` instead of `git submodule add`. On Windows use `py -3` where appropriate. The launcher understands Python 3.8+; the command layer requires Python 3.11+ in the project environment. CLI diagnostics are primarily in Russian.

For builds, include `tools/pyencase` in `[tool.uv.workspace].members` so the build tools are installed in the project environment. See [example_pyproject.toml](example_pyproject.toml).

Press F6 in the dashboard or Git Sync to pick a theme. Try `textual-light`, `nord`, `ansi-dark`, or `ansi-light`. Select `pyencase` for the original palette. The selection is saved on exit under `$XDG_CONFIG_HOME/pyencase/theme` (default `~/.config/pyencase/theme`).

For a festive theme, press **F6**, type `christmas` (evergreen and gold) or `new-year` (winter sky and snowflakes), then press Enter. Press **F1** on the dashboard for a seasonal greeting.

**F1 → Звук при успехе** enables a soft chime in the dashboard. It plays once for preview, after a successful build and after verifying published files against local copies. Sound defaults to off and the preference is saved alongside the theme. Playback uses `paplay`, `pw-play` or `aplay` on Linux, `afplay` on macOS and `winsound` on Windows. The dashboard works without audio.

## Git Sync

Open **Git Sync → Открыть** in `pyencase tui`. Use trusted local repositories with Git installed: checkout filters may execute code. Enter source and destination directories and revisions, then click **Графы**. Each column shows up to 100 first-parent commits. `≈` suggests a matching stable patch ID, which ignores whitespace and metadata.

Click both ends of an inclusive linear range on the left and a base on the right, or use arrows and Enter. Merge and empty commits are unsupported. Choose an unused branch name. **Проба** runs `git format-patch` and `git am` in a temporary clone. Review hashes and author addresses. Signatures are not copied. **Создать ветку** creates only the previewed local branch without switching or pushing.

**Ветки ▾** lists local and previously fetched remote branches for each directory. Filter by part of the name and press Enter, or click a branch. Tags and hashes can still be typed. The two bottom pickers list local destination branches only.

The chain rises above the base alongside the existing history. Move the pointer or use arrow keys to preview (`○`); click or press Enter to pin it (`●`). Matching patches can leave different trees. If only one submodule pointer differs from the first patch's parent and that patch changes it, **Проба с мостом** offers an extra commit to align the pointer before replaying the series. Ensure the referenced submodule commit is available to collaborators before publishing.

Optional email profiles are sections of `~/.config/pyencase/emails.toml`, e.g. `[public]` followed by `"developer@work.example" = "developer@public.example"`. Enter `public` to map exact author addresses. Messages are unchanged. The bottom controls rename or swap inactive destination branches; press twice to confirm. Swaps involve three renames and should not be interrupted.

## Terminal dashboard and publishing

Install the optional dependencies into your Python 3.11+ tools environment:

```bash
uv tool install --managed-python --python 3.13 "pyencase[tui] @ git+https://github.com/dimkvin/pyencase.git"
pyencase tui
pyencase publish
```

For a local pyencase checkout use `uv run --managed-python --isolated --extra tui pyencase publish`. With a submodule in a uv workspace, `python3 -m tools.pyencase upgrade --sync-only` installs all extras. The dashboard runs existing commands. The wizard uses the current directory's `pyproject.toml` and requires static project name and version.

The interface is in Russian. Use arrows and Enter to select a section and Tab to move focus. F1 opens About, F2 the dashboard, F3 the wizard, F4 the log, F8 the next page and F10 exits. Changing pages never uploads files.

1. Check the name against the selected index. A missing entry does not guarantee availability.
2. Review public metadata, email addresses and the local README preview.
3. Build a wheel and source distribution in a fresh temporary folder with `uv build --managed-python`. Build and installation tests require uv-managed Python. Missing uv is downloaded into the user cache. For offline preparation, set `UV_OFFLINE=1` and provide uv, managed Python and cached dependencies. Index queries and Twine uploads are separate network operations. Only build trusted projects.
4. Expand both archives and check every path. Filename warnings and `twine check --strict` cannot detect every secret.
5. Test wheel installation, dependencies and console entry point imports in a disposable environment. This executes code.
6. Select TestPyPI (default) or PyPI. Each requires a separate account and API token. Type the confirmation including index, name and version. Only **Отправить** sends files. Optional system keyring storage is scoped to the index and project.
7. Verify both SHA-256 digests against the index. Retry verification if necessary. After an interrupted upload, inspect the release before retrying: uploads can partially succeed and files cannot be replaced.

## Run a module or script

```bash
pyencase run
pyencase run -- --help                 # pass --help to your application
pyencase run --target 2 -- "two words"
pyencase run --no-terminal             # suppress the separate traceback window
```

The launcher checks submodules, locates or downloads `uv`, syncs `.venv`, converts configured Qt forms/resources and runs your project. Normal stdin and stdout remain available for interactive and terminal applications. The working directory is the project root.

`run` looks for a package containing `__main__.py` or a Python module named after `[project].name`, replacing hyphens with underscores. It checks `src/` and the project root, then tries `main.py` in the root and source directory. Use `src_path` to change the source directory. To override discovery, choose one of these forms:

```toml
[tool.pyencase]
run = "my_app.gui"              # python -m my_app.gui
# run = "scripts/start.py"      # script relative to the project root
```

On a nonzero application exit, the launcher shows the exit code and the tail of stderr in a separate terminal. Press Enter to close it. Linux uses the desktop terminal launcher or a common emulator, Windows requests a new console, and macOS uses Terminal. The popup is skipped in CI, on headless Linux and on Ctrl+C. Errors during environment preparation appear in the launcher diagnostics. A program that exits without printing an exception may only report an exit code.

## Environments and troubleshooting

To prepare **only the Python environment**, without fetching Git submodules, generating Qt files or starting the app:

```bash
pyencase upgrade --sync-only
pyencase upgrade                       # also run uv lock --upgrade
pyencase uv-path                       # print the executable path without downloading
python3 -m tools.pyencase upgrade --sync-only --offline --uv /media/usb/uv
```

Use `--uv "E:\tools\uv.exe"` on Windows or set `PYENCASE_UV` for all commands. Bring a trusted binary for your platform. Offline mode prevents the launcher from downloading uv and passes `--offline` to uv. You still need a compatible Python and cached packages or a local package source. See [uv caching](https://docs.astral.sh/uv/concepts/cache/).

`--sync-only` skips dependency upgrades, but uv can create or refresh a missing or stale lockfile. Sync covers all workspace packages and extras and may remove unrelated packages from `.venv`. Any submodule explicitly required as a local dependency or workspace member must be present. Git dependencies declared by the project may require Git.

`run` creates `uv.lock` if needed. It uses `uv sync --all-extras --all-packages --inexact` to preserve extra installed packages. A stamp tracks project metadata, the lockfile and pyencase metadata. Subsequent runs reuse a current environment. Other project commands use the current interpreter in projects with neither `uv.lock` nor `[tool.uv]`.

The launcher retries after repairs, with a six-round limit. It can retry TLS with system certificates or use cached packages when offline. Build preflight checks compilers and platform tools before compilation. System package installation requires confirmation. `doctor` reports readiness after environment preparation. Review `output/pyencase.log` and remove sensitive information before sharing.

| Variable | Purpose |
|---|---|
| `PYENCASE_UV` | Explicit path to a working uv binary |
| `PYENCASE_UV_VERSION` | Pin the uv version to download |
| `UV_PROJECT_ENVIRONMENT` | Override the `.venv` location |
| `PYENCASE_ISCC` | Path to the Inno Setup compiler |
| `PYENCASE_NO_BOOTSTRAP=1` | Bypass preparation and use the current interpreter |
| `SSL_CERT_FILE`, `HTTPS_PROXY` | Certificate and proxy settings |

## Build and distribute

Start with the [annotated configuration](example_pyproject.toml). Set the project name, version and dependencies under `[project]`. Set `homename`, `src_path`, `icon` and optionally `display_name` and `output_dir` under `[tool.pyencase]`. Native builds expect a package with `__main__.py`; the `run` override only controls source execution.

```bash
pyencase doctor
pyencase build                  # compile with Nuitka
pyencase make                   # compile and create an installer
pyencase installer              # package an existing build
pyencase make_nuitka_onefile    # portable directory
pyencase make_pyinstaller       # alternate build backend
pyencase flash /media/usb       # copy the package
pyencase upgrade                # explicitly upgrade dependencies
pyencase help
```

Build on the target OS and architecture. The default output directory is `output/`. Copy the entire `output/portable/` directory, including sidecar dependencies. Check licenses before redistributing binaries.

| Platform | Output | Typical requirements |
|---|---|---|
| Linux | `.dist/` and `.deb` | GCC, Python headers, patchelf, dpkg-deb |
| Windows | `.dist/` and Inno Setup `.exe` | Inno Setup, MSVC or MinGW |
| macOS | `.app` and `.dmg` | Xcode Command Line Tools, codesign, hdiutil |

On macOS, pyencase passes `.icns` icons directly to Nuitka or PyInstaller.
For `.ico` and `.png` it uses the system tools `sips` and `iconutil` to create
`pyencase-app.icns` in the build output directory.

`make` can reuse a matching release build fingerprint. `build` always recompiles. Under `[tool.pyencase.nuitka]` configure Python flags, plugins, LTO, file metadata, Qt translations and Windows onefile binary directories. Use `[tool.pyencase.installer]` for installer settings and vendor files. An ad hoc macOS signature may require explicit approval in Gatekeeper.

For several applications use `[[tool.pyencase.targets]]` tables. Each inherits common settings. Targets are numbered from 1. `pyencase build 2` selects the second; `pyencase build all` builds every target. `run` launches one target at a time.

## Qt and developer tools

- `convert_ui` generates Python files from configured `.ui` and `.qrc` files. `designer` opens Qt Designer.
- `screenshot app.py preview --wait-ms 500` captures visible Qt windows offscreen.
- `scene scenario.py --out shots` runs a Python `run(stage)` function. Use `stage.click(widget)`, `stage.wait(ms)`, `stage.shot(widget, name)` and `stage.describe(window)` to document states. `--live` uses a real display.
- `vsix ms-python.vscode-pylance --platform linux-x64` prints an extension download URL for offline use.

### Sharing a text snapshot and reviewing patches

`pyencase pack_code` reads tracked and unignored files from the Git working tree, including local edits. It skips binary files, symlinks, submodule contents and `.pyencase-backup`. The snapshot records the branch, HEAD, dirty state and a content hash. Inspect the snapshot for secrets before sharing.

```bash
pyencase unpack_code changes.patch --dry-run
pyencase unpack_code changes.patch
```

Review the diff first and use a clean worktree. GNU patch is required. If a check fails, use `pyencase patch_feedback changes.patch changes.patch.report.json` with the actual report path. Inspect `git status` after an application failure: some changes may already be present. Restore from Git if needed.

## Contributing and license

Run `python -m pytest` from the pyencase repository. Git, GNU patch, PySide6 and uv are needed for full coverage. The tests use the checkout directly and do not build native installers.

Issues and pull requests are welcome in Russian or English. Include the OS, Python and uv versions, the command, expected behavior and a minimal project. Redact secrets from logs.

pyencase is distributed under the [MIT License](LICENSE). Third-party dependencies and packaged applications retain their own licenses.

<p align="center">
  <a href="https://github.com/dimkvin"><img src="docs/dk.svg" width="48" alt="Author’s signature · DK (@dimkvin)"></a>
</p>
