"""Markdown to ProseMirror, the document format Substack's editor stores.

Supported: headings (h1 to h3, deeper levels clamp), paragraphs, bold, italic,
inline code, links, nested marks, images with captions from alt text, fenced
code blocks with a language, blockquotes, bullet and ordered lists with their
start number, horizontal rules, and markdown tables rendered to a PNG.

A backslash in front of a punctuation mark makes that mark plain text, as in \\*. `pull`
writes one wherever the words of a post would otherwise read as Markdown.

Deliberately unsupported, and warned about rather than mangled: raw HTML, which
Substack renders as literal visible text.

The comments `pull` leaves where a video or an embed stood are never published.
Their positions go into the report, so the real block can be put back there.
"""
import re

from . import tables

# Alt text that means "no caption was written", so it is not published as one.
PLACEHOLDER_ALT = {"", "alt text", "image", "img", "screenshot", "diagram"}

# Inline code opens and closes with the same number of backticks.
CODE = r"(?<!`)(?P<tick>`+)(?!`)[^\n]+?(?<!`)(?P=tick)(?!`)"
CODE_SPAN = re.compile(CODE)

# An escaped mark travels through the converter as one of the 32 code points that Unicode
# reserves for use inside a program. So no pattern can read it as Markdown.
PUNCTUATION = "!\"#$%&'()*+,-./:;<=>?@[\\]^_`{|}~"
ESCAPED = re.compile(r"(?P<code>" + CODE + r")|\\(?P<mark>[!-/:-@\[-`{-~])")
HIDDEN = {mark: chr(0xFDD0 + at) for at, mark in enumerate(PUNCTUATION)}
PLAIN = {ord(hidden): mark for mark, hidden in HIDDEN.items()}
TYPED = {ord(hidden): "\\" + mark for mark, hidden in HIDDEN.items()}


def hide(line):
    """The line with each escaped mark hidden from the patterns. Inline code stays."""
    return ESCAPED.sub(lambda found: found.group("code") or HIDDEN[found.group("mark")], line)


def plain(text):
    """The text a reader sees, with each hidden mark back and its backslash gone."""
    return text.translate(PLAIN)


def typed(text):
    """The text as the writer typed it, backslashes included."""
    return text.translate(TYPED)


# One pair of round brackets may sit inside an address, as in a Wikipedia link.
ADDRESS = r"(?:[^()]|\([^()]*\))+|[^\)]+"

# The words of a link. A `]` inside inline code does not end them.
LABEL = r"(?:`[^`]*`|[^\]`]|`(?![^`]*`))*"

# Stars with a space on both sides open nothing, so `3 * 4 * 5` stays arithmetic. A space
# on one side is allowed, because files from older versions of `pull` hold `**word **`.
# Each kind of star may hold one level of the other, as in **a *b* c**.
INLINE = re.compile(
    r"(?P<code>" + CODE + r")"
    r"|(?P<link>\[" + LABEL + r"\]\((?:" + ADDRESS + r")\))"
    r"|(?P<italic>(?:(?<![\s*])\*|\*(?!\s))(?:[^*]|\*\*(?![\s*])[^*]+\*\*)+\*)"
    r"|(?P<bold>(?:(?<![\s*])\*\*|\*\*(?!\s))(?!\*)"
    r"(?:[^*]|\*(?![\s*])[^*]*[^\s*]\*|\*(?=\s))+\*\*"
    r"|(?:(?<![\s*])\*\*|\*\*(?!\s))[^\n]+?\*\*)"
    r"|(?P<boldu>(?<!\w)__(?!\s)[^\n]+?__(?!\w))"
    r"|(?P<italicu>(?<!\w)_(?![\s_])(?:[^_\n]|__(?![\s_])[^_\n]+__)+_(?!\w))")

LINK_PARTS = re.compile(r"\[(" + LABEL + r")\]\((.+)\)$", re.DOTALL)
LINK_TITLE = re.compile(r"^(\S+)\s+(?:\"[^\"]*\"|'[^']*')\s*$")
# A caption may hold a link, as in ![Photo by [Ann](https://x.dev)](a.png).
IMAGE_LINE = re.compile(r"^!\[((?:[^\[\]]|\[[^\[\]]*\])*)\]\((" + ADDRESS + r")\)\s*$")
HEADING = re.compile(r"^(#{1,6})\s+(.*?)(?:\s+#+)?\s*$")
UNDERLINE = re.compile(r"^={2,}$")
RULE = re.compile(r"^(?P<rule>[-*_])(?:[ \t]*(?P=rule)){2,}$")
FENCE = re.compile(r"^(`{3,})([^`]*)$")
# An address in angle brackets, such as <https://x.dev>, is text and no tag.
HTML_TAG = re.compile(r"^<(?!(?:[a-zA-Z][a-zA-Z0-9+.-]+:|[^\s<>@]+@)[^\s<>]*>)"
                      r"(/?)([a-zA-Z][a-zA-Z0-9]*)\b[^>]*>")
BULLET = re.compile(r"^[-*+]\s+")
NUMBER = re.compile(r"^([0-9]{1,9})[.)]\s+")
BLOCK_START = re.compile(
    r"^(?:#{1,6}\s|`{3,}[^`]*$|>|[-*+]\s|[0-9]{1,9}[.)]\s"
    r"|(?P<rule>[-*_])(?:[ \t]*(?P=rule)){2,}$|!\[|\|)")


# What `pull` writes for a block markdown cannot hold, and for an image it could
# not download. Inline code is matched first, so a quoted marker stays code.
MARKER = re.compile(
    r"(?P<code>" + CODE + r")"
    r"|\s*<!--\s*substack node\b(?:[^>]*?:\s*(?P<kind>[\w-]+))?[^>]*?-->"
    r"|\s*<!--\s*(?P<wall>[Pp]ay[- ]?[Ww]all|PAY[- ]?WALL)\b[^>]*?-->"
    r"|\s*<!--\s*image failed to download:\s*(?P<src>\S+)\s*-->")

LIST_ITEM = re.compile(r"^\s*(?:[-*+]|[0-9]{1,9}[.)])\s")
TILDE_FENCE = re.compile(r"^~{3,}[^~]*$")
STRIKETHROUGH = re.compile(r"~~[^~]+~~")
FOOTNOTE = re.compile(r"\[\^[^\]\s]+\]")
WIKI_LINK = re.compile(r"!?\[\[[^\]]+\]\]")
HIGHLIGHT = re.compile(r"==[^=\s](?:[^=]*[^=\s])?==")
# Real tag names only, so a placeholder such as <id> or <file> is not called HTML.
INLINE_HTML = re.compile(
    r"</?(?:a|abbr|article|aside|audio|b|big|blockquote|br|button|center|cite|code|col|colgroup"
    r"|dd|del|details|div|dl|dt|em|embed|figcaption|figure|font|footer|form|h[1-6]|header|hr|i"
    r"|iframe|img|input|ins|kbd|label|li|main|mark|nav|ol|p|picture|pre|q|s|samp|script|section"
    r"|small|source|span|strike|strong|style|sub|summary|sup|svg|table|tbody|td|tfoot|th|thead"
    r"|tr|tt|u|ul|var|video|wbr)(?:\s[^<>]*)?/?>", re.IGNORECASE)
HTML_COMMENT = re.compile(r"<!--.*?(?:-->|$)")
REMOTE_IMAGE = re.compile(r"^!\[[^\]]*\]\((https?://[^\)]+)\)\s*$")
SUBSTACK_IMAGE = re.compile(
    r"^https?://(?:[\w-]+\.)*(?:substackcdn\.com|substack-post-media\.s3\.amazonaws\.com)/")


# Patterns from other apps that no Markdown standard covers.
CALLOUT = re.compile(r"^>\s*\[![\w-]+\]")
OBSIDIAN_COMMENT = re.compile(r"%%[^%]+%%|^%%|%%$")
TAG = re.compile(r"(?<![\w/&#{\\])#(?![0-9a-fA-F]{3}(?:[0-9a-fA-F]{3})?(?!\w))[A-Za-z][\w/-]*")
BLOCK_ID = re.compile(r"(?<=\s)\^[A-Za-z0-9-]{3,}$")
REFERENCE = re.compile(r"(?<!\w)!?\[[^\[\]]*\]\[[^\[\]]*\]"
                       r"|^\[[^\[\]^][^\[\]]*\]:\s*\S+(?:\s+[\"'(].*)?$")
MATH = re.compile(r"\$\$[^$]+\$\$|^\$\$$"
                  r"|(?<![\w$\\])\$(?![\s$])[^$\n]*[^\s$\\]\$(?![\w$])")
SYMBOL_BULLET = re.compile(r"^[•◦▪‣●○]\s*\S")
HEADING_ID = re.compile(r"^#{1,6}\s.*(\{[#.][^{}]*\})$")
BACKSLASH_BREAK = re.compile(r"(?<!\\)\\$")
DEFINITION = re.compile(r"^:\s+\S")
TASK = re.compile(r"^(?:[-*+]|[0-9]{1,9}[.)])\s+\[[ xX]\]\s")
LINKED = re.compile(r"!?\[[^\]]*\]\((?:" + ADDRESS + r")\)")
ADDRESS_LIST = re.compile(r"^\[[^\]]+\]:")
BARE_URL = re.compile(r"(?:^|(?<=[\s(<]))https?://\S+")
IMAGE_IN_TEXT = re.compile(r"!\[[^\]]*\]\([^\)]+\)")
TITLED = re.compile(r"\]\(\S+\s+(?:\"[^\"]*\"|'[^']*')\)")
QUOTE_GAP = re.compile(r"^>\s*$")
QUOTE_TEXT = re.compile(r"^>\s*[^\s>]")


def split_markers(text):
    """(markers found, the text without them). Text with no marker is unchanged."""
    found = []

    def take(match):
        if match.group("code"):
            return match.group(0)
        kind = "paywall" if match.group("wall") else match.group("kind") or "unknown"
        found.append({"src": plain(match.group("src"))} if match.group("src")
                     else {"kind": "paywall" if kind.lower() == "paywall" else kind})
        return ""

    rest = MARKER.sub(take, text)
    return found, rest.strip() if found else text


def scan_notices(lines):
    """(kind, line number, text) for markdown that converts and still reads wrong.

    A footnote counts once, however many marks point at it.
    """
    found, notes = [], set()
    fence = None                        # "~~~", or the backticks that opened the block
    in_item = after_item = in_paragraph = False
    numbered = 0                        # line of the latest numbered item
    blank = True                        # the line above is empty
    lines = [hide(line) for line in lines]
    table_end = 0                       # number of the last line of the latest table
    for number, raw in enumerate(lines, 1):
        line = raw.strip()
        if fence:
            if re.match(r"^~{3,}$", line) if fence == "~~~" else \
                    line.startswith(fence) and not line.strip("`"):
                fence = None
                blank = False
            continue
        if not line:
            after_item = in_paragraph = False
            blank = True
            continue
        above_blank, blank = blank, False
        above = lines[number - 2].strip() if number > 1 else ""
        below = lines[number].strip() if number < len(lines) else ""

        def add(kind, text=line, at=number):
            found.append((kind, at, typed(text)))

        markers, rest = split_markers(line)
        rule = bool(RULE.match(line))
        starts_block = bool(BLOCK_START.match(line))
        if LIST_ITEM.match(raw) and not rule:
            if in_item and raw.startswith(("  ", "\t")):
                add("nested_list")
            start = NUMBER.match(line)
            if start:
                if int(start.group(1)) == 1 and above_blank and numbered \
                        and not any(text.strip() for text in lines[numbered:number - 1]):
                    add("spaced_numbers")
                numbered = number
            if TASK.match(line):
                add("task_list")
            in_item = after_item = True
        else:
            # Indented text belongs to the item above it. So does a plain line
            # that follows an item with no blank line between them.
            loose = after_item and not starts_block and not markers
            if in_item and (raw.startswith(("  ", "\t")) or loose):
                add("split_item")
            elif above_blank and raw.startswith(("    ", "\t")):
                add("indented_code")
            in_item = after_item = False

        opens = FENCE.match(line)
        if opens:
            fence, in_paragraph = opens.group(1), False
            continue
        if TILDE_FENCE.match(line):
            fence, in_paragraph = "~~~", False
            add("tilde_fence")
            continue

        if number > table_end:
            rows, after = tables.parse_table(lines, number - 1)
            heads = number < len(lines) and tables.is_separator(lines[number])
            if rows:
                table_end = after
                add("table")
            elif "|" in line and not line.startswith("|") \
                    and (heads or number == table_end + 1 > 1):
                add("open_table")

        if in_paragraph and re.match(r"^-{3,}$", line):
            add("dash_heading")
        if in_paragraph and DEFINITION.match(line):
            add("definition_list")

        # The converter drops a line that opens with a tag, and says so itself.
        # Inside a paragraph the same line is published as text.
        dropped = not in_paragraph and bool(HTML_TAG.match(line))
        underline = in_paragraph and bool(UNDERLINE.match(line))
        if number <= table_end or (markers and not rest) or underline:
            in_paragraph = False
        elif starts_block:
            in_paragraph = line.startswith("|") or \
                line.startswith("![") and not IMAGE_LINE.match(line)
        else:
            in_paragraph = in_paragraph or not dropped

        remote = REMOTE_IMAGE.match(line)
        if remote and not SUBSTACK_IMAGE.match(remote.group(1)):
            add("remote_image", remote.group(1))
        if dropped or underline or rule:
            continue
        if in_paragraph and re.search(r"\S {2,}$", raw) and below \
                and not BLOCK_START.match(below) and not UNDERLINE.match(below):
            add("hard_break")
        if re.match(r"^#{4,6}\s", line):
            add("deep_heading")
        if QUOTE_GAP.match(line) and above.startswith(">") and QUOTE_TEXT.match(below):
            add("quote_paragraphs")
        if CALLOUT.match(line):
            add("callout")
        if SYMBOL_BULLET.match(line):
            add("symbol_bullet")
        if HEADING_ID.match(line):
            add("heading_id", HEADING_ID.match(line).group(1))

        bare = CODE_SPAN.sub("", rest)
        for kind, pattern in (
                ("strikethrough", STRIKETHROUGH), ("wiki_link", WIKI_LINK),
                ("highlight", HIGHLIGHT), ("html_comment", HTML_COMMENT),
                ("obsidian_comment", OBSIDIAN_COMMENT), ("block_id", BLOCK_ID),
                ("reference", REFERENCE), ("math", MATH),
                ("link_title", TITLED), ("backslash_break", BACKSLASH_BREAK)):
            for match in pattern.finditer(bare):
                add(kind, match.group(0))
        if not IMAGE_LINE.match(line):
            for match in IMAGE_IN_TEXT.finditer(bare):
                add("image_in_text", match.group(0))
        bare = HTML_COMMENT.sub("", bare)
        for text in INLINE_HTML.findall(bare):
            add("inline_html", text)
        for text in FOOTNOTE.findall(bare):
            if text not in notes:
                notes.add(text)
                add("footnote", text)
        # An address in a list of references or footnotes is part of that notice already.
        prose = "" if ADDRESS_LIST.match(line) else LINKED.sub("", bare)
        for match in BARE_URL.finditer(prose):
            add("bare_url", match.group(0))
        for match in TAG.finditer(prose):
            add("tag", match.group(0))
    return found


# (kind, sentence, level). `breaks` puts stray marks or lost structure in front of a
# reader. `changes` converts to something a little different. The website reads this list.
NOTICES = (
    ("strikethrough", "strikethrough(s) will show the ~~ marks as typed", "breaks"),
    ("footnote", "footnote(s) will show as typed, so add footnotes in Substack's editor",
     "breaks"),
    ("split_item", "list item(s) run past one line, and the rest leaves the list", "breaks"),
    ("tilde_fence", "code block(s) open with ~~~ and will show as plain text, so use ```",
     "breaks"),
    ("indented_code", "indented block(s) will show as normal text, so put code between ``` lines",
     "breaks"),
    ("open_table", "table(s) with no | at the start of a line will show as plain text", "breaks"),
    ("inline_html", "HTML tag(s) will show as typed", "breaks"),
    ("html_comment", "HTML comment(s) will show as typed", "breaks"),
    ("obsidian_comment", "%%comment%%(s) will show to readers, so delete them", "breaks"),
    ("wiki_link", "[[wiki link]](s) will show as typed, so write [words](address)", "breaks"),
    ("reference", "reference link(s) or image(s) will show as typed, so write [words](address)",
     "breaks"),
    ("highlight", "==highlight==(s) will show the == marks as typed", "breaks"),
    ("callout", "callout(s) will show the [!type] label as typed", "breaks"),
    ("block_id", "^block-id(s) will show as typed", "breaks"),
    ("heading_id", "{#id}(s) on a heading will show as typed", "breaks"),
    ("math", "formula(s) between $ signs will show as typed", "breaks"),
    ("symbol_bullet", "line(s) open with a bullet symbol and will join into one paragraph, "
                      "so use a hyphen", "breaks"),
    ("definition_list", "definition(s) that open with : will join the line above", "breaks"),
    ("task_list", "task box(es) will show as [ ] or [x]", "breaks"),
    ("backslash_break", "backslash(es) at the end of a line will show, with no line break",
     "breaks"),
    ("bare_url", "plain web address(es) will not become a link, so write [words](address)",
     "breaks"),
    ("image_in_text", "image(s) inside a sentence will become a link with a ! in front", "breaks"),
    ("remote_image", "image(s) stay on another site and can vanish if that site removes them",
     "changes"),
    ("tag", "#tag(s) will show as typed", "changes"),
    ("dash_heading", "line(s) of --- directly under text make a dividing line, so use ## for a "
                     "heading", "changes"),
    ("deep_heading", "heading(s) below level three become level three", "changes"),
    ("nested_list", "nested list item(s) move up to the main level", "changes"),
    ("spaced_numbers", "numbered item(s) start again at 1 after an empty line", "changes"),
    ("quote_paragraphs", "quote(s) with several paragraphs become one paragraph", "changes"),
    ("hard_break", "line(s) end with two spaces, which make no line break", "changes"),
    ("link_title", "link title(s) in quotes are left out", "changes"),
    ("table", "table(s) become a picture", "changes"),
)
# The converter reports each table itself, once it knows whether the picture worked.
QUIET = {"table"}


def find_notices(lines):
    """One sentence for each kind of trouble `scan_notices` finds."""
    found = scan_notices(lines)
    out = []
    for kind, words, _ in NOTICES:
        texts = [text for name, _, text in found if name == kind]
        if texts and kind not in QUIET:
            out.append(f"{len(texts)} {words}: " + "; ".join(text[:60] for text in texts[:3]))
    return out


def text_node(value, marks=()):
    node = {"type": "text", "text": plain(value)}
    if marks:
        node["marks"] = [dict(mark) for mark in marks]
    return node


def drop_title(address):
    """`https://x.dev "A title"` without the title, which Substack has no place for."""
    match = LINK_TITLE.match(address)
    return match.group(1) if match else address


def parse_inline(text, marks=()):
    """Inline markdown to a list of ProseMirror text nodes.

    Recursive on purpose. A flat single pass matched the bold alternative first
    on `**[label](url)**`, swallowed the link whole, and published its raw
    syntax as bold text. Recursing lets marks nest the way markdown means them
    to. Underscore emphasis is guarded by `(?<!\\w)` / `(?!\\w)`, markdown's own
    intraword rule, so `snake_case_names` and urls survive untouched.
    """
    nodes, position = [], 0
    for match in INLINE.finditer(text):
        if match.start() > position:
            nodes.append(text_node(text[position:match.start()], marks))
        if match.group("code"):
            ticks = len(match.group("tick"))
            code = match.group("code")[ticks:-ticks]
            if code[0] == code[-1] == " " and code.strip():
                code = code[1:-1]       # the spaces that keep `` `x` `` apart
            nodes.append(text_node(typed(code), marks + ({"type": "code"},)))
        elif match.group("link"):
            parts = LINK_PARTS.match(match.group("link"))
            href = drop_title(parts.group(2))
            mark = {"type": "link", "attrs": {"href": plain(href), "target": "_blank"}}
            label = parts.group(1)
            nodes.extend(parse_inline(label, marks + (mark,)) if label
                         else [text_node(href, marks + (mark,))])
        elif match.group("bold"):
            nodes.extend(parse_inline(match.group("bold")[2:-2], marks + ({"type": "bold"},)))
        elif match.group("boldu"):
            nodes.extend(parse_inline(match.group("boldu")[2:-2], marks + ({"type": "bold"},)))
        elif match.group("italic"):
            nodes.extend(parse_inline(match.group("italic")[1:-1], marks + ({"type": "italic"},)))
        elif match.group("italicu"):
            nodes.extend(parse_inline(match.group("italicu")[1:-1], marks + ({"type": "italic"},)))
        position = match.end()
    if position < len(text):
        nodes.append(text_node(text[position:], marks))
    return nodes or [text_node(text, marks)]


def captioned_image(url, alt=""):
    """An image node, with alt text carried through as a real Substack caption.

    Substack stores a caption as a `caption` sibling of `image2` inside
    `captionedImage`. Round-tripping it through alt text is what keeps captions
    alive across an update, which regenerates the body from scratch.
    """
    content = [{"type": "image2", "attrs": {"src": url}}]
    label = (alt or "").strip()
    if label.lower() not in PLACEHOLDER_ALT:
        content.append({"type": "caption", "content": parse_inline(label)})
    return {"type": "captionedImage", "content": content}


class Report:
    """What the conversion did and what it refused to do."""

    def __init__(self):
        self.uploaded = []
        self.missing_images = []
        self.offline_images = []
        self.skipped_html = []
        self.tables = []
        self.table_failures = []
        self.restored_images = []
        self.markers = []      # {"kind", "index", "nested", "alone"}, index into the doc
        self.notices = []      # reads wrong on the page, loses nothing in an update

    @property
    def warnings(self):
        out = []
        if self.missing_images:
            out.append(f"skipped {len(self.missing_images)} image(s) not found on disk: "
                       + ", ".join(self.missing_images[:5]))
        if self.offline_images:
            out.append(f"{len(self.offline_images)} local image(s) left out because uploads "
                       f"are off: " + ", ".join(self.offline_images[:5]))
        if self.skipped_html:
            out.append(f"skipped {len(self.skipped_html)} raw HTML line(s), which Substack "
                       f"publishes as literal text: "
                       + "; ".join(line[:60] for line in self.skipped_html[:3]))
        if self.table_failures:
            out.append(f"{len(self.table_failures)} table(s) could not be rendered and are "
                       f"missing from the post: " + "; ".join(self.table_failures[:3]))
        if self.restored_images:
            out.append(f"{len(self.restored_images)} image(s) that `pull` could not download "
                       f"go back by address, without a caption. Write ![caption](address) "
                       f"in place of the comment: " + ", ".join(self.restored_images[:3]))
        return out


class Converter:
    """Turns markdown into a ProseMirror doc.

    `upload` is a callable taking a Path and returning a public url. Pass None
    to run entirely offline, in which case local images are reported as skipped
    and tables are still rendered to disk but not embedded.
    """

    def __init__(self, base_dir=None, upload=None, with_images=True, table_dir=None):
        self.base_dir = base_dir
        self.upload = upload
        self.with_images = with_images
        self.table_dir = table_dir

    def convert(self, markdown):
        report = Report()
        lines = markdown.split("\n")
        report.notices = find_notices(lines)
        code, lines = lines, [hide(line) for line in lines]
        content, index, total = [], 0, len(lines)

        while index < total:
            line = lines[index].strip()
            if not line:
                index += 1
                continue

            markers, rest = split_markers(line)
            if markers and not rest:
                self._mark(markers, content, report, alone=True)
                index += 1
                continue

            if HTML_TAG.match(line):
                report.skipped_html.append(typed(line))
                self._mark(markers, content, report)
                index += 1
                continue

            image = IMAGE_LINE.match(line)
            if image:
                node = self._image(image.group(1), drop_title(image.group(2)), report)
                if node:
                    content.append(node)
                index += 1
                continue

            if RULE.match(line):
                content.append({"type": "horizontal_rule"})
                index += 1
                continue

            heading = HEADING.match(line)
            if heading:
                markers, title = split_markers(heading.group(2))
                if title or not markers:
                    content.append({
                        "type": "heading",
                        "attrs": {"level": min(len(heading.group(1)), 3)},
                        "content": parse_inline(title)})
                self._mark(markers, content, report)
                index += 1
                continue

            fence = FENCE.match(line)
            if fence:
                language = plain(fence.group(2).strip())
                closing = re.compile("^" + fence.group(1) + "`*$")
                body, index = [], index + 1
                while index < total and not closing.match(lines[index].strip()):
                    body.append(code[index])
                    index += 1
                index += 1
                body = "\n".join(body)
                content.append({
                    "type": "code_block",
                    "attrs": {"language": language or None},
                    "content": [{"type": "text", "text": body}] if body else []})
                continue

            if line.startswith("|"):
                rows, after = tables.parse_table(lines, index)
                if rows:
                    node = self._table(rows, report)
                    if node:
                        content.append(node)
                    index = after
                    continue

            if line.startswith(">"):
                quoted, inside = [], []
                while index < total and lines[index].strip().startswith(">"):
                    markers, rest = split_markers(re.sub(r"^>\s?", "", lines[index].strip()))
                    inside += markers
                    if rest or not markers:
                        quoted.append(rest)
                    index += 1
                if "".join(quoted) or not inside:
                    content.append({"type": "blockquote", "content": [
                        {"type": "paragraph", "content": parse_inline(" ".join(quoted))}]})
                self._mark(inside, content, report, nested=True)
                continue

            matched_list = False
            for marker, ordered in ((BULLET, False), (NUMBER, True)):
                if marker.match(line):
                    start = int(marker.match(line).group(1)) if ordered else 1
                    items, inside = [], []
                    while index < total and marker.match(lines[index].strip()) \
                            and not RULE.match(lines[index].strip()):
                        markers, rest = split_markers(marker.sub("", lines[index].strip()))
                        inside += markers
                        if rest or not markers:
                            items.append(rest)
                        index += 1
                    if items:
                        content.append({
                            "type": "ordered_list" if ordered else "bullet_list",
                            **({"attrs": {"order": start}} if start > 1 else {}),
                            "content": [{"type": "list_item", "content": [
                                {"type": "paragraph", "content": parse_inline(item)}]}
                                for item in items]})
                    self._mark(inside, content, report, nested=True)
                    matched_list = True
                    break
            if matched_list:
                continue

            paragraph, inside, title = [rest], markers, False
            index += 1
            while index < total and lines[index].strip() \
                    and not BLOCK_START.match(lines[index].strip()):
                markers, rest = split_markers(lines[index].strip())
                if markers and not rest:       # the block stood here, so stop here
                    break
                if UNDERLINE.match(rest):      # a heading, written with a line of = under it
                    title = True
                    index += 1
                    break
                inside = inside + markers
                paragraph.append(rest)
                index += 1
            content.append({**({"type": "heading", "attrs": {"level": 1}} if title
                               else {"type": "paragraph"}),
                            "content": parse_inline(" ".join(paragraph))})
            self._mark(inside, content, report)

        return {"type": "doc", "content": content}, report

    # ---------------- helpers ----------------

    @staticmethod
    def _mark(markers, content, report, nested=False, alone=False):
        """Note where a missing block belongs, or put a known image straight back.

        `alone` says that the line holds nothing else.
        """
        for found in markers:
            if "src" in found:
                content.append(captioned_image(found["src"]))
                report.restored_images.append(found["src"])
            else:
                report.markers.append({"kind": found["kind"], "index": len(content),
                                       "nested": nested, "alone": alone})

    def _image(self, alt, src, report):
        src = plain(src)
        if src.startswith(("http://", "https://")):
            return captioned_image(src, alt)
        from urllib.parse import unquote
        local = (self.base_dir / unquote(src)).resolve() if self.base_dir else None
        if not (self.with_images and self.upload):
            bucket = (report.offline_images if local and local.is_file()
                      else report.missing_images)
            bucket.append(src)
            return None
        if not (local and local.is_file()):
            report.missing_images.append(src)
            return None
        url = self.upload(local)
        if url is None:                 # the caller keeps this picture on the computer
            report.offline_images.append(src)
            return None
        report.uploaded.append(local.name)
        return captioned_image(url, alt)

    def _table(self, rows, report):
        """Substack's schema has no table node, so a table has to be a picture.

        A markdown table sent as text collapses into one paragraph of pipes on
        the live page. There is no flag for this and no workaround.
        """
        shape = f"{len(rows)}x{len(rows[0])}"
        if not (self.with_images and self.upload):
            report.table_failures.append(f"{shape} (images disabled)")
            return None
        try:
            png = tables.table_png(rows, self.table_dir)
        except tables.TableRenderError as exc:
            report.table_failures.append(f"{shape}: {exc}")
            return None
        url = self.upload(png)
        if url is None:
            report.table_failures.append(f"{shape} (images disabled)")
            return None
        report.tables.append(png.name)
        return captioned_image(url, "")
