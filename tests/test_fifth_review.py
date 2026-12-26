"""What a fifth reviewer broke: a typed paywall line, short paid sentences, moved pictures,
an emailed address, and edits beside things that Markdown cannot hold."""
# ruff: noqa: F811
import io
import json

import pytest
from PIL import Image
from test_safety import call, doc, image, items, para, refused, text
from test_threeway import PAID, PAYWALL, Post, audit, pulled, write  # noqa: F401

MARK = "<!-- substack node not representable in markdown: {} -->"
WALL = MARK.format("paywall")
FREE = doc(para("Free intro."), para("More free words."))
FLAGS = ("--accept-losses", "--make-free", "Paid words here", "--no-preserve", "--no-images",
         "--allow-block", "paywall")


# ---------------- 1. a typed marker line ----------------

def test_a_typed_paywall_line_never_publishes_paid_text(pulled, capsys):
    client = Post(FREE)
    path, edit = pulled(client)
    edit("More free words.", f"More free words.\n\n{WALL}\n\nPaid words here.")
    code, result = audit(client, path, capsys)
    assert code == 1 and result["blockers"]
    for command in (["update", path, "--yes"], ["push", path]):
        for flags in ((), FLAGS, FLAGS + ("--drop-block", "paywall")):
            said = refused(client, *command, *flags)
            assert "paywall" in said and "More" in said, said
    assert client.live == FREE


def test_a_typed_paywall_line_stops_a_new_file_before_the_draft_exists(write):
    client = Post(published=False)
    path = write(f"Free.\n\n{WALL}\n\nPaid words here.", "---\ntitle: New\nslug: new-post\n---\n\n")
    for flags in ((), FLAGS, ("--drop-block", "paywall")):
        assert "paywall" in refused(client, "push", path, *flags)
    assert client.writes == []


@pytest.mark.parametrize("line", [f"Words. {WALL}", f"- one\n- {WALL}\n- two", f"> {WALL}",
                                  f"## Title {WALL}"])
def test_a_paywall_marker_inside_other_text_stops_too(write, line):
    client = Post(FREE)
    path = write(f"Free intro.\n\n{line}\n\nPaid words here.")
    assert "paywall" in refused(client, "push", path, "--accept-losses")


def test_a_second_paywall_line_stops(pulled):
    client = Post(PAID)
    path, edit = pulled(client)
    edit("Free intro.", f"Free intro.\n\n{WALL}\n\nNew paid words.")
    assert "paywall" in refused(client, "update", path, "--yes", "--accept-losses")


@pytest.mark.parametrize("line", ["<!-- paywall -->", "<!-- Paywall starts here -->",
                                  MARK.format("Paywall")])
def test_a_paywall_line_in_other_words_stops_too(write, line):
    client = Post(FREE)
    path = write(f"Free intro.\n\n{line}\n\nPaid words here.")
    assert "paywall" in refused(client, "push", path, "--accept-losses")


def test_the_paywall_of_a_template_answers_no_typed_line(write):
    template = doc(para("Hello."), {"type": "subscribeWidget"}, PAYWALL)
    client = Post(published=False, template=template)
    path = write(f"Free.\n\n{WALL}\n\nPaid words.", "---\ntitle: New\nslug: new-post\n---\n\n")
    assert "paywall" in refused(client, "push", path, "--template", "Standard")


def test_a_paywall_line_never_goes_into_a_note():
    client = Post(FREE)
    assert "paywall" in refused(client, "note", f"Free.\n\n{WALL}\n\nPaid.")


def test_the_paywall_line_works_once_substack_has_the_paywall(pulled):
    client = Post(PAID)
    path, edit = pulled(client)
    edit("costs money.", "costs money.\n\nMore paid words.")
    call(client, "update", path, "--yes")
    assert client.live["content"][1] == PAYWALL


def test_another_typed_marker_line_stops_unless_drop_block_names_it(pulled):
    client = Post(FREE)
    path, edit = pulled(client)
    edit("More free words.", "More free words.\n\n" + MARK.format("video"))
    said = refused(client, "update", path, "--yes", "--accept-losses")
    assert "video" in said and "--drop-block video" in said
    assert "video" in refused(client, "push", path)
    call(client, "update", path, "--yes", "--drop-block", "video")
    assert client.live == FREE


def test_drop_block_takes_a_typed_line_out_of_a_new_file(write):
    client = Post(published=False)
    head = "---\ntitle: New\nslug: new-post\n---\n\n"
    path = write("Hello.\n\n" + MARK.format("video"), head)
    assert "video" in refused(client, "push", path)
    call(client, "push", path, "--drop-block", "video")
    assert client.staging == doc(para("Hello."))


# ---------------- 2. short paid sentences ----------------

@pytest.mark.parametrize("secret", ["The answer is 42.", "Sell Apple now.", "Buy gold.",
                                    "Thank you all for reading.", "Wait until May."])
@pytest.mark.parametrize("place", ["own", "inside", "subtitle"])
def test_a_short_paid_sentence_never_goes_free(pulled, secret, place):
    body = doc(para("Free intro."), PAYWALL, para(f"Some long paid words stand here. {secret}"),
               para("The end of the paid part."))
    client = Post(body)
    path, edit = pulled(client)
    if place == "own":
        edit("Free intro.", f"Free intro.\n\n{secret}")
    elif place == "inside":
        edit("Free intro.", f"Free intro. {secret} More free words.")
    else:
        edit("subtitle: Sub", f"subtitle: {secret}")
    said = refused(client, "update", path, "--yes", "--accept-losses")
    assert "PAID TEXT" in said and secret.split()[0] in said


def test_a_stock_sentence_that_was_free_before_stays_quiet(pulled):
    thanks = "Thank you for reading."
    client = Post(doc(para("Intro."), para(thanks), PAYWALL, para("Paid part."), para(thanks)))
    path, edit = pulled(client)
    edit("Intro.", "Intro, longer now.")
    call(client, "update", path, "--yes")


def test_a_heading_with_stock_words_stays_quiet(pulled):
    title = {"type": "heading", "attrs": {"level": 2}, "content": [text("Summary")]}
    client = Post(doc(para("Intro."), PAYWALL, title, para("Paid part.")))
    path, edit = pulled(client)
    edit("Intro.", "Intro.\n\n## Summary\n\nIt is short.")
    call(client, "update", path, "--yes")


# ---------------- 3. a paid picture ----------------

def png(shade=40, size=(64, 48)):
    out = io.BytesIO()
    picture = Image.new("RGB", (64, 48), (shade, 90, 200))
    picture.paste((250, 250, 250), (8, 8, 30, 30))
    picture.resize(size).save(out, "PNG")
    return out.getvalue()


@pytest.fixture()
def wire(monkeypatch):
    """What Substack's image server holds. An address that is missing cannot be read."""
    held = {}

    def answer(request, timeout):
        return io.BytesIO(held[request.full_url])
    monkeypatch.setattr("urllib.request.urlopen", answer)
    return held


SHOWN_PAID = doc(para("Free intro."), PAYWALL, para("Paid."), image("https://cdn/p.png"))


@pytest.mark.parametrize("saved_copy", [True, False])
@pytest.mark.parametrize("again", [png(), png(size=(128, 96))])
def test_a_paid_picture_moved_above_the_paywall_stops(tmp_path, wire, private_state, saved_copy,
                                                      again):
    """A picture that goes up again gets a new address, so the content decides."""
    wire["https://cdn/p.png"] = png()
    client = Post(SHOWN_PAID)
    call(client, "pull", 555, "-o", tmp_path)
    if not saved_copy:                  # a second computer has none
        for one in private_state.glob("*.json"):
            one.unlink()
    path = tmp_path / "live-post.md"
    (tmp_path / "copy.png").write_bytes(again)
    path.write_text(path.read_text(encoding="utf-8").replace(
        "Free intro.", "Free intro.\n\n![](copy.png)"), encoding="utf-8")
    for command in (["update", path, "--yes"], ["push", path]):
        said = refused(client, *command, "--accept-losses")
        assert "PAID TEXT" in said and "https://cdn/p.png" in said, said
    call(client, "update", path, "--yes", "--accept-losses", "--make-free", "https://cdn/p.png")


def test_a_new_picture_goes_up_beside_a_paid_one(tmp_path, wire, pulled):
    wire["https://cdn/p.png"] = png()
    client = Post(SHOWN_PAID)
    path, edit = pulled(client)
    (path.parent / "new.png").write_bytes(png(shade=220))
    edit("Free intro.", "Free intro.\n\n![](new.png)")
    call(client, "update", path, "--yes")
    assert len(client.uploads) == 1


def test_a_paid_picture_that_cannot_be_read_stops(wire, pulled):
    client = Post(SHOWN_PAID)
    path, edit = pulled(client)
    (path.parent / "new.png").write_bytes(png())
    edit("Free intro.", "Free intro.\n\n![](new.png)")
    assert "could not read a paid picture" in refused(client, "update", path, "--yes",
                                                      "--accept-losses")


def test_a_paid_picture_never_becomes_the_cover(tmp_path, wire):
    wire["https://cdn/p.png"] = png()
    (tmp_path / "copy.png").write_bytes(png())
    client = Post(SHOWN_PAID, cover_image=None)
    assert "https://cdn/p.png" in refused(client, "cover", 555, "--image", tmp_path / "copy.png",
                                          "--yes", "--accept-losses")


# ---------------- 5. the address in an email ----------------

def test_an_emailed_draft_keeps_its_address(pulled):
    client = Post(staging=FREE, published=False, email_sent_at="2026-02-01T00:00:00Z")
    path, edit = pulled(client)
    edit("slug: live-post", "slug: other-post")
    said = refused(client, "push", path, "--accept-losses")
    assert "email" in said and "live-post" in said and "substack set 555 --slug other-post" in said


def test_set_moves_an_emailed_address_only_with_yes():
    client = Post(staging=FREE, published=False, email_sent_at="2026-02-01T00:00:00Z")
    assert "email" in refused(client, "set", 555, "--slug", "other-post")
    call(client, "set", 555, "--slug", "other-post", "--yes")
    assert client.record["slug"] == "other-post"


def test_a_new_slug_from_the_file_is_not_blamed_on_substack(pulled, capsys):
    client = Post(staging=FREE, published=False)
    path, edit = pulled(client)
    edit("slug: live-post", "slug: other-post")
    call(client, "push", path)
    said = capsys.readouterr().out
    assert "Substack set the slug" not in said
    assert "'live-post'" in said and "'other-post'" in said
    assert client.record["slug"] == "other-post"


# ---------------- 6. edits that carry the rest over ----------------

def shown(src, caption=None, **attrs):
    node = {"type": "captionedImage", "content": [
        {"type": "image2", "attrs": dict(attrs, src=src)}]}
    if caption:
        node["content"].append({"type": "caption", "content": [text(caption)]})
    return node


@pytest.mark.parametrize("old, new", [("[First words]", "[Better words]"), ("[First words]", "[]")])
def test_a_caption_edit_keeps_alt_text_and_size(pulled, old, new):
    facts = {"alt": "A chart", "resizeWidth": 400, "imageSize": "large", "width": 9, "height": 9}
    client = Post(doc(para("Hi."), shown("https://cdn/a.png", "First words", **facts)))
    path, edit = pulled(client)
    edit(old, new)
    call(client, "update", path, "--yes")
    caption = new.strip("[]") or None
    assert client.live["content"][1] == shown("https://cdn/a.png", caption, **facts)
    call(client, "update", path, "--yes")
    assert client.live["content"][1] == shown("https://cdn/a.png", caption, **facts)


@pytest.mark.parametrize("inner", [[para("A wrod to remember.")], [text("A wrod to remember.")]])
def test_a_typo_in_a_pull_quote_keeps_the_pull_quote(pulled, inner):
    quote = {"type": "pullquote", "attrs": {"align": "center"}, "content": inner}
    client = Post(doc(para("Hi."), quote, para("Bye.")))
    path, edit = pulled(client)
    edit("wrod", "word")
    call(client, "update", path, "--yes")
    wanted = json.loads(json.dumps(quote).replace("wrod", "word"))
    assert client.live == doc(para("Hi."), wanted, para("Bye."))


# ---------------- 7. what Markdown cannot hold ----------------

NOTE = {"type": "footnoteAnchor", "attrs": {"number": 1}}
BREAK = {"type": "hard_break"}


@pytest.mark.parametrize("node", [
    para("A wrod with a note", NOTE, " and more words."),
    para("A wrod that is ", text("struck", "strikethrough"), " out here."),
    para("A wrod before a break", BREAK, "and the next line."),
    items("A wrod in a list", "two", inner=items("inner one", "inner two")),
])
def test_an_edit_markdown_cannot_hold_points_to_substack(pulled, node):
    client = Post(doc(para("Hi."), node, para("Bye.")))
    path, edit = pulled(client)
    edit("wrod", "word")
    said = refused(client, "update", path, "--yes")
    assert "Substack's editor" in said and "pull" in said
    assert "Copy what you want to keep into the file" not in said
    edit("word", "wrod")
    edit("Bye.", "Bye now.")
    call(client, "update", path, "--yes")
    assert client.live == doc(para("Hi."), node, para("Bye now."))


# ---------------- 8. a file that cannot be written ----------------

def test_a_read_only_file_stops_before_the_draft_is_created(write):
    client = Post(published=False)
    path = write("Hello.", "---\ntitle: New\nslug: new-post\n---\n\n")
    path.chmod(0o444)
    try:
        said = refused(client, "push", path)
    finally:
        path.chmod(0o644)
    assert "write" in said and client.writes == []


# ---------------- 9. an audit says what `update` does ----------------

def test_an_audit_says_when_update_goes_on(pulled, capsys):
    client = Post(FREE)
    path, edit = pulled(client)
    edit("More free words.", "More free words.\n\n<div>box</div>")
    assert call(client, "audit", path) == 1
    assert "goes on" in capsys.readouterr().out
    call(client, "update", path, "--yes")
    edit("Free intro.", f"Free intro.\n\n{MARK.format('video')}")
    assert call(client, "audit", path) == 1
    assert "`update` stops on stopped" in capsys.readouterr().out.replace("\n", " ")
