"""One gate stands in front of every write, and each break that led to it stays closed.

The fakes and the real client both ask the gate for a permit, so a command that sends a
write around the gate fails here. The numbered groups repeat what a reviewer broke.
"""
import ast
import json
import os
import stat
from pathlib import Path

import pytest
from test_safety import VIDEO, call, doc, image, items, para, refused, text
from test_threeway import PAID, PAYWALL, Post, audit, pulled, write  # noqa: F401

from substack_cli import api, compare, gate, tables
from substack_cli import frontmatter as fm
from substack_cli.errors import CLIError

AT = "2999-01-09T09:00:00Z"
MARK = "<!-- substack node not representable in markdown: {} -->"
PACKAGE = Path(gate.__file__).parent


def draft(*nodes, **fields):
    return Post(staging=doc(*(nodes or [para("One.")])), published=False, **fields)


def long(count=60, stem="word"):
    return " ".join(f"{stem}{at}" for at in range(count)) + "."


# ---------------- the gate itself ----------------

@pytest.fixture()
def wire(monkeypatch):
    """The real client, with a network that counts every request."""
    class Config:
        base = publication_url = "https://x.substack.com"
        session_token = hub_session_token = "t"
        publication_id = user_id = 1
    sent = []

    def answer(request, timeout):
        import io
        sent.append((request.get_method(), request.full_url))
        return io.BytesIO(b"{}")
    monkeypatch.setattr(api.urllib.request, "urlopen", answer)
    return api.Client(Config()), sent


@pytest.mark.parametrize("method, args", [
    ("put", ("/drafts/555", {"draft_title": "x"})), ("post", ("/drafts", {})),
    ("post", ("/drafts/555/publish", {"send": True})), ("delete", ("/drafts/555",)),
    ("post", ("/image", {})), ("post", ("/comment/feed", {})),
    ("request", ("PATCH", "/drafts/555", {}))])
def test_a_write_without_the_gate_never_leaves_this_computer(wire, method, args):
    client, sent = wire
    with pytest.raises(gate.Ungated):
        getattr(client, method)(*args)
    assert sent == []


def test_a_permit_covers_one_exact_request(wire):
    client, sent = wire
    gate.allow(client, gate.Step("PUT", "/drafts/555", {"draft_title": "x"}))
    with pytest.raises(gate.Ungated):
        client.put("/drafts/555", {"draft_title": "y"})
    gate.allow(client, gate.Step("PUT", "/drafts/555", {"draft_title": "x"}))
    client.put("/drafts/555", {"draft_title": "x"})
    with pytest.raises(gate.Ungated):
        client.put("/drafts/555", {"draft_title": "x"})
    assert len(sent) == 1


def test_only_the_gate_calls_a_write():
    """No other module may name a write, so a new command has to go through the gate."""
    found = []
    for path in sorted(PACKAGE.glob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
                continue
            name = node.func.attr
            owner = getattr(node.func.value, "id", getattr(node.func.value, "attr", ""))
            if (name in ("put", "post", "delete", "request") and owner in ("client", "self")) \
                    or (name in ("allow", "fire") and owner == "gate"):
                found.append((path.name, name))
    assert {name for name, _ in found} == {"api.py", "gate.py"}, found
    assert {call for name, call in found if name == "api.py"} == {"request"}


def test_a_request_that_the_gate_cannot_read_stops():
    with pytest.raises(CLIError, match="does not know"):
        gate.send(draft(), [gate.Step("POST", "/drafts/555/something", {})])


def test_a_post_request_needs_the_post_it_was_built_from():
    client = draft()
    with pytest.raises(CLIError, match="Nothing was sent"):
        gate.send(client, [gate.Step("PUT", "/drafts/555", {"draft_title": "x"})])
    assert client.writes == []


@pytest.mark.parametrize("payload, words", [
    ({"audience": "only_paid"}, "audience"), ({"slug": "other"}, "address"),
    ({"draft_title": ""}, "title"), ({"slug": "Not A Slug"}, "slug"),
    ({"draft_body": json.dumps({"type": "doc", "content": []})}, "empty"),
    ({"draft_subtitle": "The secret recipe costs money"}, "secret recipe")])
def test_the_gate_reads_the_request_and_not_the_command(payload, words):
    """A command with a fault still cannot send this."""
    from substack_cli import posts
    client = Post(PAID)
    with pytest.raises(CLIError) as caught:
        gate.send(client, [gate.Step("PUT", "/drafts/555", payload)], posts.Post(client, 555))
    assert words in str(caught.value) and client.writes == []


def test_a_release_or_an_email_that_no_command_asked_for_stops():
    from substack_cli import posts
    client = draft()
    for step in (gate.Step("POST", "/drafts/555/publish", {"send": True}),
                 gate.Step("POST", "/drafts/555/scheduled_release", {
                     "trigger_at": AT, "post_audience": "everyone",
                     "email_audience": "everyone"}, True)):
        with pytest.raises(CLIError, match="email"):
            gate.send(client, [step], posts.Post(client, 555))
    assert client.writes == []


# ---------------- 1. the audience of a release ----------------

AUDIENCES = ("everyone", "only_paid", "founding")


@pytest.mark.parametrize("flags", [[], ["--no-email"], ["--audience", "same"]])
@pytest.mark.parametrize("audience", AUDIENCES)
def test_schedule_follows_the_audience_of_the_draft(audience, flags, capsys):
    client = draft(audience=audience)
    call(client, "schedule", 555, "--at", AT, *[audience if f == "same" else f for f in flags])
    sent = client.writes[-1][2]
    assert sent["post_audience"] == audience
    assert sent["email_audience"] == (None if "--no-email" in flags else audience)
    out = capsys.readouterr().out
    assert f"readers  {audience}" in out
    assert ("email    nobody" if "--no-email" in flags else f"email    {audience}") in out


def test_schedule_prints_both_groups_before_it_sends(capsys):
    client = draft(audience="only_paid")
    seen = []
    real = client.post
    client.post = lambda *a, **k: (seen.append(capsys.readouterr().out), real(*a, **k))[1]
    call(client, "schedule", 555, "--at", AT)
    assert "readers  only_paid" in seen[0] and "email    only_paid" in seen[0]


@pytest.mark.parametrize("email", [[], ["--no-email"]])
@pytest.mark.parametrize("mine, theirs", [(a, b) for a in AUDIENCES for b in AUDIENCES if a != b])
def test_schedule_stops_when_the_flag_and_the_draft_differ(mine, theirs, email):
    message = refused(draft(audience=theirs), "schedule", 555, "--at", AT, "--audience", mine,
                      *email)
    assert mine in message and theirs in message


@pytest.mark.parametrize("audience", [None, "only_free", "something"])
def test_schedule_stops_on_an_audience_it_cannot_name(audience):
    assert "audience" in refused(draft(audience=audience), "schedule", 555, "--at", AT)


def test_the_old_name_for_founding_members_still_works():
    client = draft(audience="founding")
    call(client, "schedule", 555, "--at", AT, "--audience", "only_founding")
    assert client.writes[-1][2]["post_audience"] == "founding"


@pytest.mark.parametrize("said, sent", [("only_paid", "only_paid"), ("founding", "founding"),
                                        ("only_founding", "founding"), ("", "everyone")])
def test_a_new_draft_gets_the_audience_in_the_file(write, said, sent):  # noqa: F811
    client = draft()
    call(client, "push", write("One.", f"---\ntitle: T\nslug: s\naudience: {said}\n---\n\n"))
    assert client.writes[0][2]["audience"] == sent


def test_a_new_draft_with_an_unknown_audience_stops(write):  # noqa: F811
    message = refused(draft(), "push", write("One.", "---\ntitle: T\nslug: s\naudience: paid\n---\n\n"))
    assert "only_paid" in message


# ---------------- 2. comments and values that cannot be read ----------------

@pytest.mark.parametrize("line, value", [
    ("555 # my post", "555"), ('"555" # my post', "555"), ("'555'   # x", "555"),
    ("a#b", "a#b"), ('"a # b"', "a # b"), ('"a # b" # c', "a # b"), ("# only a comment", ""),
    ("it's # x", "it's"), ("'it''s'", "it's"), (r'"say \"hi\""', 'say "hi"'),
    ("https://x.dev/#top", "https://x.dev/#top"), ('"Hi" he said', '"Hi" he said'),
    ("a\t# tab", "a")])
def test_a_comment_ends_a_value_the_way_yaml_ends_it(line, value):
    assert fm.split(f"---\nid: {line}\n---\n\nbody")[0]["id"] == value


@pytest.mark.parametrize("value", ["Weekly #12", 'He said "yes"', '"Quoted" title', "a: b", "x\\y: z",
                                   "- dash", "? q", "ends:", "`tick`", "it's", "'one'", "@me", "# h"])
def test_every_value_survives_a_dump(value):
    assert fm.split(fm.dump({"title": value}) + "\nbody")[0]["title"] == value


@pytest.mark.parametrize("command", [["push"], ["update", "--yes"]])
def test_a_commented_id_still_names_the_post(write, command):  # noqa: F811
    client = Post(doc(para("One.")))
    path = write("One.", "---\ntitle: Live Post\nsubtitle: Sub\nslug: live-post # x\n"
                         "id: 555 # my post\n---\n\n")
    call(client, command[0], path, *command[1:])
    assert not [w for w in client.writes if w[1] == "/drafts"]
    assert "id: 555 # my post" in path.read_text(encoding="utf-8")


@pytest.mark.parametrize("line", ["id: 555x", "id: post 555", "id: 5.55", "id: [555]", "id: -5",
                                  "id: 555#x", " id: 555", "\"id\": 555", "id: 0"])
def test_an_unreadable_id_never_makes_a_new_draft(write, line):  # noqa: F811
    path = write("One.", f"---\ntitle: T\nslug: s\n{line}\n---\n\n")
    assert "id" in refused(draft(), "push", path)


def test_front_matter_without_an_end_never_makes_a_new_draft(write):  # noqa: F811
    path = write("One.", "---\ntitle: T\nslug: s\nid: 555\n\n")
    assert "---" in refused(draft(), "push", path)


def test_an_empty_id_line_is_a_new_draft(write):  # noqa: F811
    client = draft()
    path = write("One.", "---\ntitle: T\nslug: s\nid: # comes later\n---\n\n")
    call(client, "push", path)
    assert "id: 555" in path.read_text(encoding="utf-8")


def test_a_title_that_a_comment_cut_stops(write):  # noqa: F811
    client = Post(doc(para("One.")), title="Weekly #12", draft_title="Weekly #12")
    path = write("One.", "---\ntitle: Weekly #12\nsubtitle: Sub\nslug: live-post\nid: 555\n---\n\n")
    message = refused(client, "update", path, "--yes", "--accept-losses")
    assert 'title: "Weekly #12"' in message


# ---------------- 3. an emptied file and a large drop ----------------

@pytest.mark.parametrize("left", ["", "\n\n", "<!-- nothing -->", "---"])
def test_an_emptied_file_never_blanks_a_post(pulled, capsys, left):  # noqa: F811
    client = Post(doc(para("One."), para("Two.")))
    path, edit = pulled(client)
    edit("One.\n\nTwo.", left)
    code, result = audit(client, path, capsys)
    assert code == 1 and result["clean"] is False
    for command in (["update", path, "--yes"], ["push", path]):
        assert "empty" in refused(client, *command, "--accept-losses")


def test_a_post_with_only_a_video_is_not_empty(pulled):  # noqa: F811
    client = Post(doc(para("One."), VIDEO))
    path, edit = pulled(client)
    edit("One.\n\n", "")
    call(client, "update", path, "--yes")
    assert client.live == doc(VIDEO)
    call(client, "update", path, "--yes")


def test_an_emptied_paid_post_with_its_paywall_line_stops(pulled):  # noqa: F811
    client = Post(doc(para("One."), PAYWALL, para("Two.")))
    path, edit = pulled(client)
    edit("One.", "")
    edit("Two.", "")
    assert "empty" in refused(client, "update", path, "--yes", "--accept-losses")


def test_an_emptied_photo_post_stops_too(pulled):  # noqa: F811
    client = Post(doc(image("https://cdn/a.png"), image("https://cdn/b.png")))
    path, edit = pulled(client)
    edit("![](https://cdn/a.png)", "")
    edit("![](https://cdn/b.png)", "")
    assert "empty" in refused(client, "update", path, "--yes", "--accept-losses")


def test_a_large_drop_asks_first(pulled, capsys):  # noqa: F811
    client = Post(doc(para("Start here."), para(long()), para(long(60, "more"))))
    path, edit = pulled(client)
    edit(long(), "")
    edit(long(60, "more"), "")
    assert audit(client, path, capsys)[0] == 1
    message = refused(client, "update", path, "--yes")
    assert "more than half" in message and "--accept-losses" in message
    call(client, "update", path, "--yes", "--accept-losses")
    assert client.live == doc(para("Start here."))


@pytest.mark.parametrize("flags", [[], ["--yes"]])
def test_update_always_lists_what_it_removes(pulled, capsys, flags):  # noqa: F811
    client = Post(doc(para("One."), para("Two is gone."), para("Three.")))
    path, edit = pulled(client)
    edit("Two is gone.\n\n", "")
    code, result = audit(client, path, capsys)
    assert code == 0 and "Two is gone" in result["removed"][0]
    if flags:
        call(client, "update", path, *flags)
        assert "Two is gone" in capsys.readouterr().out
    else:
        assert "Two is gone" in refused(client, "update", path)


def test_a_removed_subtitle_is_listed(pulled, capsys):  # noqa: F811
    client = Post(doc(para("One.")))
    path, edit = pulled(client)
    edit("subtitle: Sub\n", "")
    call(client, "update", path, "--yes")
    assert "subtitle" in capsys.readouterr().out


# ---------------- 4. one name, one piece ----------------

TWICE = doc(para("Free intro."), PAYWALL, para("This is the first hidden trick for bakers."),
            para("This is the second hidden trick for cooks."))


def test_one_name_never_frees_two_paid_paragraphs(pulled):  # noqa: F811
    client = Post(TWICE)
    path, edit = pulled(client)
    edit(MARK.format("paywall") + "\n\n", "")
    path.write_text(path.read_text(encoding="utf-8") + "\n" + MARK.format("paywall") + "\n",
                    encoding="utf-8")
    message = refused(client, "update", path, "--yes", "--make-free", "This is the")
    assert "matches 2" in message
    names = [line.split('--make-free "')[1].split('"')[0] for line in message.splitlines()
             if '--make-free "' in line]
    assert len(names) == 2
    call(client, "update", path, "--yes", *[a for n in names for a in ("--make-free", n)])
    assert client.live["content"][-1] == PAYWALL


def test_a_name_that_matches_nothing_stops(pulled):  # noqa: F811
    client = Post(PAID)
    path, _ = pulled(client)
    assert "matches nothing" in refused(client, "update", path, "--yes", "--make-free",
                                        "Some other words")


# ---------------- 5. links and public fields ----------------

def link(href, words="Get it"):
    return {"type": "text", "text": words, "marks": [{"type": "link", "attrs": {"href": href}}]}


LINKED = doc(para("Free intro."), PAYWALL, para("Paid: ", link("https://files.dev/book.zip?k=1")),
             para("The secret recipe costs money."), image("https://cdn/paid.png"))


@pytest.mark.parametrize("new", ["Free [intro](https://files.dev/book.zip?k=1).",
                                 "Free intro http://files.dev/book.zip?k=1#top",
                                 "Free [intro](https://files.dev/book.zip?k=1&utm_source=x)."])
def test_a_paid_link_in_free_text_stops(pulled, new):  # noqa: F811
    client = Post(LINKED)
    path, edit = pulled(client)
    edit("Free intro.", new)
    message = refused(client, "update", path, "--yes", "--accept-losses")
    assert "files.dev/book.zip" in message and "PAID" in message
    call(client, "update", path, "--yes", "--make-free", "https://files.dev/book.zip?k=1")


def test_a_free_button_with_a_paid_link_is_caught():
    before = doc(para("Free."), PAYWALL, para(link("https://files.dev/book.zip")))
    after = doc(para("Free."), {"type": "button", "attrs": {"url": "https://files.dev/book.zip"}},
                PAYWALL, para(link("https://files.dev/book.zip")))
    assert compare.paid_to_free(before, after)


def test_a_link_to_a_home_page_is_no_secret():
    before = doc(para("Free."), PAYWALL, para(link("https://github.com/")))
    assert compare.paid_to_free(before, doc(para("Free. ", link("https://github.com")), PAYWALL,
                                            para(link("https://github.com/")))) == []


@pytest.mark.parametrize("field, value", [
    ("subtitle", "The secret recipe costs money."), ("title", "The secret recipe costs money"),
    ("search_engine_title", "The secret recipe costs money"),
    ("search_engine_description", "Read this. The secret recipe costs money, friends."),
    ("cover_image", "https://cdn/paid.png")])
def test_paid_text_in_a_public_field_stops(pulled, field, value):  # noqa: F811
    client = Post(LINKED)
    path, _ = pulled(client)
    path.write_text(fm.set_field(path.read_text(encoding="utf-8"), field, value),
                    encoding="utf-8")
    message = refused(client, "update", path, "--yes", "--accept-losses")
    assert "PAID" in message


@pytest.mark.parametrize("flag", ["--title", "--subtitle"])
def test_set_never_shows_paid_text(flag):
    message = refused(Post(LINKED), "set", 555, flag, "The secret recipe costs money")
    assert "PAID" in message and "--make-free" not in message


def test_a_post_for_paid_readers_keeps_its_text_out_of_the_subtitle(pulled):  # noqa: F811
    client = Post(doc(para("The secret recipe costs money.")), audience="only_paid")
    path, edit = pulled(client)
    edit("subtitle: Sub", "subtitle: The secret recipe costs money")
    assert "PAID" in refused(client, "update", path, "--yes")


# ---------------- 6. the slug, and 7. the title ----------------

@pytest.mark.parametrize("slug", ["My New Post!", "a b", "UP", "-x", "a--b", "x/y"])
@pytest.mark.parametrize("client", [Post(doc(para("One."))), draft()], ids=["live", "draft"])
def test_set_takes_only_a_slug_that_works(client, slug):
    assert "my-post-url" in refused(client, "set", 555, f"--slug={slug}", "--yes")


def test_a_deleted_title_line_never_renames_a_post(pulled, capsys):  # noqa: F811
    client = Post(doc(para("One.")))
    path, edit = pulled(client)
    edit("title: Live Post\n", "")
    assert audit(client, path, capsys)[0] == 1
    for command in (["update", path, "--yes"], ["push", path]):
        assert "title: Live Post" in refused(client, *command, "--accept-losses")


def test_a_new_file_without_a_title_still_takes_its_name(write):  # noqa: F811
    client = draft()
    path = write("One.", "---\nslug: s\n---\n\n")
    call(client, "push", path)
    assert client.record["draft_title"] == "post"
    call(client, "push", path)


# ---------------- 8. private pictures of tables ----------------

@pytest.mark.skipif(os.name == "nt", reason="Windows has no such modes")
def test_a_rendered_table_is_private(tmp_path, monkeypatch):
    pytest.importorskip("PIL")
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    folder = tmp_path / "substack-cli" / "tables"
    folder.mkdir(parents=True, mode=0o755)
    old = folder / "table-old.png"
    old.write_bytes(b"x")
    old.chmod(0o644)
    png = tables.table_png([["a", "b"], ["1", "2"]])
    for path, mode in ((png, 0o600), (old, 0o600), (folder, 0o700)):
        assert stat.S_IMODE(path.stat().st_mode) == mode, path


# ---------------- 9. free text that only looks paid ----------------

STOCK = doc(para("Free intro."), PAYWALL, {"type": "heading", "attrs": {"level": 2},
            "content": [text("Notes")]}, para("Thanks for subscribing everyone"),
            para("The secret recipe costs money."), para("See you next week!"))


@pytest.mark.parametrize("new", [
    "## Notes", "Thank you for reading, and see you next week everyone!", "Here are some notes for everyone who is reading this week."])
def test_a_stock_phrase_is_no_leak(pulled, new):  # noqa: F811
    client = Post(STOCK)
    path, edit = pulled(client)
    edit("Free intro.", f"Free intro.\n\n{new}")
    call(client, "update", path, "--yes")


@pytest.mark.parametrize("new", ["Thanks for subscribing everyone", "See you next week!",
                                 "Thanks for subscribing, everyone!"])
def test_a_stock_sentence_that_was_never_free_stops(pulled, new):  # noqa: F811
    """No list of stock words may excuse a complete paid sentence."""
    client = Post(STOCK)
    path, edit = pulled(client)
    edit("Free intro.", f"Free intro.\n\n{new}")
    assert "PAID" in refused(client, "update", path, "--yes", "--accept-losses")


@pytest.mark.parametrize("new", [
    "The secret recipe costs money.", "I said that the secret recipe costs money, so buy it.",
    "THE SECRET RECIPE COSTS MONEY", "The secret recipe costs more money."])
def test_a_real_leak_still_stops_beside_the_stock_phrases(pulled, new):  # noqa: F811
    client = Post(doc(para("Thanks for subscribing everyone"), *STOCK["content"]))
    path, edit = pulled(client)
    edit("Free intro.", f"Free intro.\n\n{new}")
    message = refused(client, "update", path, "--yes", "--accept-losses")
    assert "secret recipe" in message and "Thanks" not in message.split("PAID")[1]


@pytest.mark.parametrize("short", ["Use code SAVE20", "Call Maria Lopez", "+44 20 7946 0958"])
def test_a_short_paid_line_that_moves_up_is_a_leak(pulled, short):  # noqa: F811
    client = Post(doc(para("Free intro."), PAYWALL, para(short), para("More paid words follow.")))
    path, edit = pulled(client)
    edit(f"{short}\n\n", "")
    edit("Free intro.", f"Free intro.\n\n{short}")
    assert short in refused(client, "update", path, "--yes", "--accept-losses")


# ---------------- 10. one new picture ----------------

def test_a_swapped_picture_asks_nothing(pulled):  # noqa: F811
    old = {"type": "captionedImage", "content": [{"type": "image2", "attrs": {
        "src": "https://cdn/old.png", "height": 800, "width": 1200, "bytes": 5555,
        "type": "image/png", "topImage": True, "belowTheFold": False, "resizeWidth": 500,
        "internalRedirect": "https://x"}}]}
    client = Post(doc(para("One."), old, para("Two.")))
    path, edit = pulled(client)
    edit("https://cdn/old.png", "https://cdn/new.png")
    call(client, "update", path, "--yes")
    assert client.live["content"][1]["content"][0]["attrs"]["src"] == "https://cdn/new.png"


def test_an_untouched_picture_keeps_its_size(pulled):  # noqa: F811
    old = {"type": "captionedImage", "content": [{"type": "image2", "attrs": {
        "src": "https://cdn/old.png", "height": 800, "bytes": 5555}}]}
    client = Post(doc(para("One."), old))
    path, edit = pulled(client)
    edit("One.", "Two.")
    call(client, "update", path, "--yes")
    assert client.live["content"][1] == old


# ---------------- 11. one block goes, the paywall stays ----------------

SHOW = doc(para("Free intro."), VIDEO, para("Middle."), PAYWALL,
           para("The secret recipe costs money."))


def test_one_named_block_goes(pulled, capsys):  # noqa: F811
    client = Post(SHOW)
    path, edit = pulled(client)
    edit(MARK.format("video") + "\n\n", "")
    for command in (["update", path, "--yes"], ["push", path]):
        assert "--drop-block video" in refused(client, *command, "--accept-losses")
    call(client, "update", path, "--yes", "--drop-block", "video")
    assert client.live == doc(*[n for n in SHOW["content"] if n != VIDEO])
    assert "video" in capsys.readouterr().out


def test_a_block_goes_with_the_text_around_it(pulled):  # noqa: F811
    client = Post(SHOW)
    path, edit = pulled(client)
    edit("Free intro.\n\n" + MARK.format("video") + "\n\nMiddle.", "New start.")
    call(client, "update", path, "--yes", "--drop-block", "video")
    assert [node["type"] for node in client.live["content"]] == ["paragraph", "paywall", "paragraph"]


def test_two_blocks_of_a_kind_need_a_number(pulled):  # noqa: F811
    other = {"type": "video", "attrs": {"id": "v2"}}
    client = Post(doc(para("One."), VIDEO, para("Two."), other))
    path, edit = pulled(client)
    edit("One.\n\n" + MARK.format("video"), "One.")
    edit("\n\n" + MARK.format("video"), "\n\n" + MARK.format("video") + "\n")
    message = refused(client, "update", path, "--yes", "--drop-block", "video")
    assert "video:1" in message and "video:2" in message
    call(client, "update", path, "--yes", "--drop-block", "video:1")
    assert client.live == doc(para("One."), para("Two."), other)


def test_a_dropped_block_goes_even_when_its_marker_stays(pulled):  # noqa: F811
    client = Post(SHOW)
    path, _ = pulled(client)
    call(client, "update", path, "--yes", "--drop-block", "video")
    assert VIDEO not in client.live["content"]


def test_no_flag_takes_the_paywall_along(pulled):  # noqa: F811
    client = Post(SHOW)
    path, _ = pulled(client)
    call(client, "update", path, "--yes", "--no-preserve")
    assert client.live == doc(*[n for n in SHOW["content"] if n != VIDEO])
    client = Post(SHOW)
    path.write_text(path.read_text(encoding="utf-8").replace(MARK.format("paywall"), ""),
                    encoding="utf-8")
    for flags in (["--no-preserve"], ["--drop-block", "video"]):
        assert "paywall" in refused(client, "update", path, "--yes", "--accept-losses", *flags)


def test_the_paywall_goes_only_by_name_and_with_every_piece_named(pulled):  # noqa: F811
    client = Post(SHOW)
    path, edit = pulled(client)
    edit(MARK.format("paywall") + "\n\n", "")
    assert "PAID" in refused(client, "update", path, "--yes", "--drop-block", "paywall",
                             "--accept-losses")
    call(client, "update", path, "--yes", "--drop-block", "paywall", "--make-free",
         "The secret recipe")
    assert PAYWALL not in client.live["content"]


def test_a_name_for_a_block_that_is_not_there_stops(pulled):  # noqa: F811
    client = Post(SHOW)
    path, _ = pulled(client)
    assert "poll" in refused(client, "update", path, "--yes", "--drop-block", "poll")


# ---------------- 12. a stop names only commands that work ----------------

def test_a_stop_offers_accept_losses_only_where_it_helps(pulled):  # noqa: F811
    client = Post(PAID)
    path, edit = pulled(client)
    edit("Free intro.", "Free intro. The secret recipe costs money, friends.")
    for flags in ([], ["--yes"]):
        assert "--accept-losses" not in refused(client, "update", path, *flags)
    client.edit(live=doc(para("Free intro. Typo."), *PAID["content"][1:]))
    message = refused(client, "update", path, "--yes")
    assert "Typo" in message and "--accept-losses" in message
    assert "--accept-losses does not pass the first" in message


def test_the_flags_in_a_stop_message_work(pulled, capsys):  # noqa: F811
    client = Post(SHOW)
    path, edit = pulled(client)
    edit(MARK.format("video") + "\n\n", "")
    edit(MARK.format("paywall") + "\n\nThe secret recipe costs money.",
         "The secret recipe costs money.\n\n" + MARK.format("paywall"))
    edit("Middle.", "Center.")
    client.edit(live=doc(*SHOW["content"], para("Added on Substack.")))
    import re
    flags = []
    for _ in range(5):
        try:
            call(client, "update", path, "--yes", *flags)
            break
        except CLIError as stop:
            said = str(stop)
            found = [["--drop-block", name] for name in re.findall(r"--drop-block (\S+)", said)] \
                + [["--make-free", name] for name in re.findall(r'--make-free "(.+?)"', said)]
            if "--accept-losses" in said:
                found.append(["--accept-losses"])
            new = [f for f in found if f not in flags_seen(flags)]
            assert new, said
            flags += new[0]
    assert client.writes


def flags_seen(flags):
    out, at = [], 0
    while at < len(flags):
        step = 1 if flags[at] == "--accept-losses" else 2
        out.append(flags[at:at + step])
        at += step
    return out


# ---------------- 13. nested lists ----------------

def test_a_typo_in_a_nested_list_reads_well(pulled):  # noqa: F811
    nested = items("First point here", "Second point here", inner=items("Inner teh point"))
    client = Post(doc(para("One."), nested))
    path, edit = pulled(client)
    edit("teh", "the")
    message = refused(client, "update", path, "--yes")
    lines = [line for line in message.splitlines() if line.startswith("  ")]
    assert len(lines) <= 2, message
    assert "nested list" in message and "_" not in " ".join(lines) and "{" not in message, message


@pytest.mark.parametrize("node", [
    items("First", "Second", inner=items("Inner one", "Inner two")),
    items("First", "Second", order=1, inner=items("Inner one")),
    {"type": "bullet_list", "content": [{"type": "list_item", "content": [
        para("A point."), para("Its second paragraph.")]}]}], ids=["nested", "mixed", "loose"])
def test_a_list_that_nobody_touched_asks_nothing(pulled, node):  # noqa: F811
    client = Post(doc(para("One."), node, para("End.")))
    path, edit = pulled(client)
    call(client, "update", path, "--yes")
    edit("One.", "Uno.")
    call(client, "update", path, "--yes")
    assert client.live == doc(para("Uno."), node, para("End."))


# ---------------- 18. the cover and the autolink ----------------

def test_cover_dry_run_needs_the_picture(tmp_path):
    client = Post(doc(image("https://cdn/a.png")))
    assert "not found" in refused(client, "cover", 555, "--image", tmp_path / "no.png",
                                   "--dry-run")


@pytest.mark.parametrize("source, words", [
    ("<https://x.dev/a> is new.", "<https://x.dev/a> is new."),
    ("Read <https://x.dev/a> now.", "Read <https://x.dev/a> now."),
    ("<https://x.dev/a>", "<https://x.dev/a>"), ("<me@x.dev> wrote.", "<me@x.dev> wrote."),
    ("<div>gone</div>", None), ("<my-tag a='b:c@d'>gone", None)])
def test_an_address_in_angle_brackets_stays(source, words):
    from substack_cli.md2pm import Converter
    made, _ = Converter().convert(source)
    assert [compare.words_of(node) for node in made["content"]] == ([words] if words else [])
