# Installation

`substack-cli` needs Python 3.8 or newer and nothing else. It imports only the standard
library, so there is no dependency tree to resolve and no wheel to compile.

> **Do not run `pip install substack-cli`.** The PyPI package with that name is an unrelated
> project. This tool installs from GitHub only.

## pipx (recommended)

[pipx](https://pipx.pypa.io) puts the `substack` command on your PATH in its own isolated
environment, which is what you want for a tool you run rather than import.

```bash
pipx install git+https://github.com/HighnessAtharva/substack-cli
```

With markdown table rendering:

```bash
pipx install "substack-cli[tables] @ git+https://github.com/HighnessAtharva/substack-cli"
```

## pip

```bash
pip install --user git+https://github.com/HighnessAtharva/substack-cli
```

If `substack` is not found afterwards, your user script directory is not on PATH. Run it
as a module instead, which always works:

```bash
python -m substack_cli --help
```

## From a clone

```bash
git clone https://github.com/HighnessAtharva/substack-cli
cd substack-cli
pip install -e ".[dev]"
pytest -q
```

The editable install is what you want if you plan to change anything. `[dev]` adds Pillow,
pytest, and ruff.

## Windows

Everything works on Windows, and the tool is developed there. Two notes.

The `substack` shim lands in `%APPDATA%\Python\Python3xx\Scripts`. If that is not on your
PATH, either add it or use `python -m substack_cli`.

PowerShell needs quotes around any argument containing a colon or a space:

```powershell
substack schedule 209491778 --at "2027-01-09 09:00"
```

## Optional: table rendering

Substack's editor has no table node, so this tool renders markdown tables to a PNG at
publish time. That single feature needs [Pillow](https://python-pillow.org).

```bash
pip install Pillow                    # after a pip install
pipx inject substack-cli Pillow       # after a pipx install
```

Without Pillow, a table is skipped with a loud warning and the rest of the post publishes
normally. A broken install degrades to a missing table, never to a paragraph of pipes.

Check what you have:

```bash
substack doctor
```

## Uninstall

```bash
pipx uninstall substack-cli
```

Then delete three folders by hand. The first one holds your login cookie. The other two hold private copies of
your posts and tables, **paid text and drafts included**.

| What it holds | Mac and Linux | Windows |
|---|---|---|
| Your login cookie | `~/.config/substack-cli` | `%APPDATA%\substack-cli` |
| The full text of each synced post | `~/.local/state/substack-cli` | `%LOCALAPPDATA%\substack-cli` |
| Pictures of your tables | `~/.cache/substack-cli` | `%LOCALAPPDATA%\substack-cli` |

`SUBSTACK_STATE_DIR`, `XDG_STATE_HOME` and `XDG_CACHE_HOME` move these folders. A project folder can also hold
its own `.substack.json` with a cookie.
