"""Markdown that converts without an error and still reads wrong on the page."""
import json

import pytest

from substack_cli import cli
from substack_cli.md2pm import Converter, scan_notices


def notices(source):
    return Converter().convert(source)[1].notices


@pytest.mark.parametrize("source, words", [
    ("This is ~~old~~ new.", "1 strikethrough(s)"),
    ("A claim.[^1]\n\n[^1]: The source.", "1 footnote(s)"),
    ("- one\n  more of one\n- two", "1 list item(s)"),
    ("- one\nmore of one", "1 list item(s)"),
    ("1. one\n\n   a second paragraph\n2. two", "1 list item(s)"),
    ("- one\n\tmore of one", "1 list item(s)"),
    ("~~~js\nlet a = '~~x~~'\n~~~", "1 code block(s)"),
    ("Name | Count\n--- | ---\na | 1", "1 table(s)"),
    ("| Name | Count |\n|---|---|\na | 1", "1 table(s)"),
    ("Press <kbd>Esc", "1 HTML tag(s)"),
    ("Some words\n<b>in bold.", "1 HTML tag(s)"),
    ("Text <!-- a private remark -->", "1 HTML comment(s)"),
    ("See [[My Note]].", "1 [[wiki link]](s)"),
    ("![[shot.png]]", "1 [[wiki link]](s)"),
    ("This is ==marked== text.", "1 ==highlight==(s)"),
    ("![A caption](https://example.com/a.png)", "1 image(s) stay on another site"),
])
def test_each_pattern_is_named(source, words):
    found = notices(source)
    assert len(found) == 1 and words in found[0]


@pytest.mark.parametrize("source", [
    "- one\n- two\n\nA new paragraph.",
    "- one\n  - nested\n- two",
    "- one\n\n## Heading",
    "- one\n> a quote",
    "- one\n<!-- substack node not representable in markdown: video -->",
    "`~~code~~` and `[^1]`",
    "```\n~~x~~ [^1]\n- a\n  b\n```",
    "About ~5 and ~6.",
    "Run `<kbd>`, `[[a]]`, `==b==` and `<!-- c -->`.",
    "Use substack get <id> and List<String>.",
    "<div>dropped with a warning of its own</div>",
    "if a == b or b == c",
    "| a | b |\n|---|---|\n| 1 | 2 |\n\nEither x | y.",
    "![A caption](https://substackcdn.com/image/a.png)",
    "![A caption](https://substack-post-media.s3.amazonaws.com/public/images/a.png)",
])
def test_ordinary_markdown_raises_no_notice(source):
    assert notices(source) == []


def test_line_numbers_and_two_footnotes():
    source = "One.[^1] Two.[^2]\n\n[^1]: First.\n[^2]: Second.\n\n==x=="
    assert scan_notices(source.split("\n")) == [
        ("footnote", 1, "[^1]"), ("footnote", 1, "[^2]"), ("highlight", 6, "==x==")]


def test_render_prints_notices_on_stderr_and_only_json_on_stdout(tmp_path, capsys):
    path = tmp_path / "post.md"
    path.write_text("~~old~~\n", encoding="utf-8")
    cli.cmd_render(None, cli.build_parser().parse_args(["render", str(path)]))
    captured = capsys.readouterr()
    assert json.loads(captured.out)["type"] == "doc"
    assert "strikethrough" in captured.err


def test_a_notice_is_not_a_conversion_warning():
    # `audit` fails on warnings. A stray ~~ loses nothing, so it must not block an update.
    assert Converter().convert("~~old~~")[1].warnings == []
