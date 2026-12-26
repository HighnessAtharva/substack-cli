"""The saved copy that lets a write tell your edits from edits made on Substack.

After each pull, push and update, the tool keeps what the file stood for at that moment.
It keeps one private file for each Markdown file and post, and that file holds the full
text of the post. A hash is not enough, because the comparison has to name what changed.

Nothing here goes to Substack. The folder is readable by you alone, and it never sits
inside a git repo. Deleting it is safe: the next write compares strictly, stops on any
difference, and starts a new copy.
"""
import hashlib
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from . import frontmatter as fm

VERSION = 1


def folder():
    override = os.environ.get("SUBSTACK_STATE_DIR")
    if override:
        return Path(override)
    if os.name == "nt":
        root = os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")
        return Path(root) / "substack-cli" / "bases"
    root = os.environ.get("XDG_STATE_HOME") or (Path.home() / ".local" / "state")
    return Path(root) / "substack-cli" / "bases"


def inside_a_repo(path):
    path = Path(path).resolve()
    return next((str(parent) for parent in [path, *path.parents]
                 if (parent / ".git").exists()), None)


def _post(client, post_id):
    return f"{client.config.publication_url}#{post_id}"


def _name(post, path):
    return hashlib.sha256(f"{post}#{path}".encode("utf-8", "surrogatepass")).hexdigest()[:32] \
        + ".json"


def _read(path):
    try:
        found = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(found, dict) or found.get("version") != VERSION:
        return None
    found["kept"] = {int(at): node for at, node in found["kept"].items()}
    return found


def every(client, post_id):
    """The saved copies of every file that ever wrote this post."""
    where, post = folder(), _post(client, post_id)
    if not where.is_dir():
        return []
    found = [_read(path) for path in sorted(where.glob("*.json"))]
    return [data for data in found if data and data["post"] == post]


def _still_there(data, post_id):
    try:
        fields, _ = fm.split(Path(data["file"]).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return str(fm.get(fields, "id")) == str(post_id)


def load(client, post_id, path):
    """The copy for this file. A file that moved takes its old copy along."""
    path = Path(path).resolve()
    own = _read(folder() / _name(_post(client, post_id), path))
    if own:
        return own
    lost = [data for data in every(client, post_id) if not _still_there(data, post_id)]
    return lost[0] if len(lost) == 1 else None


def other_files(client, post_id, path):
    path = str(Path(path).resolve())
    return [data["file"] for data in every(client, post_id)
            if data["file"] != path and _still_there(data, post_id)]


def save(client, post_id, path, data):
    """Write the copy. Returns a sentence when it could not."""
    post, path = _post(client, post_id), Path(path).resolve()
    where = folder()
    repo = inside_a_repo(where)
    if repo:
        return (f"no copy of the post was saved, because {where} is inside the git repo "
                f"{repo}. Set SUBSTACK_STATE_DIR to a folder outside it. Until then every "
                f"write stops on any difference")
    data = dict(data, version=VERSION, post=post, file=str(path),
                saved_at=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
    try:
        where.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(where, 0o700)
        # mkstemp creates the file with mode 600, so the text is never open to others.
        handle, temporary = tempfile.mkstemp(dir=str(where), suffix=".tmp")
        with os.fdopen(handle, "w", encoding="utf-8") as out:
            json.dump(data, out)
        os.replace(temporary, where / _name(post, path))
    except OSError as exc:
        return (f"could not save a copy of the post in {where} ({exc}). The next write stops "
                f"on any difference")
    return None


def change(client, post_id, edit):
    """Apply one change this tool just made on Substack to each saved copy."""
    for data in every(client, post_id):
        edit(data)
        save(client, post_id, data["file"], data)
