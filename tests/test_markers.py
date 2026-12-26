"""`pull` writes a comment where a video or an embed stood. These tests follow that
comment through edit, audit, push, and update. A reader must never see it, and the block
it stands for must never vanish without a warning. The API is fake throughout."""
import json

import pytest

from substack_cli import cli, gate, posts
from substack_cli.errors import CLIError
from substack_cli.md2pm import Converter

HEAD = "---\ntitle: Live Post\nslug: live-post\nid: 555\n---\n\n"


def marker(kind):
    # The exact text version 1.2.0 wrote, because people already hold such files.
    return f"<!-- substack node not representable in markdown: {kind} -->"


def paragraph(text):
    return {"type": "paragraph", "content": [{"type": "text", "text": text}]}


def native(kind, name):
    return {"type": kind, "attrs": {"id": name}}


VIDEO = native("video", "v1")
TUBE_A, TUBE_B = native("youtube2", "a"), native("youtube2", "b")


def doc(*nodes):
    return {"type": "doc", "content": list(nodes)}


class FakeClient:
    """Holds one post the way Substack does, with a live copy and a staging copy."""

    def __init__(self, live, published=True, staging=None):
        self.record = {
            "id": 555, "is_published": published, "slug": "live-post", "title": "Live Post",
            "draft_title": "Live Post", "subtitle": None, "draft_subtitle": None,
            "cover_image": None, "audience": "everyone", "post_date": "2026-01-01T00:00:00Z",
            "email_sent_at": None, "body": json.dumps(live) if live else None,
            "draft_body": json.dumps(staging or live) if staging or live else None}
        self.sent = None
        self.user_id = 1

        class Cfg:
            publication_url = "https://x.substack.com"
            template = None
            source = None
            hub_session_token = None
        self.config = Cfg()

    def draft(self, post_id):
        return dict(self.record)

    def put(self, path, payload):
        gate.redeem(self, "PUT", path, payload)
        if "draft_body" in payload:
            self.sent = json.loads(payload["draft_body"])
            self.record["draft_body"] = payload["draft_body"]
        self.record.update({k: v for k, v in payload.items() if k == "slug"})
        return {}

    def post(self, path, payload=None, hub=False):
        gate.redeem(self, "POST", path, payload, hub)
        if path == "/drafts":
            self.sent = json.loads(payload["draft_body"])
            self.record.update({k: v for k, v in payload.items() if k != "slug"}, slug=None)
            return {"id": 555}
        self.record["body"] = self.record["draft_body"]
        return {}

    def upload_image(self, path):
        return "https://cdn/uploaded.png"

    def templates(self):
        return []


def run(client, command, path, *extra):
    args = cli.build_parser().parse_args([command, str(path), *extra])
    return getattr(cli, "cmd_" + command)(client, args)


def pull(client, folder):
    args = cli.build_parser().parse_args(["pull", "555", "-o", str(folder), "--no-images"])
    cli.cmd_pull(client, args)
    return folder / "live-post.md"


def write(tmp_path, body, head=HEAD):
    path = tmp_path / "post.md"
    path.write_text(head + body + "\n", encoding="utf-8")
    return path


def comments_in(body):
    return [text for text in (posts.node_text(node) for node in body["content"])
            if "<!--" in text]


# ---------------- the round trip ----------------

def test_pull_edit_update_keeps_the_video_and_hides_the_marker(tmp_path):
    live = doc(paragraph("One."), VIDEO, paragraph("Two."))
    client = FakeClient(live)
    path = pull(client, tmp_path)
    path.write_text(path.read_text(encoding="utf-8").replace("Two.", "Two, edited."),
                    encoding="utf-8")
    assert run(client, "audit", path) == 0
    run(client, "update", path, "--yes")
    assert client.sent == doc(paragraph("One."), VIDEO, paragraph("Two, edited."))


def test_an_untouched_round_trip_changes_nothing(tmp_path):
    live = doc(TUBE_A, paragraph("One."), TUBE_B, VIDEO, paragraph("Two."),
               native("twitter2", "t"))
    client = FakeClient(live)
    path = pull(client, tmp_path)
    for _ in range(2):
        run(client, "update", path, "--yes")
        assert client.sent == live


def test_the_marker_holds_the_place_when_the_text_before_it_is_rewritten(tmp_path):
    client = FakeClient(doc(paragraph("One."), VIDEO, paragraph("Two.")))
    path = pull(client, tmp_path)
    path.write_text(path.read_text(encoding="utf-8").replace("One.", "Rewritten."),
                    encoding="utf-8")
    run(client, "update", path, "--yes")
    assert client.sent == doc(paragraph("Rewritten."), VIDEO, paragraph("Two."))


def test_moving_the_marker_moves_the_block(tmp_path):
    client = FakeClient(doc(paragraph("One."), VIDEO, paragraph("Two.")))
    path = pull(client, tmp_path)
    path.write_text(HEAD + f"One.\n\nTwo.\n\n{marker('video')}\n", encoding="utf-8")
    run(client, "update", path, "--yes")
    assert client.sent == doc(paragraph("One."), paragraph("Two."), VIDEO)


def test_deleting_the_marker_still_keeps_the_block(tmp_path):
    # Version 1.2.0 told people to delete the line, so those files must stay safe.
    client = FakeClient(doc(paragraph("One."), VIDEO, paragraph("Two.")))
    path = write(tmp_path, "One.\n\nTwo.")
    run(client, "update", path, "--yes")
    assert client.sent == doc(paragraph("One."), VIDEO, paragraph("Two."))


def test_deleting_one_of_two_markers_does_not_swap_the_blocks(tmp_path):
    client = FakeClient(doc(paragraph("One."), TUBE_A, paragraph("Two."), TUBE_B))
    path = write(tmp_path, f"One.\n\nTwo.\n\n{marker('youtube2')}")
    run(client, "update", path, "--yes")
    assert client.sent == doc(paragraph("One."), TUBE_A, paragraph("Two."), TUBE_B)


def test_neighbouring_blocks_without_markers_keep_their_order():
    body = doc(paragraph("One."), TUBE_A, TUBE_B, VIDEO)
    out, lost = posts.place_natives(doc(paragraph("One.")), posts.extract_natives(body))
    assert out == body and lost == []


def test_no_preserve_drops_the_block_and_never_prints_the_marker(tmp_path, capsys):
    client = FakeClient(doc(paragraph("One."), VIDEO))
    path = write(tmp_path, f"One.\n\n{marker('video')}")
    run(client, "update", path, "--yes", "--no-preserve", "--accept-losses")
    assert client.sent == doc(paragraph("One."))
    assert "video block" in capsys.readouterr().out


# ---------------- markers in awkward places ----------------

@pytest.mark.parametrize("body", [
    "One.\n{m}\nTwo.",                # no blank lines, so it sat inside the paragraph
    "One. {m} Two.",
    "> {m}\n> quoted",
    "- one\n- {m}\n- two",
    "## Heading {m}",
    "{m} {m}",
    "<!--substack node not representable in markdown:   video-->",
])
def test_a_marker_never_becomes_text(body):
    out, report = Converter().convert(body.replace("{m}", marker("video")))
    assert "substack node" not in json.dumps(out)
    assert report.markers


def test_a_marker_between_two_lines_splits_the_paragraph():
    out, report = Converter().convert(f"One.\n{marker('video')}\nTwo.")
    assert out == doc(paragraph("One."), paragraph("Two."))
    assert [(m["kind"], m["index"]) for m in report.markers] == [("video", 1)]


def test_a_marker_inside_code_is_code():
    source = f"```html\n{marker('video')}\n```\n\nThe line `{marker('video')}` is a marker."
    out, report = Converter().convert(source)
    assert json.dumps(out).count("substack node") == 2
    assert report.markers == []


def test_a_failed_image_download_goes_back_by_its_address(tmp_path):
    line = "<!-- image failed to download: https://cdn/a.png -->"
    out, report = Converter().convert(f"One.\n\n{line}")
    assert out["content"][1] == {"type": "captionedImage", "content": [
        {"type": "image2", "attrs": {"src": "https://cdn/a.png"}}]}
    assert any("caption" in warning for warning in report.warnings)


# ---------------- nothing disappears in silence ----------------

def test_audit_fails_when_the_marked_block_is_not_on_the_live_page(tmp_path, capsys):
    client = FakeClient(doc(paragraph("One.")))
    path = write(tmp_path, f"One.\n\n{marker('video')}")
    assert run(client, "audit", path, "--json") == 1
    result = json.loads(capsys.readouterr().out)
    assert result["clean"] is False
    assert result["unmatched_markers"] == {"video": 1}


def test_update_stops_when_a_marker_matches_nothing(tmp_path):
    client = FakeClient(doc(paragraph("One.")))
    path = write(tmp_path, f"One.\n\n{marker('video')}")
    with pytest.raises(CLIError, match="--drop-block video"):
        run(client, "update", path, "--yes", "--accept-losses")
    run(client, "update", path, "--yes", "--drop-block", "video")
    assert client.sent == doc(paragraph("One."))


def test_a_nested_block_is_reported_even_beside_a_preserved_one(tmp_path, capsys):
    # One preserved video used to hide the loss of another one inside a quote.
    quote = {"type": "blockquote", "content": [paragraph("Q"), native("video", "v2")]}
    client = FakeClient(doc(paragraph("One."), VIDEO, quote))
    path = write(tmp_path, f"One.\n\n{marker('video')}\n\n> Q")
    assert run(client, "audit", path, "--json") == 1
    result = json.loads(capsys.readouterr().out)
    assert (result["preserved"], result["destroyed"]) == ({"video": 1}, {"video": 1})
    run(client, "update", path, "--yes", "--accept-losses")
    assert 'video block {"id": "v2"}' in capsys.readouterr().out


def test_push_puts_marked_blocks_back_from_the_copy_on_substack(tmp_path):
    client = FakeClient(doc(paragraph("One."), VIDEO, paragraph("Two.")))
    path = pull(client, tmp_path)
    path.write_text(path.read_text(encoding="utf-8").replace("Two.", "Two, edited."),
                    encoding="utf-8")
    run(client, "push", path)
    assert client.sent == doc(paragraph("One."), VIDEO, paragraph("Two, edited."))


def test_push_falls_back_to_the_live_copy_when_staging_lost_the_block(tmp_path):
    client = FakeClient(doc(paragraph("One."), VIDEO), staging=doc(paragraph("One.")))
    path = write(tmp_path, f"One.\n\n{marker('video')}")
    run(client, "push", path, "--accept-losses")
    assert client.sent == doc(paragraph("One."), VIDEO)


def test_push_makes_no_new_draft_while_a_block_is_missing(tmp_path):
    client = FakeClient(None, published=False)
    path = write(tmp_path, f"One.\n\n{marker('video')}",
                 head="---\ntitle: New\nslug: live-post\n---\n\n")
    with pytest.raises(CLIError, match="--drop-block video"):
        run(client, "push", path)
    run(client, "push", path, "--drop-block", "video")
    assert client.sent == doc(paragraph("One."))


def test_render_reports_the_marker_on_stderr_and_keeps_stdout_clean(tmp_path, capsys):
    path = write(tmp_path, f"One.\n\n{marker('video')}")
    run(None, "render", path)
    captured = capsys.readouterr()
    assert json.loads(captured.out) == doc(paragraph("One."))
    assert "1 x video" in captured.err


# ---------------- pullquotes, which pull writes as a quote ----------------

def test_a_pullquote_is_not_published_twice(tmp_path):
    pullquote = {"type": "pullquote", "content": [paragraph("Quote me.")]}
    live = doc(paragraph("One."), pullquote, paragraph("Two."))
    client = FakeClient(live)
    path = pull(client, tmp_path)
    assert "> Quote me." in path.read_text(encoding="utf-8")
    run(client, "update", path, "--yes")
    assert client.sent == live
