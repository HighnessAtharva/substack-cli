"""Patterns the checker used to miss. The clear ones now convert, the rest get a notice."""
import pytest

from substack_cli import cli
from substack_cli import frontmatter as fm
from substack_cli.md2pm import NOTICES, Converter, parse_inline, scan_notices
from substack_cli.pm2md import ImageStore, doc_to_markdown


def nodes(source):
    return Converter().convert(source)[0]["content"]


def kinds(source):
    return [node["type"] for node in nodes(source)]


def flat(source):
    """[(text, marks)] of the inline markdown."""
    return [(node["text"], "+".join(sorted(mark["type"] for mark in node.get("marks", []))))
            for node in parse_inline(source)]


# ---------------- converted, because standard Markdown is clear ----------------

@pytest.mark.parametrize("source, expected", [
    ("***both***", [("both", "bold+italic")]),
    ("**a *b***", [("a ", "bold"), ("b", "bold+italic")]),
    ("**a *b* c**", [("a ", "bold"), ("b", "bold+italic"), (" c", "bold")]),
    ("*a **b** c*", [("a ", "italic"), ("b", "bold+italic"), (" c", "italic")]),
    ("***a** b*", [("a", "bold+italic"), (" b", "italic")]),
    ("_a __b__ c_", [("a ", "italic"), ("b", "bold+italic"), (" c", "italic")]),
    ("3 * 4 and 5 * 6", [("3 * 4 and 5 * 6", "")]),
    ("2 ** 3 and 4 ** 5", [("2 ** 3 and 4 ** 5", "")]),
    ("**a*b**", [("a*b", "bold")]),
    ("**word **next", [("word ", "bold"), ("next", "")]),
    ("a** word** b", [("a", ""), (" word", "bold"), (" b", "")]),
    ("**a** and **b**", [("a", "bold"), (" and ", ""), ("b", "bold")]),
    ("``a`b``", [("a`b", "code")]),
    ("`` `x` ``", [("`x`", "code")]),
    ("``open`", [("``open`", "")]),
])
def test_emphasis_and_code(source, expected):
    assert flat(source) == expected


@pytest.mark.parametrize("source, href", [
    ("[a](https://x.org/wiki/Foo_(bar))", "https://x.org/wiki/Foo_(bar)"),
    ('[a](https://x.dev "A title")', "https://x.dev"),
    ("[a](https://x.dev/b(c)", "https://x.dev/b(c"),
])
def test_link_addresses(source, href):
    assert parse_inline(source)[0]["marks"][0]["attrs"]["href"] == href


def test_an_image_with_brackets_or_a_title():
    for source in ("![](https://x.dev/a_(1).png)", '![](https://x.dev/a_(1).png "T")'):
        assert nodes(source)[0]["content"][0]["attrs"]["src"] == "https://x.dev/a_(1).png"


@pytest.mark.parametrize("source", ["* * *", "- - -", "***", "---", "___", "_ _ _"])
def test_every_dividing_line(source):
    assert kinds(f"One.\n\n{source}\n\nTwo.") == ["paragraph", "horizontal_rule", "paragraph"]


@pytest.mark.parametrize("source", ["1) one\n2) two", "1. one\n2. two"])
def test_numbered_lists(source):
    assert kinds(source) == ["ordered_list"] and len(nodes(source)[0]["content"]) == 2
    assert "attrs" not in nodes(source)[0]


def test_a_list_keeps_its_start_number():
    out = nodes("1. one\n\n![](https://x/a.png)\n\n2. two\n3. three")
    assert out[2]["attrs"] == {"order": 2}


def test_plus_items_are_a_list():
    assert kinds("+ one\n+ two") == ["bullet_list"]


def test_a_longer_fence_holds_a_shorter_one():
    out = nodes("````md\n```js\nx\n```\n````\n\nAfter.")
    assert out[0]["content"][0]["text"] == "```js\nx\n```"
    assert out[0]["attrs"]["language"] == "md" and out[1]["type"] == "paragraph"


def test_three_ticks_on_one_line_are_inline_code():
    assert nodes("```x = 1```\n\nAfter.")[0]["content"][0]["marks"] == [{"type": "code"}]


def test_headings_with_closing_marks_or_an_underline():
    assert nodes("## Title ##")[0]["content"][0]["text"] == "Title"
    assert nodes("## C#")[0]["content"][0]["text"] == "C#"
    out = nodes("Title\n=====\nBody.")
    assert (out[0]["type"], out[0]["attrs"], out[1]["type"]) == ("heading", {"level": 1}, "paragraph")


def test_code_with_backticks_survives_pull():
    source = "``a`b`` and `` `c` ``\n\n````\n```\nx\n```\n````\n"
    doc, _ = Converter().convert(source)
    again = doc_to_markdown(doc, ImageStore(".", "x", enabled=False))
    assert Converter().convert(again)[0] == doc


def test_a_byte_order_mark_does_not_hide_the_frontmatter():
    fields, body = fm.split("\ufeff---\ntitle: T\n---\n\nBody.")
    assert (fields, body) == ({"title": "T"}, "Body.")
    assert fm.set_field("\ufeff---\ntitle: T\n---\n", "id", 5) == "\ufeff---\ntitle: T\nid: 5\n---\n"
    assert fm.split("\ufeffBody.") == ({}, "Body.")


@pytest.mark.parametrize("mark", [">", ">-", "|"])
def test_a_folded_title_is_read_whole(mark):
    fields, _ = fm.split(f"---\ntitle: {mark}\n  One long\n  title\nslug: a\n---\n")
    assert fields == {"title": "One long title", "slug": "a"}
    assert fm.split('---\ntitle: ">"\n---\n')[0] == {"title": ">"}
    assert fm.split(fm.dump({"title": ">"}))[0] == {"title": ">"}


# ---------------- a notice, because nothing standard says what to do ----------------

@pytest.mark.parametrize("source, kind", [
    ("> [!note] Title\n> Text", "callout"),
    ("Text %%private%% more", "obsidian_comment"),
    ("%%\nprivate\n%%", "obsidian_comment"),
    ("Filed as #writing/ideas today", "tag"),
    ("A line to link to. ^a1b2c3", "block_id"),
    ("![][image1]", "reference"),
    ("[image1]: <data:image/png;base64,AAAA>", "reference"),
    ("See [the docs][docs].", "reference"),
    ("Energy is $e = mc^2$ here", "math"),
    ("$$\nx\n$$", "math"),
    ("• one\n• two", "symbol_bullet"),
    ("Text.\n\n    x = 1\n    y = 2", "indented_code"),
    ("## Title {#my-id}", "heading_id"),
    ("one\\\ntwo", "backslash_break"),
    ("Term\n: What it means", "definition_list"),
    ("💡 A tip\n</aside>", "inline_html"),
    ("- [ ] a task", "task_list"),
    ("Go to https://x.dev now", "bare_url"),
    ("Look ![a](https://substackcdn.com/a.png) here", "image_in_text"),
    ('[a](https://x.dev "T")', "link_title"),
    ("Title\n---", "dash_heading"),
    ("#### Deep", "deep_heading"),
    ("- a\n  - b", "nested_list"),
    ("> a\n>\n> b", "quote_paragraphs"),
    ("one  \ntwo", "hard_break"),
    ("1. a\n\n1. b", "spaced_numbers"),
    ("| a | b |\n|---|---|\n| 1 | 2 |", "table"),
])
def test_each_pattern_gets_one_kind_of_notice(source, kind):
    assert {name for name, _, _ in scan_notices(source.split("\n"))} == {kind}


@pytest.mark.parametrize("source", [
    "It costs $5 and $6, or $5-$6.", "Tickers $AAPL and $MSFT.", "Issue #12 and C# and #fff.",
    "[a](https://x.dev/#top) and [b](#top)", "a[0][1] and x^2 and 100%", "One.\n\n---\n\nTwo.",
    "- a\n\n      still odd".split("\n")[0], "**A** \\ B", "1. a\n\n2. b", "* * *\n\n    ",
    "`#tag` `%%x%%` `$a$` `\\*`", "````\n```\n#tag\n````",
])
def test_ordinary_text_stays_quiet(source):
    assert scan_notices(source.split("\n")) == []


def test_every_kind_has_a_sentence_and_a_level():
    assert all(level in ("breaks", "changes") for _, _, level in NOTICES)
    assert len({kind for kind, _, _ in NOTICES}) == len(NOTICES)


def test_note_uses_the_same_inline_rules(capsys):
    cli.cmd_note(None, cli.build_parser().parse_args(["note", "3 * 4 * 5", "--dry-run"]))
    assert "3 * 4 * 5" in capsys.readouterr().out


def test_an_address_in_a_reference_list_is_one_notice():
    assert [kind for kind, _, _ in scan_notices(["[1]: https://x.dev"])] == ["reference"]
