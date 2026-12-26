"""ProseMirror back to markdown, the other half of the round trip.

Used by `substack pull`. Images are downloaded next to the markdown file so the
result is a self-contained local copy that `substack push` can send back up.

Anything markdown cannot express is written as an HTML comment rather than
dropped, so the loss is visible in the file instead of silent.

Every block is converted back right after it is written. When the result differs, the
block is written again with backslashes in front of the marks that Markdown would read.
"""
import hashlib
import re
import urllib.request
from pathlib import Path

from . import compare
from .md2pm import PLACEHOLDER_ALT, Converter

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}

DIMENSIONS = re.compile(r"_(\d+x\d+)\.")


def code_span(text):
    """Inline code, in more backticks than the text itself holds."""
    longest = max((len(run) for run in re.findall(r"`+", text)), default=0)
    ticks = "`" * (longest + 1)
    pad = " " if text.startswith("`") or text.endswith("`") else ""
    return f"{ticks}{pad}{text}{pad}{ticks}"


def fence_for(code):
    longest = max((len(run) for run in re.findall(r"^\s*(`{3,})", code, re.M)), default=2)
    return "`" * max(3, longest + 1)


# What Markdown reads as a mark. `_` between two letters is none, as in snake_case.
SPECIAL = re.compile(r"\\(?=[!-/:-@\[-`{-~]|$)|[*`\[\]]|(?<!\w)_|_(?!\w)|<(?=!--)")
# What Markdown reads as the start of a block, at the start of a line.
STARTS = re.compile(r"^(\s*)(?=[#>+\-|=~<!:])")
STARTS_NUMBER = re.compile(r"^(\s*[0-9]{1,9})(?=[.)])")
ENDS_HEADING = re.compile(r"(?<=\s)(?=#+\s*$)|^(?=#+\s*$)")
ANY_MARK = re.compile(r"[!-/:-@\[-`{-~]")
STRONG, SLANTED = ("strong", "bold"), ("em", "italic")


class Style:
    """One way to write a block. `block` tries them until one reads back unchanged.

    `level` 0 escapes nothing, 1 escapes what Markdown could read, and 2 escapes every
    punctuation mark. `joined` writes neighbours that share a mark inside one pair of stars.
    """

    def __init__(self, level, joined=True, slant="*"):
        self.level, self.joined, self.slant = level, joined, slant

    def words(self, text, first=False, last=False, heading=False):
        """Plain words. `first` and `last` say that they open or close a line."""
        text = re.sub(r"\s*[\r\n]+\s*", " ", text)
        if self.level == 2:
            return ANY_MARK.sub(lambda found: "\\" + found.group(0), text)
        if self.level == 1:
            text = SPECIAL.sub(lambda found: "\\" + found.group(0), text)
            if first:
                text = STARTS_NUMBER.sub(r"\1\\", STARTS.sub(r"\1\\", text))
            if last and heading:
                text = ENDS_HEADING.sub(r"\\", text)
        return text

    def address(self, href):
        if self.level == 2:
            return ANY_MARK.sub(lambda found: "\\" + found.group(0), href)
        return re.sub(r"[\\()\"']", lambda found: "\\" + found.group(0), href) \
            if self.level else href


STYLES = [Style(level, joined, slant) for level in (0, 1, 2)
          for joined, slant in ((True, "*"), (False, "*"), (True, "_"), (False, "_"))]


def _runs(nodes):
    """(text, marks, address) for each stretch of text, and None for a line break."""
    out = []
    for node in nodes or []:
        if node.get("type") == "hard_break":
            out.append(None)
            continue
        text = node.get("text", "")
        if not text:
            continue
        kinds = {mark.get("type"): mark for mark in node.get("marks") or []}
        # Substack writes `strong`/`em` from its editor and accepts `bold`/`italic`
        # from the API. Both render identically, so both are read here.
        marks = frozenset(name for name, names in
                          (("bold", STRONG), ("italic", SLANTED), ("code", ("code",)))
                          if set(names) & set(kinds))
        href = (kinds["link"].get("attrs") or {}).get("href", "") if "link" in kinds else None
        if out and out[-1] and out[-1][1:] == (marks, href):
            out[-1] = (out[-1][0] + text, marks, href)
        else:
            out.append((text, marks, href))
    return out


def _write(runs, style, first, last, heading):
    """Markdown for runs of text without a line break. Marks nest around what shares them."""
    out, at = "", 0
    while at < len(runs):
        text, marks, href = runs[at]
        reach = {}                      # how many runs in a row share each mark
        for name in sorted(marks - {"code"}) + (["link"] if href is not None else []):
            end = at + 1
            while style.joined and end < len(runs) and (
                    runs[end][2] == href if name == "link" else name in runs[end][1]):
                end += 1
            reach[name] = end
        opens, closes = first and not out.strip(), last and at == len(runs) - 1
        if not reach:
            out += code_span(re.sub(r"\s*[\r\n]+\s*", " ", text)) if "code" in marks \
                else style.words(text, opens, closes, heading)
            at += 1
            continue
        # The widest mark goes outside. A link stays inside of nothing narrower than itself.
        name = max(reach, key=lambda mark: (reach[mark], mark == "link", mark == "italic"))
        inner = [(words, kinds - {name}, None if name == "link" else address)
                 for words, kinds, address in runs[at:reach[name]]]
        at = reach[name]
        whole = "".join(words for words, _, _ in inner)
        before = after = ""
        if whole.strip() and name != "link":
            # Markdown reads a mark only when it touches a word, so spaces go outside it.
            before = whole[:len(whole) - len(whole.lstrip())]
            after = whole[len(whole.rstrip()):]
            words, kinds, address = inner[0]
            inner[0] = (words.lstrip(), kinds, address)
            words, kinds, address = inner[-1]
            inner[-1] = (words.rstrip(), kinds, address)
            inner = [run for run in inner if run[0]]
        body = _write(inner, style, False, False, False)
        mark = {"bold": "**", "italic": style.slant}.get(name)
        out += before + (f"[{body}]({style.address(href)})" if name == "link"
                         else mark + body + mark) + after
    return out


def inline(nodes, style=STYLES[0], heading=False):
    lines, line = [], []
    for run in _runs(nodes) + [None]:
        if run:
            line.append(run)
            continue
        lines.append(line)
        line = []
    return "  \n".join(_write(line, style, True, True, heading) for line in lines)


# ---------------- does it read back? ----------------

def _bare(children):
    """Inline text with only the marks that Markdown has."""
    out = []
    for text, marks, href in (run or (" ", frozenset(), None) for run in _runs(children)):
        made = [{"type": name} for name in sorted(marks)]
        if href is not None:
            made.append({"type": "link", "attrs": {"href": href}})
        out.append({"type": "text", "text": text, "marks": made})
    return out


def held(node):
    """The blocks that Markdown should give back for this one, or None for a mixed shape."""
    kind, children = node.get("type"), node.get("content") or []

    def paragraphs(parent):
        return all(child.get("type") == "paragraph" for child in parent.get("content") or [])
    if kind == "paragraph":
        return [{"type": kind, "content": _bare(children)}]
    if kind == "heading":
        level = min(max(int((node.get("attrs") or {}).get("level") or 2), 1), 3)
        return [{"type": kind, "attrs": {"level": level}, "content": _bare(children)}]
    if kind in ("blockquote", "pullquote"):
        inner = []
        if not paragraphs(node):
            if kind == "blockquote" or any(child.get("type") != "text" for child in children):
                return None
            inner = _bare(children)
        else:
            for child in children:
                inner += ([{"type": "text", "text": " "}] if inner else []) \
                    + _bare(child.get("content"))
        return [{"type": "blockquote", "content": [{"type": "paragraph", "content": inner}]}]
    if kind in ("bullet_list", "ordered_list") and all(
            paragraphs(item) and len(item.get("content") or []) == 1 for item in children):
        order = (node.get("attrs") or {}).get("order")
        return [{"type": kind, "attrs": {"order": order}, "content": [
            {"type": "list_item", "content": [
                {"type": "paragraph", "content": _bare(item["content"][0].get("content"))}]}
            for item in children]}]
    if kind == "code_block":
        return [{"type": kind, "attrs": {"language": (node.get("attrs") or {}).get("language")},
                 "content": children}]
    if kind == "horizontal_rule":
        return [{"type": kind}]
    return None


def stream(nodes):
    """The words and marks of some blocks in one line, whatever the blocks around them are."""
    out = []

    def walk(node):
        children = node.get("content") or []
        if any(child.get("type") in ("text", "hard_break") for child in children):
            out.extend(_bare(children) + [{"type": "text", "text": " "}])
            return
        for child in children:
            walk(child)
    for node in nodes:
        walk(node)
    return compare.canon({"type": "paragraph", "content": out})


def reads_back(node, markdown):
    """Whether this Markdown converts to the same words, marks and shape as the block."""
    made = compare.blocks(Converter().convert(markdown)[0])
    wanted = held(node)
    if wanted is None:
        return stream(made) == stream([node])
    return [compare.canon(one) for one in made] \
        == [compare.canon(one) for one in compare.blocks(wanted)]


def download(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=90) as answer:
        return answer.read()


class ImageStore:
    """Downloads CDN images into a folder and hands back relative paths."""

    def __init__(self, folder, slug, prefix="", enabled=True):
        self.folder = Path(folder)
        self.slug = slug
        self.prefix = prefix
        self.enabled = enabled
        self.seen = {}
        self.failures, self.failed = [], set()
        self.hashes = {}                # what each file holds -> its address on Substack

    def fetch(self, url):
        if not self.enabled:
            return url
        if url in self.seen or url in self.failed:
            return self.seen.get(url)
        try:
            raw = download(url)
        except Exception as exc:                      # network, DNS, 404, timeout
            self.failed.add(url)
            self.failures.append(f"{url[:70]}: {exc}")
            return None
        # Substack serves webp and avif from urls ending in .png, so trust the
        # magic bytes and never the extension.
        extension = ("png" if raw[:8] == b"\x89PNG\r\n\x1a\n" else
                     "jpg" if raw[:3] == b"\xff\xd8\xff" else
                     "webp" if raw[8:12] == b"WEBP" else
                     "gif" if raw[:3] == b"GIF" else "png")
        stem = url.rstrip("/").split("/")[-1].split("?")[0]
        dims = DIMENSIONS.search(stem)
        name = f"{self.slug}-{len(self.seen) + 1:02d}"
        if dims:
            name += "-" + dims.group(1)
        self.folder.mkdir(parents=True, exist_ok=True)
        # A file that is already there stays, because the writer may have edited it.
        path, copy = self.folder / f"{name}.{extension}", 1
        while path.exists() and path.read_bytes() != raw:
            copy += 1
            path = self.folder / f"{name}-v{copy}.{extension}"
        path.write_bytes(raw)
        self.hashes[hashlib.sha256(raw).hexdigest()] = url
        relative = f"{self.prefix}{path.name}" if self.prefix else path.name
        self.seen[url] = relative
        return relative


WRITTEN = {"paragraph", "heading", "horizontal_rule", "blockquote", "bullet_list", "bulletList",
           "ordered_list", "orderedList", "code_block", "codeBlock", "pullquote"}


def block(node, images):
    """One block as Markdown, in the first style that converts back to the same block."""
    kind = node.get("type")
    if kind == "captionedImage":
        return _image(node, images)
    if kind not in WRITTEN:
        return f"<!-- substack node not representable in markdown: {kind} -->"
    for style in STYLES:
        out = write(node, images, style)
        if reads_back(node, out):
            return out
    return write(node, images, STYLES[4])


def _image(node, images):
    """A picture, with its caption as the alt text."""
    children = node.get("content") or []
    image = next((c for c in children if c.get("type") == "image2"), None)
    caption = next((c for c in children if c.get("type") == "caption"), None)
    if not image:
        return ""
    source = (image.get("attrs") or {}).get("src", "")
    relative = images.fetch(source)
    if not relative:
        return f"<!-- image failed to download: {source} -->"
    children = (caption or {}).get("content") or []
    wanted = stream([{"type": "paragraph", "content": children}])
    for style in STYLES:
        alt = inline(children, style)
        made = Converter().convert(f"![{alt}](https://x.dev/a.png)")[0]["content"]
        if len(made) == 1 and made[0]["type"] == "captionedImage" \
                and (stream(made) == wanted or alt.strip().lower() in PLACEHOLDER_ALT):
            return f"![{alt}]({relative})"
    return f"![{inline(children, STYLES[4])}]({relative})"


def write(node, images, style, depth=0):
    kind = node.get("type")
    children = node.get("content", [])

    if kind == "paragraph":
        return inline(children, style)
    if kind == "heading":
        level = min(max(int(node.get("attrs", {}).get("level", 2)), 1), 6)
        return "#" * level + " " + inline(children, style, heading=True)
    if kind == "horizontal_rule":
        return "---"
    if kind == "blockquote":
        inner = "\n\n".join(part for part in
                            (write(child, images, style, depth) for child in children) if part)
        return "\n".join("> " + line if line else ">" for line in inner.split("\n"))
    if kind in ("bullet_list", "bulletList", "ordered_list", "orderedList"):
        ordered = "ordered" in kind.lower()
        start = int((node.get("attrs") or {}).get("order") or 1)
        lines = []
        for offset, item in enumerate(children):
            body = ""
            for child in item.get("content", []):
                part = write(child, images, style, depth + 1)
                # An empty line in front of an inner list would end the outer one.
                gap = "\n" if "list" in child.get("type", "").lower() else "\n\n"
                body += (gap if body and part else "") + part
            bullet = f"{start + offset}. " if ordered else "- "
            pad = " " * len(bullet)
            first, *rest = body.split("\n")
            lines.append("  " * depth + bullet + first)
            lines += ["  " * depth + pad + line for line in rest]
        return "\n".join(lines)
    if kind in ("code_block", "codeBlock"):
        language = (node.get("attrs") or {}).get("language") or ""
        code = "".join(child.get("text", "") for child in children)
        fence = fence_for(code)
        return f"{fence}{language}\n{code}\n{fence}"
    if kind == "captionedImage":
        return _image(node, images)
    if kind == "pullquote":
        # The text sits in the node itself or in paragraphs inside it.
        inner = (inline(children, style) if all(child.get("type") == "text" for child in children)
                 else "\n\n".join(write(child, images, style, depth) for child in children)).strip()
        return "\n".join("> " + line if line else ">" for line in inner.split("\n"))
    return f"<!-- substack node not representable in markdown: {kind} -->"


def doc_to_markdown(body, images, skip_leading_images=0):
    """Convert a whole body. `skip_leading_images` drops template banners on top."""
    nodes = body.get("content", []) or []
    start = 0
    while start < len(nodes) and skip_leading_images > 0 \
            and nodes[start].get("type") == "captionedImage":
        start += 1
        skip_leading_images -= 1
    parts = [piece for piece in (block(node, images) for node in nodes[start:]) if piece]
    return "\n\n".join(parts).strip() + "\n"
