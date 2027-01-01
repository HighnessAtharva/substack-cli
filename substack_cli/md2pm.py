"""Markdown to ProseMirror, the document format Substack's editor stores.

Supported: headings (h1 to h3, deeper levels clamp), paragraphs, bold, italic,
inline code, links, nested marks, images with captions from alt text, fenced
code blocks with a language, blockquotes, bullet and ordered lists, horizontal
rules, and markdown tables rendered to a PNG.

Deliberately unsupported, and warned about rather than mangled: raw HTML, which
Substack renders as literal visible text.

The comments `pull` leaves where a video or an embed stood are never published.
Their positions go into the report, so the real block can be put back there.
"""
import re

from . import tables

# Alt text that means "no caption was written", so it is not published as one.
PLACEHOLDER_ALT = {"", "alt text", "image", "img", "screenshot", "diagram"}

INLINE = re.compile(
    r"(?P<code>`[^`]+`)"
    r"|(?P<link>\[[^\]]*\]\([^\)]+\))"
    r"|(?P<bold>\*\*.+?\*\*)"
    r"|(?P<boldu>(?<!\w)__[^\n]+?__(?!\w))"
    r"|(?P<italic>\*[^*]+\*)"
    r"|(?P<italicu>(?<!\w)_[^_\n]+_(?!\w))")

LINK_PARTS = re.compile(r"\[([^\]]*)\]\(([^\)]+)\)")
IMAGE_LINE = re.compile(r"^!\[([^\]]*)\]\(([^\)]+)\)\s*$")
HEADING = re.compile(r"^(#{1,6})\s+(.*)$")
RULE = re.compile(r"^(-{3,}|\*{3,}|_{3,})$")
HTML_TAG = re.compile(r"^<(/?)([a-zA-Z][a-zA-Z0-9]*)\b[^>]*>")
BLOCK_START = re.compile(r"^(#{1,6}\s|```|>|[-*]\s|\d+\.\s|-{3,}$|\*{3,}$|!\[|\|)")


# What `pull` writes for a block markdown cannot hold, and for an image it could
# not download. Inline code is matched first, so a quoted marker stays code.
MARKER = re.compile(
    r"(?P<code>`[^`]+`)"
    r"|\s*<!--\s*substack node\b(?:[^>]*?:\s*(?P<kind>[\w-]+))?[^>]*?-->"
    r"|\s*<!--\s*image failed to download:\s*(?P<src>\S+)\s*-->")

LIST_ITEM = re.compile(r"^\s*(?:[-*]|\d+\.)\s")
TILDE_FENCE = re.compile(r"^~{3,}[^~]*$")
STRIKETHROUGH = re.compile(r"~~[^~]+~~")
FOOTNOTE = re.compile(r"\[\^[^\]\s]+\]")
WIKI_LINK = re.compile(r"!?\[\[[^\]]+\]\]")
HIGHLIGHT = re.compile(r"==[^=\s](?:[^=]*[^=\s])?==")
# Real tag names only, so a placeholder such as <id> or <file> is not called HTML.
INLINE_HTML = re.compile(
    r"</?(?:a|abbr|audio|b|big|blockquote|br|button|center|cite|code|del|details|div|em|embed"
    r"|figcaption|figure|font|h[1-6]|hr|i|iframe|img|input|ins|kbd|li|mark|ol|p|picture|pre|q|s"
    r"|samp|script|small|source|span|strike|strong|style|sub|summary|sup|svg|table|tbody|td|th"
    r"|thead|tr|tt|u|ul|var|video|wbr)(?:\s[^<>]*)?/?>", re.IGNORECASE)
HTML_COMMENT = re.compile(r"<!--.*?(?:-->|$)")
REMOTE_IMAGE = re.compile(r"^!\[[^\]]*\]\((https?://[^\)]+)\)\s*$")
SUBSTACK_IMAGE = re.compile(
    r"^https?://(?:[\w-]+\.)*(?:substackcdn\.com|substack-post-media\.s3\.amazonaws\.com)/")


def split_markers(text):
    """(markers found, the text without them). Text with no marker is unchanged."""
    found = []

    def take(match):
        if match.group("code"):
            return match.group(0)
        found.append({"src": match.group("src")} if match.group("src")
                     else {"kind": match.group("kind") or "unknown"})
        return ""

    rest = MARKER.sub(take, text)
    return found, rest.strip() if found else text


def scan_notices(lines):
    """(kind, line number, text) for markdown that converts and still reads wrong.

    A footnote counts once, however many marks point at it.
    """
    found, notes = [], set()
    fence = None
    in_item = after_item = in_paragraph = False
    table_end = 0                       # number of the last line of the latest table
    for number, raw in enumerate(lines, 1):
        line = raw.strip()
        if fence:
            if line.startswith("```") if fence == "```" else re.match(r"^~{3,}$", line):
                fence = None
            continue
        if not line:
            after_item = in_paragraph = False
            continue

        markers, rest = split_markers(line)
        starts_block = bool(BLOCK_START.match(line))
        if LIST_ITEM.match(raw):
            in_item = after_item = True
        else:
            # Indented text belongs to the item above it. So does a plain line
            # that follows an item with no blank line between them.
            loose = after_item and not starts_block and not markers
            if in_item and (raw.startswith(("  ", "\t")) or loose):
                found.append(("split_item", number, line))
            in_item = after_item = False

        if line.startswith("```"):
            fence, in_paragraph = "```", False
            continue
        if TILDE_FENCE.match(line):
            fence, in_paragraph = "~~~", False
            found.append(("tilde_fence", number, line))
            continue

        if number > table_end:
            rows, after = tables.parse_table(lines, number - 1)
            heads = number < len(lines) and tables.is_separator(lines[number])
            if rows:
                table_end = after
            elif "|" in line and not line.startswith("|") \
                    and (heads or number == table_end + 1 > 1):
                found.append(("open_table", number, line))

        # The converter drops a line that opens with a tag, and says so itself.
        # Inside a paragraph the same line is published as text.
        dropped = not in_paragraph and bool(HTML_TAG.match(line))
        if number <= table_end or (markers and not rest):
            in_paragraph = False
        elif starts_block:
            in_paragraph = line.startswith("|") or \
                line.startswith("![") and not IMAGE_LINE.match(line)
        else:
            in_paragraph = in_paragraph or not (dropped or RULE.match(line))

        remote = REMOTE_IMAGE.match(line)
        if remote and not SUBSTACK_IMAGE.match(remote.group(1)):
            found.append(("remote_image", number, remote.group(1)))
        if dropped:
            continue
        bare = re.sub(r"`[^`]*`", "", rest)
        for kind, pattern in (("strikethrough", STRIKETHROUGH), ("wiki_link", WIKI_LINK),
                              ("highlight", HIGHLIGHT), ("html_comment", HTML_COMMENT)):
            found += [(kind, number, text) for text in pattern.findall(bare)]
        bare = HTML_COMMENT.sub("", bare)
        found += [("inline_html", number, text) for text in INLINE_HTML.findall(bare)]
        for text in FOOTNOTE.findall(bare):
            if text not in notes:
                notes.add(text)
                found.append(("footnote", number, text))
    return found


NOTICES = (
    ("strikethrough", "strikethrough(s) will show the ~~ marks as typed"),
    ("footnote", "footnote(s) will show as typed, so add footnotes in Substack's editor"),
    ("split_item", "list item(s) run past one line, and the rest leaves the list"),
    ("tilde_fence", "code block(s) open with ~~~ and will show as plain text, so use ```"),
    ("open_table", "table(s) with no | at the start of a line will show as plain text"),
    ("inline_html", "HTML tag(s) will show as typed"),
    ("html_comment", "HTML comment(s) will show as typed"),
    ("wiki_link", "[[wiki link]](s) will show as typed, so write [words](address)"),
    ("highlight", "==highlight==(s) will show the == marks as typed"),
    ("remote_image", "image(s) stay on another site and can vanish if that site removes them"),
)


def find_notices(lines):
    """One sentence for each kind of trouble `scan_notices` finds."""
    found = scan_notices(lines)
    out = []
    for kind, words in NOTICES:
        texts = [text for name, _, text in found if name == kind]
        if texts:
            out.append(f"{len(texts)} {words}: " + "; ".join(text[:60] for text in texts[:3]))
    return out


def text_node(value, marks=()):
    node = {"type": "text", "text": value}
    if marks:
        node["marks"] = [dict(mark) for mark in marks]
    return node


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
            nodes.append(text_node(match.group("code")[1:-1], marks + ({"type": "code"},)))
        elif match.group("link"):
            parts = LINK_PARTS.match(match.group("link"))
            mark = {"type": "link", "attrs": {"href": parts.group(2), "target": "_blank"}}
            label = parts.group(1)
            nodes.extend(parse_inline(label, marks + (mark,)) if label
                         else [text_node(parts.group(2), marks + (mark,))])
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
        self.markers = []      # {"kind", "index", "nested"}, index into the doc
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
        content, index, total = [], 0, len(lines)

        while index < total:
            line = lines[index].strip()
            if not line:
                index += 1
                continue

            markers, rest = split_markers(line)
            if markers and not rest:
                self._mark(markers, content, report)
                index += 1
                continue

            if HTML_TAG.match(line):
                report.skipped_html.append(line)
                self._mark(markers, content, report)
                index += 1
                continue

            image = IMAGE_LINE.match(line)
            if image:
                node = self._image(image.group(1), image.group(2), report)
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

            if line.startswith("```"):
                language = line[3:].strip()
                body, index = [], index + 1
                while index < total and not lines[index].strip().startswith("```"):
                    body.append(lines[index])
                    index += 1
                index += 1
                code = "\n".join(body)
                content.append({
                    "type": "code_block",
                    "attrs": {"language": language or None},
                    "content": [{"type": "text", "text": code}] if code else []})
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
            for marker, ordered in ((r"^[-*]\s+", False), (r"^\d+\.\s+", True)):
                if re.match(marker, line):
                    items, inside = [], []
                    while index < total and re.match(marker, lines[index].strip()):
                        markers, rest = split_markers(re.sub(marker, "", lines[index].strip()))
                        inside += markers
                        if rest or not markers:
                            items.append(rest)
                        index += 1
                    if items:
                        content.append({
                            "type": "ordered_list" if ordered else "bullet_list",
                            "content": [{"type": "list_item", "content": [
                                {"type": "paragraph", "content": parse_inline(item)}]}
                                for item in items]})
                    self._mark(inside, content, report, nested=True)
                    matched_list = True
                    break
            if matched_list:
                continue

            paragraph, inside = [rest], markers
            index += 1
            while index < total and lines[index].strip() \
                    and not BLOCK_START.match(lines[index].strip()):
                markers, rest = split_markers(lines[index].strip())
                if markers and not rest:       # the block stood here, so stop here
                    break
                inside = inside + markers
                paragraph.append(rest)
                index += 1
            content.append({"type": "paragraph",
                            "content": parse_inline(" ".join(paragraph))})
            self._mark(inside, content, report)

        return {"type": "doc", "content": content}, report

    # ---------------- helpers ----------------

    @staticmethod
    def _mark(markers, content, report, nested=False):
        """Note where a missing block belongs, or put a known image straight back."""
        for found in markers:
            if "src" in found:
                content.append(captioned_image(found["src"]))
                report.restored_images.append(found["src"])
            else:
                report.markers.append({"kind": found["kind"], "index": len(content),
                                       "nested": nested})

    def _image(self, alt, src, report):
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
        report.tables.append(png.name)
        return captioned_image(url, "")
