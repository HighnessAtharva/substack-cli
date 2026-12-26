"""A pulled file converts back to the post it came from, block by block, marks included.

One test puts each punctuation mark in each place of each kind of block. A second one builds
random posts out of the same marks. Each random post is also pulled, given one typo fix and
written back, and then only the typo may differ.

RANDOM_POSTS sets the number of random posts, and RANDOM_SEED sets the first seed.
"""
import contextlib
import io
import json
import os
import random

import pytest
from test_safety import call, doc, para
from test_threeway import Post

from substack_cli import compare
from substack_cli.errors import CLIError
from substack_cli.md2pm import Converter
from substack_cli.pm2md import ImageStore, doc_to_markdown

MARKS = "!\"#$%&'()*+,-./:;<=>?@[\\]^_`{|}~"
POSTS = int(os.environ.get("RANDOM_POSTS", "400"))
SEED = int(os.environ.get("RANDOM_SEED", "0"))


def said(value, *marks, href=None):
    node = {"type": "text", "text": value}
    kinds = [{"type": mark} for mark in marks]
    if href:
        kinds.append({"type": "link", "attrs": {"href": href}})
    return dict(node, marks=kinds) if kinds else node


def item_list(kind, *lines):
    return {"type": kind, "content": [
        {"type": "list_item", "content": [{"type": "paragraph", "content": line}]}
        for line in lines]}


def picture(children):
    return {"type": "captionedImage", "content": [
        {"type": "image2", "attrs": {"src": "https://cdn/a.png"}},
        {"type": "caption", "content": children}]}


def rendered(body):
    markdown = doc_to_markdown(body, ImageStore(".", "x", enabled=False))
    return markdown, Converter().convert(markdown)[0]


def same(body):
    markdown, made = rendered(body)
    one, two = [[compare.canon(node) for node in compare.blocks(half)] for half in (made, body)]
    return one == two, markdown


PLACES = ("{}word next", "wo{}rd next", "word{} next", "word {}next", "a word {} next",
          "word next{}", "word next {}", "{} word next", "{}", "{}{}word{}{} next",
          "{}one{} and {}two{}", "5{}3{}2", "word {}{}{} next", "{}{}{}", "\\{}word\\{} next",
          "one{} {}two", "https://x.dev/a{}b", "1{} word", "{}[word](https://x.dev)")
HOLDERS = {
    "paragraph": lambda t: para(t),
    "bold": lambda t: para("Go ", said(t, "strong"), " on"),
    "italic": lambda t: para("Go ", said(t, "em"), " on"),
    "bold italic": lambda t: para("Go ", said(t, "strong", "em"), " on"),
    "between marks": lambda t: para(said("Go", "strong"), f" {t} ", said("on", "em")),
    "link words": lambda t: para("Go ", said(t, href="https://x.dev/a"), " on"),
    "bold link": lambda t: para("Go ", said(t, "strong", href="https://x.dev/a"), " on"),
    "code": lambda t: para("Go ", said(t, "code"), " on"),
    "bullet": lambda t: item_list("bullet_list", [said("one")], [said(t)], [said("three")]),
    "number": lambda t: item_list("ordered_list", [said(t)], [said("two")]),
    "quote": lambda t: {"type": "blockquote", "content": [para(t)]},
    "heading": lambda t: {"type": "heading", "attrs": {"level": 2}, "content": [said(t)]},
    "code block": lambda t: {"type": "code_block", "content": [said(f"{t}\n  {t}\n\n{t}")]},
    "caption": lambda t: picture([said(t)]),
}


@pytest.mark.parametrize("holder", HOLDERS)
def test_every_mark_in_every_place_reads_back(holder):
    failed = []
    for mark in MARKS:
        for place in PLACES:
            words = place.replace("{}", mark)
            for body in (doc(HOLDERS[holder](words)),
                         doc(para("Above."), HOLDERS[holder](words), para("Under."))):
                fine, markdown = same(body)
                if not fine:
                    failed.append((words, markdown))
    assert not failed, f"{len(failed)}: {failed[:8]}"


@pytest.mark.parametrize("mark", MARKS)
def test_every_mark_in_a_link_address_reads_back(mark):
    for href in (f"https://x.dev/a{mark}b", f"https://x.dev/{mark}", f"https://x.dev/{mark}a{mark}b",
                 f"https://x.dev/a?b={mark}{mark}c", f"https://x.dev/({mark})"):
        fine, markdown = same(doc(para("Go ", said("there", href=href), " now")))
        assert fine, markdown


@pytest.mark.parametrize("words", [
    "Call __init__ here", "5*3*2", "C:\\new\\*.txt", "a <!-- note --> b",
    "<!-- substack node not representable in markdown: paywall -->", "<b>word</b>",
    "[a](b)", "![a](b)", "---", "***", "| a | b |", "# word #", "1. word", "1986. A year",
    "Word\u00a0and\u00a0word", "a\nb", "=====", "```", "~~word~~", "\\", "\\\\", "* word",
    "+ word", "snake_case_name and _private", "[^1]", "> word"])
def test_words_that_look_like_markdown_stay_words(words):
    for holder in HOLDERS:
        fine, markdown = same(doc(HOLDERS[holder](words)))
        assert fine, (holder, markdown)


def test_an_ordinary_post_gains_no_backslash():
    body = doc(para("It cost $5, or 3 * 4. Is snake_case fine? Yes: (see [1]) & more - really!"),
               item_list("bullet_list", [said("C# and C++")], [said("50% of 10^6")]))
    fine, markdown = same(body)
    assert fine and "\\" not in markdown, markdown


# ---------------- random posts ----------------

class Author:
    def __init__(self, seed):
        self.dice, self.count = random.Random(seed), 0

    def words(self, most=5):
        """Words with marks at the start, in the middle and at the end."""
        dice, out = self.dice, []
        for _ in range(dice.randint(1, most)):
            word = dice.choice(["word", "a", "One", "42", "x", "naïve", "日本", "I'm"])
            for _ in range(dice.choice([0, 0, 1, 1, 2, 3])):
                at = dice.choice([0, len(word), dice.randint(0, len(word))])
                mark = dice.choice(MARKS + "**__``[]\\\\") * dice.choice([1, 1, 1, 2, 3])
                word = word[:at] + mark + word[at:]
            out.append(word if dice.random() < 0.9 else dice.choice(MARKS))
        return " ".join(out)

    def line(self):
        dice, out = self.dice, []
        for at in range(dice.choice([1, 1, 2, 3, 4])):
            marks = dice.choice([(), (), (), ("strong",), ("em",), ("code",), ("strong", "em")])
            href = None
            if dice.random() < 0.15:
                href = "https://x.dev/" + "".join(dice.choice("ab/" + MARKS) for _ in range(4))
            out += ([said(" ")] if at and dice.random() < 0.8 else []) \
                + [said(self.words(3), *marks, href=href)]
        return out

    def block(self):
        dice = self.dice
        kind = dice.choice(["paragraph"] * 5 + ["heading", "bullet_list", "ordered_list",
                                                "blockquote", "code_block", "picture"])
        if kind == "paragraph":
            return {"type": kind, "content": self.line()}
        if kind == "heading":
            return {"type": kind, "attrs": {"level": dice.randint(1, 3)}, "content": self.line()}
        if kind == "blockquote":
            return {"type": kind, "content": [{"type": "paragraph", "content": self.line()}]}
        if kind == "code_block":
            return {"type": kind, "content": [said("\n".join(self.words() for _ in range(3)))]}
        if kind == "picture":
            return picture(self.line())
        return item_list(kind, *[self.line() for _ in range(dice.randint(1, 3))])


def bare_words(node):
    return compare.words_of(node)


def play(seed, folder):
    """Pull a random post, fix one typo, write it back. Returns what happened."""
    author = Author(seed)
    blocks = [author.block() for _ in range(author.dice.randint(1, 5))]
    at = author.dice.randrange(len(blocks))
    target = {"type": "paragraph", "content": [said("Fix this tpyo now. ")] + author.line()}
    blocks.insert(at, target)
    body = doc(*blocks)
    client = Post(body)
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        call(client, "pull", 555, "-o", folder, "--no-images", "--force")
    path = folder / "live-post.md"
    source = path.read_text(encoding="utf-8")
    _, made = rendered(body)
    faithful = [compare.canon(node) for node in compare.blocks(made)] \
        == [compare.canon(node) for node in compare.blocks(body)]
    told = "Markdown cannot hold" in out.getvalue()
    assert faithful or told, f"seed {seed}: pull changes the post and says nothing\n{source}\n{body}"
    assert "tpyo" in source, source
    path.write_text(source.replace("tpyo", "typo", 1), encoding="utf-8")
    client.writes = []
    wanted = json.loads(json.dumps(body).replace("tpyo", "typo"))
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            call(client, "update", path, "--yes")
    except CLIError as stop:
        assert not faithful and client.writes == [], f"seed {seed}: a false stop\n{stop}\n{source}"
        return "stopped"
    assert not compare.distance(client.live, wanted), \
        f"seed {seed}: the update changed more than the typo\n{source}\n{client.live}\n{wanted}"
    return "exact" if faithful else "kept whole"


def test_random_posts_survive_a_pull_and_a_typo_fix(tmp_path):
    tally = {}
    for seed in range(SEED, SEED + POSTS):
        result = play(seed, tmp_path)
        tally[result] = tally.get(result, 0) + 1
    print(f"\n{POSTS} random posts: {tally}")
    assert tally["exact"] > POSTS * 0.9, tally
