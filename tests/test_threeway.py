"""The three-way comparison: the last synced copy, the copy on Substack, and the new one.

Each group repeats one way a reviewer broke the older rules. The fake keeps a live copy
and a staging copy, and `during` changes the post between two calls of one command.
"""
import json
import os
import stat

import pytest
from test_safety import HEAD, SUBSCRIBE, VIDEO, Substack, call, doc, image, para, refused, text

from substack_cli import pm2md
from substack_cli.errors import CLIError

PAYWALL = {"type": "paywall"}


class Post(Substack):
    """The fake post, plus someone who edits it while a command runs."""

    def __init__(self, *args, **fields):
        for name in ("search_engine_title", "search_engine_description"):
            fields.setdefault(name, None)
        fields.setdefault("audience", "everyone")
        super().__init__(*args, **fields)
        self.reads, self.during = 0, {}

    def draft(self, post_id):
        self.reads += 1
        found = json.loads(json.dumps(self.record))
        if self.reads in self.during:
            self.during.pop(self.reads)(self.record)
        return found

    def get(self, path, hub=False):
        return []

    def edit(self, live=None, staging=None, **fields):
        if live is not None:
            self.record["body"] = json.dumps(live)
        if staging is not None:
            self.record["draft_body"] = json.dumps(staging)
        self.record.update(fields)


@pytest.fixture()
def pulled(tmp_path):
    """Pull the post, then hand back its file with a helper that edits it."""
    def run(client, folder="."):
        call(client, "pull", 555, "-o", tmp_path / folder, "--no-images")
        client.writes, client.reads = [], 0
        path = tmp_path / folder / "live-post.md"

        def edit(old, new, count=1):
            source = path.read_text(encoding="utf-8")
            assert old in source, source
            path.write_text(source.replace(old, new, count), encoding="utf-8")
        path_edit = edit
        return path, path_edit
    return run


@pytest.fixture()
def write(tmp_path):
    def put(body, head=HEAD, name="post.md"):
        path = tmp_path / name
        path.write_text(head + body + "\n", encoding="utf-8")
        return path
    return put


def audit(client, path, capsys, *extra):
    capsys.readouterr()
    code = call(client, "audit", path, "--json", *extra)
    return code, json.loads(capsys.readouterr().out)


# ---------------- 1. paid text stays paid ----------------

PAID = doc(para("Free intro."), PAYWALL, para("The secret recipe costs money."))


def test_a_rewritten_line_above_the_paywall_never_frees_paid_text(write, capsys):
    client = Post(PAID)
    path = write("Free intro, now longer.\n\nThe secret recipe costs money.")
    code, result = audit(client, path, capsys)
    assert code == 1 and result["clean"] is False
    assert "paywall" in refused(client, "update", path, "--yes", "--accept-losses")
    assert "paywall" in refused(client, "push", path, "--accept-losses")


def test_an_anchor_that_matches_twice_stops(write):
    client = Post(doc(para("Same."), VIDEO, para("Same."), para("End.")))
    message = refused(client, "update", write("Same.\n\nSame.\n\nEnd."), "--yes",
                      "--accept-losses")
    assert "video" in message and "marker" in message


def test_paid_text_goes_free_only_when_the_flag_names_it(pulled, capsys):
    client = Post(PAID)
    path, edit = pulled(client)
    marker = "<!-- substack node not representable in markdown: paywall -->"
    edit(marker + "\n\nThe secret recipe costs money.",
         "The secret recipe costs money.\n\n" + marker)
    code, result = audit(client, path, capsys)
    assert code == 1 and "The secret recipe" in result["paid_to_free"][0]
    for flags in ([], ["--accept-losses"], ["--accept-losses", "--make-free", "Something else"],
                  ["--make-free", "The"]):
        assert "The secret recipe" in refused(client, "update", path, "--yes", *flags)
        assert "The secret recipe" in refused(client, "push", path, *flags)
    call(client, "update", path, "--yes", "--make-free", "The secret recipe")
    assert client.live == doc(para("Free intro."), para("The secret recipe costs money."),
                              PAYWALL)


def test_dropping_the_paywall_needs_the_flag_too(pulled):
    client = Post(PAID)
    path, _ = pulled(client)
    assert "secret" in refused(client, "update", path, "--yes", "--drop-block",
                               "paywall", "--accept-losses")


def test_paid_words_copied_into_a_free_paragraph_are_caught(pulled):
    client = Post(PAID)
    path, edit = pulled(client)
    edit("Free intro.", "Free intro. The secret recipe costs money, friends.")
    assert "secret" in refused(client, "update", path, "--yes")


# ---------------- 2. one email ----------------

def test_publishing_again_after_an_email_sends_none(capsys):
    client = Post(doc(para("One.")), email_sent_at="2026-01-01T00:00:00Z")
    call(client, "unpublish", 555, "--yes")
    call(client, "publish", 555, "--yes")
    assert client.writes[-1][2]["send"] is False
    out = capsys.readouterr().out
    assert "2026-01-01" in out and "--resend-email" in out


def test_a_second_email_needs_its_own_flag():
    client = Post(staging=doc(para("One.")), published=False,
                  email_sent_at="2026-01-01T00:00:00Z")
    call(client, "publish", 555, "--yes", "--resend-email")
    assert client.writes[-1][2]["send"] is True


def test_publish_stops_when_substack_does_not_say_whether_an_email_went_out():
    client = Post(staging=doc(para("One.")), published=False)
    del client.record["email_sent_at"]
    assert "email_sent_at" in refused(client, "publish", 555, "--yes")


# ---------------- 3. fields without a staging copy ----------------

@pytest.mark.parametrize("field, line", [
    ("cover_image", "cover_image: https://cdn/old.png"),
    ("search_engine_title", "search_engine_title: Old words"),
    ("search_engine_description", "search_engine_description: Old words")])
def test_a_public_field_changed_on_substack_is_never_reverted(write, capsys, field, line):
    old = line.split(": ", 1)[1]
    client = Post(doc(para("One.")), **{field: old})
    path = write("One.", HEAD.replace("id: 555", f"id: 555\n{line}"))
    call(client, "update", path, "--yes")
    client.writes = []
    client.edit(**{field: "https://cdn/new.png"})
    code, result = audit(client, path, capsys)
    assert code == 1 and any("new.png" in line for line in result["losses"])
    assert "new.png" in refused(client, "update", path, "--yes")


def test_a_different_audience_stops(write):
    client = Post(doc(para("One.")), audience="only_paid")
    path = write("One.", HEAD.replace("id: 555", "id: 555\naudience: everyone"))
    for command in (["push", path], ["update", path, "--yes", "--accept-losses"]):
        message = refused(client, *command)
        assert "only_paid" in message and "everyone" in message


def test_a_removed_field_is_named(write, capsys):
    client = Post(doc(para("One.")), search_engine_title="S")
    path = write("One.", HEAD.replace("id: 555", "id: 555\nsearch_engine_title: S"))
    call(client, "update", path, "--yes")
    path.write_text(HEAD + "One.\n", encoding="utf-8")
    capsys.readouterr()
    call(client, "update", path, "--yes")
    assert "search_engine_title" in capsys.readouterr().out


def test_pull_writes_the_search_fields_and_the_audience(pulled):
    client = Post(doc(para("One.")), search_engine_title="S", audience="only_paid")
    source = pulled(client)[0].read_text(encoding="utf-8")
    assert "search_engine_title: S" in source and "audience: only_paid" in source


# ---------------- 4. swapped blocks ----------------

def linked(href):
    return para({"type": "text", "text": "Read this", "marks": [
        {"type": "link", "attrs": {"href": href}}]})


SWAPS = [
    (doc(para("One."), {"type": "video", "attrs": {"id": "new"}}), "video"),
    (doc(para("One."), {"type": "button", "attrs": {"url": "https://b", "text": "New"}}), "New"),
    (doc(para("One."), {"type": "poll", "attrs": {"id": 2}}), "poll"),
    (doc(para("One."), image("https://cdn/new.png")), "new.png"),
    (doc(para("One."), linked("https://new.dev")), "https://new.dev"),
]


@pytest.mark.parametrize("now, name", SWAPS)
def test_a_swapped_block_is_a_difference(now, name):
    from substack_cli import compare
    old = json.loads(json.dumps(now).replace("new", "old").replace("New", "Old")
                     .replace('"id": 2', '"id": 1').replace("https://b", "https://a"))
    assert old != now
    for base in (None, old):
        lines = compare.conflicts(base, now, old)
        assert lines and any(name in line for line in lines), lines


@pytest.mark.parametrize("now, name", SWAPS[3:])
def test_update_stops_when_the_editor_swapped_an_image_or_a_link(pulled, capsys, now, name):
    old = json.loads(json.dumps(now).replace("new", "old"))
    client = Post(old)
    path, _ = pulled(client)
    client.edit(live=now, staging=now)
    assert audit(client, path, capsys)[0] == 1
    assert name in refused(client, "update", path, "--yes")


def test_a_swapped_video_is_kept_as_it_is_now(pulled):
    client = Post(doc(para("One."), VIDEO))
    path, _ = pulled(client)
    now = doc(para("One."), {"type": "video", "attrs": {"id": "new"}})
    client.edit(live=now, staging=now)
    call(client, "update", path, "--yes")
    assert client.live == now


# ---------------- 5. templates ----------------

BUY = {"type": "button", "attrs": {"url": "https://book.dev", "text": "Buy my book"}}
SHARE = {"type": "button", "attrs": {"url": "https://share", "text": "Share"}}
TEMPLATE = doc(para("Welcome back."), SUBSCRIBE, para("See you soon."), SHARE)
WRAPPED = doc(para("Welcome back."), SUBSCRIBE, para("One."), BUY, para("See you soon."), SHARE)


@pytest.mark.parametrize("flags", [[], ["--template", "Standard"]])
def test_a_default_template_is_never_added_twice(pulled, flags):
    client = Post(WRAPPED, template=TEMPLATE)
    client.config.template = "Standard"
    path, edit = pulled(client)
    call(client, "update", path, "--yes", *flags)
    assert client.live == WRAPPED
    edit("Welcome back.", "Welcome.")
    call(client, "update", path, "--yes", *flags)
    assert client.live == doc(para("Welcome."), *WRAPPED["content"][1:])


def test_a_pushed_article_keeps_its_template_and_its_own_button(write):
    client = Post(published=False, template=TEMPLATE)
    client.config.template = "Standard"
    path = write("One.", HEAD.replace("id: 555\n", ""))
    call(client, "push", path)
    client.edit(staging=WRAPPED)
    path.write_text(path.read_text(encoding="utf-8") + "\nTwo.\n", encoding="utf-8")
    call(client, "push", path)
    assert client.staging == doc(para("Welcome back."), SUBSCRIBE, para("One."), BUY,
                                 para("Two."), para("See you soon."), SHARE)


# ---------------- 6. edits made during a command ----------------

def late(record):
    late_doc = doc(para("One."), para("Typed just now."))
    record["draft_body"] = json.dumps(late_doc)
    if record["is_published"]:
        record["body"] = json.dumps(late_doc)


def taken_down(record):
    record["is_published"] = False


def went_live(record):
    record.update(is_published=True, title=record["draft_title"], body=record["draft_body"],
                  subtitle=record["draft_subtitle"])


@pytest.mark.parametrize("change", [late, taken_down])
def test_update_and_cover_stop_when_the_post_changes_first(pulled, change):
    for command in ("update", "cover"):
        client = Post(doc(para("One.")))
        path, _ = pulled(client, command)
        client.during = {1: change}
        argv = [path, "--yes"] if command == "update" \
            else [555, "--image", "https://cdn/c.png", "--yes"]
        assert "changed" in refused(client, command, *argv)


def test_update_never_republishes_a_post_taken_down_after_staging_was_written(pulled):
    client = Post(doc(para("One.")))
    path, edit = pulled(client)
    edit("One.", "One. Two.")
    put = client.put

    def put_then_take_down(where, payload):
        put(where, payload)
        client.record["is_published"] = False
    client.put = put_then_take_down
    with pytest.raises(CLIError):
        call(client, "update", path, "--yes")
    assert client.record["is_published"] is False
    assert not [w for w in client.writes if w[0] == "POST"]


def test_push_stops_when_someone_types_during_it(pulled):
    client = Post(staging=doc(para("One.")), published=False)
    path, _ = pulled(client)
    client.during = {1: late}
    assert "changed" in refused(client, "push", path)


def test_delete_publish_and_unpublish_read_again():
    client = Post(staging=doc(para("One.")), published=False)
    client.during = {1: went_live}
    refused(client, "delete", 555)
    client = Post(staging=doc(para("One.")), published=False)
    client.during = {1: late}
    refused(client, "publish", 555, "--yes")
    client = Post(doc(para("One.")))
    client.during = {1: late}
    refused(client, "unpublish", 555, "--yes")


# ---------------- 7. two files, one post ----------------

def test_a_second_file_never_erases_the_first(write):
    client = Post(published=False)
    first = write("One.\n\nFrom the first file.", HEAD.replace("id: 555\n", ""))
    call(client, "push", first)
    client.writes = []
    second = write("One.\n\nFrom the second file.", name="other.md")
    message = refused(client, "push", second)
    assert "From the first file" in message and "post.md" in message
    call(client, "push", second, "--accept-losses")
    client.writes = []
    assert "From the second file" in refused(client, "push", first)


def test_a_renamed_file_keeps_its_saved_copy(write, tmp_path):
    client = Post(published=False)
    path = write("One.", HEAD.replace("id: 555\n", ""))
    call(client, "push", path)
    moved = path.rename(tmp_path / "moved.md")
    moved.write_text(moved.read_text(encoding="utf-8").replace("One.", "Two."), encoding="utf-8")
    call(client, "push", moved)
    assert client.staging == doc(para("Two."))


# ---------------- 8. answers that cannot be read ----------------

@pytest.mark.parametrize("broken", ["not json", None, "[]", '{"type": "doc", "content": 5}',
                                    '{"content": []}', '{"type": "doc", "content": [7]}',
                                    '{"type": "doc", "content": [{"text": "no type"}]}'])
def test_an_unreadable_live_body_always_stops(write, tmp_path, broken):
    client, path = Post(doc(para("One."))), write("One.")
    client.record["body"] = broken
    for command in (["audit", path], ["update", path, "--yes", "--accept-losses"],
                    ["push", path, "--accept-losses"], ["pull", 555, "-o", tmp_path / "out"],
                    ["unpublish", 555, "--yes", "--accept-losses"],
                    ["cover", 555, "--image", "https://cdn/c.png", "--yes", "--accept-losses"]):
        assert "read" in refused(client, *command)


@pytest.mark.parametrize("field", ["is_published", "slug", "body", "draft_body", "title",
                                   "draft_title", "subtitle", "draft_subtitle"])
def test_a_missing_field_always_stops(write, field):
    client, path = Post(doc(para("One."))), write("One.")
    del client.record[field]
    for command in (["audit", path], ["update", path, "--yes", "--accept-losses"],
                    ["push", path, "--accept-losses"]):
        assert field in refused(client, *command)


def test_an_unknown_block_stops_until_it_is_named(write):
    odd = {"type": "paywall_v2"}
    client, path = Post(doc(para("One."), odd)), write("One. Two.")
    assert "paywall_v2" in refused(client, "update", path, "--yes", "--accept-losses")
    client = Post(doc(para("One."), odd))
    path = write("One.")
    call(client, "update", path, "--yes", "--allow-block", "paywall_v2")
    assert client.live == doc(para("One."), odd)


# ---------------- 9. push keeps what update keeps ----------------

def test_push_after_update_keeps_a_video_without_a_marker(write):
    live = doc(para("One."), VIDEO, para("Two."))
    client, path = Post(live), write("One.\n\nTwo.")
    call(client, "update", path, "--yes")
    path.write_text(path.read_text(encoding="utf-8") + "\nThree.\n", encoding="utf-8")
    call(client, "push", path)
    assert client.staging == doc(para("One."), VIDEO, para("Two."), para("Three."))


# ---------------- 10. no alarm for the writer's own edits ----------------

def test_a_deleted_sentence_and_a_typo_fix_ask_nothing(pulled, capsys):
    client = Post(doc(para("One. A sentance I drop."), para("Teh end."), VIDEO))
    path, edit = pulled(client)
    edit(" A sentance I drop.", "")
    edit("Teh", "The")
    assert audit(client, path, capsys)[0] == 0
    call(client, "push", path)
    call(client, "update", path, "--yes")
    assert client.live == doc(para("One."), para("The end."), VIDEO)


def test_set_then_push_asks_nothing_and_keeps_the_new_title(pulled, capsys):
    client = Post(staging=doc(para("One.")), published=False)
    path, edit = pulled(client)
    call(client, "set", 555, "--title", "Better Title")
    edit("One.", "One. Two.")
    capsys.readouterr()
    call(client, "push", path)
    assert client.record["draft_title"] == "Better Title"
    assert "Better Title" in capsys.readouterr().out
    edit("title: Live Post", "title: Third Title")
    call(client, "push", path)
    assert client.record["draft_title"] == "Third Title"


def test_cover_then_update_keeps_the_new_cover(pulled):
    old, new = "https://cdn/old.png", "https://cdn/new.png"
    client = Post(doc(image(old), para("One.")), cover_image=old)
    path, edit = pulled(client)
    call(client, "cover", 555, "--image", new, "--yes")
    edit("One.", "Two.")
    call(client, "update", path, "--yes")
    assert client.live == doc(image(new), para("Two."))
    assert client.record["cover_image"] == new


def test_cover_on_a_draft_never_calls_it_live():
    client = Post(staging=doc(para("One.")), published=False)
    message = refused(client, "cover", 555, "--image", "https://cdn/c.png")
    assert "live" not in message.lower() and "draft" in message


def test_formatting_that_markdown_cannot_hold_survives_other_edits(pulled):
    struck = para("Old ", text("struck", "strikethrough"), " end.")
    client = Post(doc(struck, para("Teh end.")))
    path, edit = pulled(client)
    edit("Teh", "The")
    call(client, "update", path, "--yes")
    assert client.live == doc(struck, para("The end."))
    client.writes = []
    edit("Old struck end.", "Old struck ending.")
    assert "strikethrough" in refused(client, "update", path, "--yes")


# ---------------- 11. the smaller items ----------------

@pytest.mark.parametrize("live, body", [("Sales fell -20% today.", "Sales fell 20% today."),
                                        ("Is it? Yes!", "Is it. Yes."), ("U.S. law", "US law")])
def test_a_changed_sign_is_a_difference(write, live, body):
    client = Post(doc(para(live)))
    assert live.split()[-2] in refused(client, "update", write(body), "--yes")


def test_a_reordered_title_is_a_difference(write):
    client = Post(doc(para("One.")), title="Dog Bites Man", draft_title="Dog Bites Man")
    path = write("One.", HEAD.replace("Live Post", "Man Bites Dog"))
    assert "Dog Bites Man" in refused(client, "update", path, "--yes")


class Answer:
    def __init__(self, raw):
        self.raw = raw

    def __enter__(self):
        return self

    def __exit__(self, *rest):
        return False

    def read(self):
        return self.raw


def test_pull_never_writes_over_an_image(tmp_path, monkeypatch):
    monkeypatch.setattr(pm2md.urllib.request, "urlopen", lambda *a, **k: Answer(b"GIFnew"))
    folder = tmp_path / "live-post"
    folder.mkdir()
    (folder / "live-post-01.gif").write_bytes(b"GIFmine")
    client = Post(doc(image("https://cdn/a.gif"), para("One.")))
    call(client, "pull", 555, "-o", tmp_path)
    assert (folder / "live-post-01.gif").read_bytes() == b"GIFmine"
    names = [p for p in folder.iterdir() if p.read_bytes() == b"GIFnew"]
    assert len(names) == 1 and names[0].name in (tmp_path / "live-post.md").read_text()
    call(client, "pull", 555, "-o", tmp_path, "--force")
    assert len(list(folder.iterdir())) == 2


def test_a_pulled_image_goes_back_without_a_new_upload(tmp_path, monkeypatch):
    monkeypatch.setattr(pm2md.urllib.request, "urlopen", lambda *a, **k: Answer(b"GIFnew"))
    live = doc({"type": "captionedImage", "content": [{"type": "image2", "attrs": {
        "src": "https://cdn/a.gif", "alt": "A chart", "href": "https://x.dev"}}]}, para("One."))
    client = Post(live)
    call(client, "pull", 555, "-o", tmp_path)
    call(client, "update", tmp_path / "live-post.md", "--yes")
    assert client.live == live and client.uploads == []


def test_a_missing_image_file_is_no_deletion(tmp_path, monkeypatch):
    monkeypatch.setattr(pm2md.urllib.request, "urlopen", lambda *a, **k: Answer(b"GIFnew"))
    client = Post(doc(image("https://cdn/a.gif"), para("One.")))
    call(client, "pull", 555, "-o", tmp_path)
    next((tmp_path / "live-post").iterdir()).unlink()
    client.writes = []
    assert "a.gif" in refused(client, "update", tmp_path / "live-post.md", "--yes") \
        or "live-post-01" in refused(client, "update", tmp_path / "live-post.md", "--yes")


def test_push_says_when_a_draft_is_scheduled(pulled, capsys):
    client = Post(staging=doc(para("One.")), published=False)
    client.get = lambda path, hub=False: [{"trigger_at": "2999-01-09T09:00:00Z"}]
    path, _ = pulled(client)
    capsys.readouterr()
    call(client, "push", path)
    assert "2999-01-09" in capsys.readouterr().out


# ---------------- the saved copy ----------------

def test_the_saved_copy_is_private_and_stays_out_of_a_repo(pulled, private_state, monkeypatch,
                                                           tmp_path, capsys):
    client = Post(doc(para("One.")))
    pulled(client)
    saved = list(private_state.iterdir())
    assert len(saved) == 1
    if os.name != "nt":
        assert stat.S_IMODE(saved[0].stat().st_mode) == 0o600
        assert stat.S_IMODE(private_state.stat().st_mode) == 0o700
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    monkeypatch.setenv("SUBSTACK_STATE_DIR", str(repo / "bases"))
    pulled(client, "again")
    assert not (repo / "bases").exists()
    assert "repo" in capsys.readouterr().out


def test_audit_says_when_no_saved_copy_exists(write, capsys):
    client = Post(doc(para("One.")))
    code, result = audit(client, write("One."), capsys)
    assert code == 0 and result["base"] is None
    code, result = audit(client, write("One. More."), capsys)
    assert code == 1 and result["losses"]


def test_staging_edits_the_pull_left_out_are_never_dropped(pulled):
    client = Post(doc(para("One.")), staging=doc(para("One."), para("Unpublished.")))
    path, _ = pulled(client)
    assert "Unpublished" in refused(client, "update", path, "--yes")
    assert "Unpublished" in refused(client, "push", path)


def test_push_then_update_sends_two_rounds_of_edits(pulled):
    client = Post(doc(para("One.")))
    path, edit = pulled(client)
    edit("One.", "Two.")
    call(client, "push", path)
    edit("Two.", "Three.")
    call(client, "update", path, "--yes")
    assert client.live == client.staging == doc(para("Three."))


def test_a_draft_published_in_the_editor_updates_without_an_alarm(write):
    client = Post(published=False)
    path = write("One.", HEAD.replace("id: 555\n", ""))
    call(client, "push", path)
    went_live(client.record)
    path.write_text(path.read_text(encoding="utf-8").replace("One.", "Two."), encoding="utf-8")
    call(client, "push", path)
    call(client, "update", path, "--yes")
    assert client.live == doc(para("Two."))




def test_push_then_update_sends_a_new_cover_without_an_alarm(pulled, tmp_path):
    client = Post(doc(para("One.")), cover_image="https://cdn/old.png")
    path, edit = pulled(client)
    (tmp_path / "c.png").write_bytes(b"x")
    edit("cover_image: https://cdn/old.png", "cover_image: c.png\nsearch_engine_title: S")
    call(client, "push", path)
    assert client.record["cover_image"] == "https://cdn/old.png"
    call(client, "update", path, "--yes")
    assert client.record["cover_image"].startswith("https://cdn/upload")
    assert client.record["search_engine_title"] == "S"


def test_a_push_published_in_the_editor_becomes_the_live_ancestor(pulled):
    client = Post(doc(para("One.")))
    path, edit = pulled(client)
    edit("One.", "Two.")
    call(client, "push", path)
    client.edit(live=client.staging)            # somebody pressed Update in the editor
    edit("Two.", "Three.")
    call(client, "push", path)
    call(client, "update", path, "--yes")
    assert client.live == doc(para("Three."))


def test_text_that_is_already_free_on_the_live_page_is_no_leak(pulled):
    client = Post(doc(para("One is long enough."), PAYWALL, para("Two.")))
    path, edit = pulled(client)
    marker = "<!-- substack node not representable in markdown: paywall -->"
    edit(f"One is long enough.\n\n{marker}", f"{marker}\n\nOne is long enough.")
    call(client, "push", path)
    edit(f"{marker}\n\nOne is long enough.", f"One is long enough.\n\n{marker}")
    call(client, "update", path, "--yes")
    assert client.live == doc(para("One is long enough."), PAYWALL, para("Two."))
