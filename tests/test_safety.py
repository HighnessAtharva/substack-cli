"""The promises that protect a live page, its content and its readers.

Each test runs the real command function against a fake Substack. The fake copies staging
over live on publish, the way Substack does, so a leak shows up on the live copy.
"""
import json

import pytest

from substack_cli import cli, gate
from substack_cli.errors import CLIError

HEAD = "---\ntitle: Live Post\nsubtitle: Sub\nslug: live-post\nid: 555\n---\n\n"


def text(value, *marks):
    node = {"type": "text", "text": value}
    if marks:
        node["marks"] = [{"type": mark} for mark in marks]
    return node


def para(*parts):
    return {"type": "paragraph",
            "content": [text(part) if isinstance(part, str) else part for part in parts]}


def image(src):
    return {"type": "captionedImage", "content": [{"type": "image2", "attrs": {"src": src}}]}


def items(*lines, order=None, inner=None):
    node = {"type": "ordered_list" if order else "bullet_list",
            "content": [{"type": "list_item", "content": [para(line)]} for line in lines]}
    if order and order > 1:
        node["attrs"] = {"order": order}
    if inner:
        node["content"][-1]["content"].append(inner)
    return node


def doc(*nodes):
    return {"type": "doc", "content": list(nodes)}


SUBSCRIBE = {"type": "subscribeWidget", "attrs": {"url": "%%checkout_url%%"}, "content": [
    {"type": "ctaCaption", "content": [text("Join in.")]}]}
BUTTON = {"type": "button", "attrs": {"url": "https://x.dev", "text": "Buy"}}
VIDEO = {"type": "video", "attrs": {"id": "v1"}}


class Substack:
    """One post, with a live copy and a staging copy, and a log of every write."""

    def __init__(self, live=None, staging=None, published=True, template=None, **fields):
        body = lambda value: json.dumps(value) if value is not None else None  # noqa: E731
        staging = staging if staging is not None else live
        self.record = {
            "id": 555, "is_published": published, "slug": "live-post",
            "title": "Live Post" if published else None,
            "subtitle": "Sub" if published else None,
            "draft_title": "Live Post", "draft_subtitle": "Sub",
            "body": body(live) if published else None, "draft_body": body(staging),
            "post_date": "2026-01-01T00:00:00Z", "email_sent_at": None, "cover_image": None,
            "search_engine_title": None, "search_engine_description": None,
            "audience": "everyone"}
        self.record.update(fields)
        self.writes, self.uploads, self.user_id = [], [], 1
        self.saved = [{"id": 1, "name": "Standard", "body": json.dumps(template)}] \
            if template else []

        class Config:
            publication_url = "https://x.substack.com"
            template = None
            source = None
            hub_session_token = "hub"
        self.config = Config()

    def draft(self, post_id):
        return dict(self.record)

    def put(self, path, payload):
        gate.redeem(self, "PUT", path, payload)
        self.writes.append(("PUT", path, payload))
        self.record.update(payload)
        return {}

    def post(self, path, payload=None, hub=False):
        gate.redeem(self, "POST", path, payload, hub)
        self.writes.append(("POST", path, payload))
        if path == "/drafts":
            self.record.update(payload, slug=None, is_published=False)
            return {"id": 555}
        if path.endswith("/publish"):
            for name in ("title", "subtitle", "body"):
                self.record[name] = self.record["draft_" + name]
            self.record["is_published"] = True
        if path.endswith("/unpublish"):
            self.record["is_published"] = False
        return {}

    def delete(self, path, hub=False):
        gate.redeem(self, "DELETE", path, None, hub)
        self.writes.append(("DELETE", path, None))
        return {}

    def upload_image(self, path):
        self.uploads.append(str(path))
        return f"https://cdn/upload-{len(self.uploads)}.png"

    def templates(self):
        return self.saved

    def get(self, path, hub=False):
        return []

    def posts(self, published=False, limit=25):
        return [{"id": 555, "slug": "live-post"}] * min(limit, getattr(self, "total", 1))

    def schedule_path(self, post_id):
        return f"/drafts/{post_id}/scheduled_release"

    @property
    def live(self):
        return json.loads(self.record["body"])

    @property
    def staging(self):
        return json.loads(self.record["draft_body"])


def call(client, *argv):
    args = cli.build_parser().parse_args([str(arg) for arg in argv])
    return getattr(cli, "cmd_" + args.command.replace("-", "_"))(client, args)


def refused(client, *argv):
    """The command stops, writes nothing, uploads nothing, and says why."""
    with pytest.raises(CLIError) as caught:
        call(client, *argv)
    assert client.writes == [] and client.uploads == []
    return str(caught.value)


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


# ---------------- 1. the live address ----------------

@pytest.mark.parametrize("command", [["push"], ["update", "--yes"]])
def test_a_changed_slug_never_moves_a_live_address(write, tmp_path, command):
    (tmp_path / "a.png").write_bytes(b"x")
    path = write("One.\n\n![](a.png)", HEAD.replace("live-post", "new-address"))
    client = Substack(doc(para("One.")))
    message = refused(client, command[0], path, *command[1:])
    assert "/p/live-post" in message and "substack set 555 --slug new-address --yes" in message


def test_a_draft_takes_a_changed_slug(write):
    client = Substack(staging=doc(para("One.")), published=False)
    path = write("One.")
    call(client, "push", path)
    write("One.", HEAD.replace("live-post", "new-address"))
    call(client, "push", path)
    assert client.record["slug"] == "new-address"


def test_set_moves_a_live_address_only_with_yes():
    client = Substack(doc(para("One.")))
    message = refused(client, "set", 555, "--slug", "new-address")
    assert "/p/live-post" in message and "--yes" in message
    call(client, "set", 555, "--slug", "new-address", "--yes")
    assert client.record["slug"] == "new-address"


def test_set_changes_a_draft_and_a_staging_title_without_asking(capsys):
    client = Substack(doc(para("One.")))
    call(client, "set", 555, "--title", "New")
    assert client.record["title"] == "Live Post"
    assert "live page" in capsys.readouterr().out
    draft = Substack(staging=doc(para("One.")), published=False)
    call(draft, "set", 555, "--slug", "new-address")
    assert draft.record["slug"] == "new-address"


def test_push_to_a_live_post_leaves_every_public_field_alone(write, tmp_path, capsys):
    (tmp_path / "c.png").write_bytes(b"x")
    head = HEAD.replace("id: 555", "id: 555\ncover: c.png\nsearch_engine_title: S")
    client = Substack(doc(para("One.")))
    call(client, "push", write("One. Two.", head), "--accept-losses")
    fields = {name for _, _, payload in client.writes for name in payload}
    assert fields == {"draft_title", "draft_subtitle", "draft_body"}
    assert client.live == doc(para("One."))
    assert "cover" in capsys.readouterr().out


# ---------------- 2. subscribe widgets and buttons ----------------

def test_update_keeps_buttons_when_no_template_supplies_them(write, capsys):
    live = doc(para("One."), SUBSCRIBE, para("Two."), BUTTON)
    client, path = Substack(live), write("One.\n\nTwo.")
    code, result = audit(client, path, capsys)
    assert code == 0 and result["preserved"] == {"subscribeWidget": 1, "ctaCaption": 1, "button": 1}
    call(client, "update", path, "--yes")
    assert client.live == live


def test_a_template_supplies_its_own_furniture_once(write, capsys):
    template = doc(SUBSCRIBE, BUTTON)
    client = Substack(doc(SUBSCRIBE, para("One."), BUTTON), template=template)
    path = write("One.")
    assert audit(client, path, capsys, "--template", "Standard")[0] == 0
    call(client, "update", path, "--yes", "--template", "Standard")
    assert client.live == doc(SUBSCRIBE, para("One."), BUTTON)


def test_a_button_the_template_lacks_is_kept_or_reported(write, capsys):
    client = Substack(doc(SUBSCRIBE, para("One."), BUTTON, BUTTON),
                      template=doc(SUBSCRIBE, BUTTON))
    code, result = audit(client, write("One."), capsys, "--template", "Standard")
    assert code == 0 and result["preserved"] == {"button": 1}


# ---------------- 3. commands that end in publish ----------------

def test_cover_without_a_hero_never_publishes_staging_edits(capsys):
    live = doc(para("Words."), image("https://cdn/later.png"))
    client = Substack(live, staging=doc(para("Words, unfinished.")),
                      draft_title="Unfinished title")
    message = refused(client, "cover", 555, "--image", "https://cdn/new.png", "--yes")
    assert "unfinished" in message and "--accept-losses" in message
    call(client, "cover", 555, "--image", "https://cdn/new.png", "--yes", "--accept-losses")
    assert client.live == live and client.record["title"] == "Live Post"
    assert client.record["cover_image"] == "https://cdn/new.png"


def test_cover_sends_the_live_text_every_time():
    live = doc(para("Words."))
    client = Substack(live)
    call(client, "cover", 555, "--image", "https://cdn/new.png", "--yes")
    sent = client.writes[0][2]
    assert json.loads(sent["draft_body"]) == live
    assert (sent["draft_title"], sent["draft_subtitle"]) == ("Live Post", "Sub")


def test_cover_on_a_draft_keeps_the_draft():
    client = Substack(staging=doc(para("Draft words.")), published=False)
    call(client, "cover", 555, "--image", "https://cdn/new.png", "--insert-hero", "--yes")
    assert client.staging == doc(image("https://cdn/new.png"), para("Draft words."))
    assert client.record["is_published"] is False


def test_unpublish_stops_when_the_draft_copy_lacks_live_words():
    client = Substack(doc(para("One."), para("Only live.")), staging=doc(para("One.")))
    message = refused(client, "unpublish", 555, "--yes")
    assert "Only live" in message and "--accept-losses" in message
    call(client, "unpublish", 555, "--yes", "--accept-losses")
    assert client.record["is_published"] is False


def test_update_names_staging_edits_it_would_replace(write):
    client = Substack(doc(para("One.")), staging=doc(para("One."), para("Typed in the editor.")))
    message = refused(client, "update", write("One."))
    assert "Typed in the editor" in message and "staging" in message


# ---------------- 4. a second push ----------------

def test_first_push_and_repeat_push_ask_nothing(write):
    client = Substack(published=False)
    path = write("One.\n\n- a\n- b", HEAD.replace("id: 555\n", ""))
    call(client, "push", path)
    assert "id: 555" in path.read_text(encoding="utf-8")
    call(client, "push", path)
    assert client.staging == doc(para("One."), items("a", "b"))


def test_an_edited_file_replaces_its_own_earlier_push(write):
    client = Substack(published=False)
    path = write("One.\n\nA sentence I drop.", HEAD.replace("id: 555\n", ""))
    call(client, "push", path)
    path.write_text(path.read_text(encoding="utf-8").replace("A sentence I drop.", "New."),
                    encoding="utf-8")
    call(client, "push", path)
    assert client.staging == doc(para("One."), para("New."))


@pytest.mark.parametrize("extra, words", [
    (para("Typed in the editor."), "Typed in the editor"),
    (image("https://cdn/b.png"), "image"),
    (VIDEO, "video"),
    (BUTTON, "button"),
])
def test_push_stops_when_staging_holds_what_the_file_lacks(write, extra, words):
    client = Substack(staging=doc(para("One."), extra), published=False)
    path = write("One.")
    message = refused(client, "push", path, "--no-preserve")
    assert words in message and "--accept-losses" in message
    call(client, "push", path, "--accept-losses", "--no-preserve")
    assert client.staging == doc(para("One."))


def test_push_stops_after_an_edit_in_the_editor(write):
    client = Substack(published=False)
    path = write("One.", HEAD.replace("id: 555\n", ""))
    call(client, "push", path)
    client.record["draft_body"] = json.dumps(doc(para("One."), para("Typed later.")))
    client.writes = []
    assert "Typed later" in refused(client, "push", path)


def test_push_stops_before_it_drops_a_title_or_a_subtitle(write):
    client = Substack(staging=doc(para("One.")), published=False,
                      draft_subtitle="Written in the editor")
    path = write("One.", HEAD.replace("subtitle: Sub\n", ""))
    assert "Written in the editor" in refused(client, "push", path)


# ---------------- 5 and 6. one comparison for audit, update and push ----------------

LOSSES = [
    (doc(para("One."), para("A live sentence.")), "One.", "A live sentence"),
    (doc(para("Thanks."), para("Many thanks. Thanks.")), "Many thanks. Thanks.", "Thanks"),
    (doc(para(text("a", "em"), " b ", text("a", "em"))), "*a* b a", "italic"),
    (doc(para("Old ", text("struck", "strikethrough"), " end.")), "Old struck end.",
     "strikethrough"),
    (doc(para("Some ", text("bold", "strong"), " words.")), "Some bold words.", "bold"),
    (doc(para(text("one two", "em"), " three")), "*one two three", "italic"),
    (doc(items("a", inner=items("b"))), "- a\n- b", "nested list"),
    (doc(items("a", "b", order=4)), "1. a\n2. b", "number"),
    (doc(para("One."), image("https://cdn/a.png")), "One.", "https://cdn/a.png"),
    (doc({"type": "heading", "attrs": {"level": 2}, "content": [text("One")]}), "One", "heading"),
    (doc(para({"type": "text", "text": "One", "marks": [
        {"type": "link", "attrs": {"href": "https://x.dev"}}]})), "One", "https://x.dev"),
]


@pytest.mark.parametrize("live, body, words", LOSSES)
def test_audit_and_update_name_the_same_loss(write, capsys, live, body, words):
    client, path = Substack(live), write(body)
    code, result = audit(client, path, capsys)
    assert code == 1 and result["clean"] is False
    assert any(words in line for line in result["losses"]), result["losses"]
    message = refused(client, "update", path)
    for line in result["losses"]:
        assert line in message


def test_audit_stays_clean_when_a_synced_file_only_adds(write, capsys):
    client = Substack(doc(para("One ", text("two", "strong"), "."), items("a", "b", order=3)))
    call(client, "update", write("One **two**.\n\n3. a\n4. b"), "--yes")
    code, result = audit(client, write("One **two**. More.\n\n3. a\n4. b\n5. c\n\nNew."), capsys)
    assert (code, result["losses"]) == (0, [])


def test_a_split_or_a_merged_paragraph_is_the_writers_own_edit(write, capsys):
    client = Substack(doc(para("One two. Three four."), para("Five."), para("Six.")))
    call(client, "update", write("One two. Three four.\n\nFive.\n\nSix."), "--yes")
    _, result = audit(client, write("One two.\n\nThree four.\n\nFive. Six."), capsys)
    assert result["losses"] == []


def test_audit_reports_a_changed_address_because_update_refuses_it(write, capsys):
    client = Substack(doc(para("One.")))
    code, result = audit(client, write("One.", HEAD.replace("live-post", "other")), capsys)
    assert code == 1 and "address" in result["problems"]


def test_audit_refuses_a_draft(write):
    client = Substack(staging=doc(para("One.")), published=False)
    assert "not published" in refused(client, "audit", write("One."))


# ---------------- 7. publish and schedule ----------------

def test_publish_refuses_a_live_post():
    message = refused(Substack(doc(para("One."))), "publish", 555, "--yes")
    assert "already" in message and "update" in message


@pytest.mark.parametrize("when", ["2020-01-09", "2020-01-09 09:00", "2020-01-09T09:00:00Z"])
def test_schedule_refuses_a_past_time(when):
    client = Substack(staging=doc(para("One.")), published=False)
    assert "past" in refused(client, "schedule", 555, "--at", when)


def test_schedule_accepts_a_future_time():
    client = Substack(staging=doc(para("One.")), published=False)
    call(client, "schedule", 555, "--at", "2999-01-09T09:00:00Z", "--no-email")
    assert client.writes[0][2]["trigger_at"] == "2999-01-09T09:00:00Z"


# ---------------- 8. pull ----------------

def test_pull_leaves_a_marker_for_each_widget_and_button(tmp_path, capsys, write):
    live = doc(para("One."), SUBSCRIBE, BUTTON, para("Two."))
    client = Substack(live)
    call(client, "pull", 555, "-o", tmp_path, "--no-images")
    source = (tmp_path / "live-post.md").read_text(encoding="utf-8")
    assert source.count("not representable in markdown: subscribeWidget -->") == 1
    assert source.count("not representable in markdown: button -->") == 1
    out = capsys.readouterr().out
    assert "1 x button" in out and "1 x subscribeWidget" in out
    call(client, "update", tmp_path / "live-post.md", "--yes")
    assert client.live == live


def test_pull_says_when_it_stops_before_the_last_post(tmp_path, capsys):
    client = Substack(doc(para("One.")))
    client.total = 4
    call(client, "pull", "--published", "--limit", 3, "-o", tmp_path, "--no-images")
    assert "stopped at 3 posts" in capsys.readouterr().out
    client.total = 3
    call(client, "pull", "--published", "--limit", 3, "-o", tmp_path, "--no-images")
    assert "stopped" not in capsys.readouterr().out


def test_pull_names_what_markdown_cannot_hold(tmp_path, capsys):
    client = Substack(doc(para("Old ", text("struck", "strikethrough"))))
    call(client, "pull", 555, "-o", tmp_path, "--no-images")
    assert "strikethrough" in capsys.readouterr().out


def test_pull_of_a_draft_saves_the_draft(tmp_path):
    client = Substack(staging=doc(para("Draft words.")), published=False)
    call(client, "pull", 555, "-o", tmp_path, "--no-images")
    assert "Draft words." in (tmp_path / "live-post.md").read_text(encoding="utf-8")


# ---------------- files on this computer ----------------

def test_render_never_writes_over_its_own_source(write):
    path = write("One.")
    with pytest.raises(CLIError):
        call(None, "render", path, "-o", path)
    assert "One." in path.read_text(encoding="utf-8")


def test_a_missing_cover_stops_a_push_before_any_upload(write, tmp_path):
    (tmp_path / "a.png").write_bytes(b"x")
    path = write("![](a.png)", HEAD.replace("id: 555", "id: 555\ncover: nope.png"))
    assert "cover not found" in refused(
        Substack(staging=doc(), published=False), "push", path)


def test_render_names_a_missing_cover(write, capsys):
    call(None, "render", write("One.", HEAD.replace("id: 555", "id: 555\ncover: nope.png")))
    assert "nope.png" in capsys.readouterr().err


# ---------------- the rest of the table in effects.py ----------------

def test_reading_commands_write_nothing(write, capsys):
    client = Substack(doc(para("One.")), template=doc(BUTTON))
    client.get = lambda path, hub=False: []
    path = write("One.")
    for argv in (["list"], ["get", 555], ["templates"], ["audit", path]):
        call(client, *argv)
    assert client.writes == [] and client.uploads == []


def test_init_and_doctor_write_nothing_to_substack(tmp_path, monkeypatch):
    client = Substack(doc(para("One.")))
    client.config.source = None
    client.whoami = lambda: (1, 2)
    client.publication = lambda: {"name": "X"}
    client.get = lambda path, hub=False: {"name": "A"}
    call(client, "doctor")
    monkeypatch.setattr(cli, "Client", lambda config: client)
    args = cli.build_parser().parse_args(["--config", str(tmp_path / "c.json"), "init",
                                          "--url", "https://x.substack.com", "--token", "t"])
    cli.cmd_init(None, args)
    assert (tmp_path / "c.json").is_file() and client.writes == []


def test_pull_keeps_a_file_that_exists(tmp_path):
    client = Substack(doc(para("One.")))
    (tmp_path / "live-post.md").write_text("mine", encoding="utf-8")
    call(client, "pull", 555, "-o", tmp_path, "--no-images")
    assert (tmp_path / "live-post.md").read_text(encoding="utf-8") == "mine"
    assert client.writes == []


def test_delete_refuses_a_live_post():
    assert "PUBLISHED" in refused(Substack(doc(para("One."))), "delete", 555)


def test_publish_needs_yes():
    client = Substack(staging=doc(para("One.")), published=False)
    assert "emails your subscribers" in refused(client, "publish", 555)
    call(client, "publish", 555, "--yes", "--no-email")
    assert client.writes[0][2]["send"] is False


def test_schedule_refuses_a_live_post():
    assert "already published" in refused(
        Substack(doc(para("One."))), "schedule", 555, "--at", "2999-01-09")


def test_unschedule_touches_only_the_release():
    client = Substack(staging=doc(para("One.")), published=False)
    client.get = lambda path, hub=False: [{"trigger_at": "2999"}]
    call(client, "unschedule", 555)
    assert client.writes == [("DELETE", "/drafts/555/scheduled_release", None)]


def test_note_dry_run_posts_nothing():
    client = Substack()
    call(client, "note", "Hello.", "--dry-run")
    assert client.writes == []


def test_note_delete_removes_one_note():
    client = Substack()
    client.get = lambda path, hub=False: {}
    call(client, "note-delete", 77)
    assert client.writes == [("DELETE", "/comment/77", None)]


def test_sitemap_writes_only_its_own_file(tmp_path, monkeypatch):
    monkeypatch.setattr(cli.sitemap, "collect", lambda url, log: [("One", "https://x/p/one")])
    client = Substack()
    call(client, "sitemap", "-o", tmp_path / "map.md")
    assert client.writes == [] and "One" in (tmp_path / "map.md").read_text(encoding="utf-8")
