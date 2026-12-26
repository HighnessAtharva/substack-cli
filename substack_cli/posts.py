"""The rules that sit between a markdown file and a live Substack post.

Slug ownership, cover resolution, template wrapping, and the census of blocks
that markdown cannot rebuild. Everything here is about not losing content.
"""
import json
import re
from pathlib import Path
from urllib.parse import unquote

from . import compare, gate
from . import frontmatter as fm
from .errors import die
from .pm2md import download

# Node types the markdown converter can produce. Anything else in a live body
# was made in Substack's editor and cannot survive a regeneration from markdown.
MD_NODE_TYPES = {
    "doc", "paragraph", "heading", "code_block", "blockquote", "bullet_list",
    "ordered_list", "list_item", "horizontal_rule", "captionedImage", "image2",
    "text", "caption",
}

# Editor-only blocks this tool has met. It carries them over without reading them. A kind
# that is missing here could split a post the way a paywall does, so it stops the command.
EDITOR_KINDS = {
    "paywall", "subscribeWidget", "ctaCaption", "button", "pullquote", "poll", "video",
    "audio", "youtube2", "vimeo", "twitter2", "bluesky", "instagram", "tiktok", "spotify2",
    "soundcloud", "apple_podcast2", "embeddedPost", "embeddedPublication", "digestPostEmbed",
    "imageGallery", "install_substack_app", "comment", "community-chat", "directMessage",
    "footnote", "footnoteAnchor", "latex_block", "latex_rendered", "datawrapper",
    "github_gist", "fileEmbed", "recipe", "preformatted_block", "hard_break",
}

MARKER = "<!-- substack node not representable in markdown: {} -->"

SLUG_OK = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


# ---------------- frontmatter mapping ----------------

# The names that docs/api-notes.md lists. The tool called the last one `only_founding` once.
AUDIENCES = ("everyone", "only_paid", "founding")


def audience_name(value):
    return "founding" if value == "only_founding" else value


def article_audience(fields, path):
    """The audience in the file, or an empty string when the file sets none."""
    value = audience_name(fm.get(fields, "audience"))
    if value and value not in AUDIENCES:
        die(f"{Path(path).name} says `audience: {value}`. Use one of {', '.join(AUDIENCES)}. "
            f"Nothing was sent.")
    return value


def article_title(fields, path):
    return fm.get(fields, "title", "seo_title") or Path(path).stem


def article_subtitle(fields):
    return fm.get(fields, "subtitle", "seo_description", "description")


def article_slug(fields):
    return fm.get(fields, "slug", "url_slug").strip().strip("/")


def article_id(fields):
    value = str(fm.get(fields, "id"))
    return int(value) if value.isascii() and value.isdigit() and int(value) > 0 else None


def seo_payload(fields):
    """Substack's own SEO overrides, sent only when the file sets them.

    An absent field is omitted rather than blanked, so a value typed into the
    Substack UI survives a push from a file that has not caught up.
    """
    out = {}
    title = fm.get(fields, "search_engine_title", "seo_title")
    description = fm.get(fields, "search_engine_description", "seo_description")
    if title:
        out["search_engine_title"] = title
    if description:
        out["search_engine_description"] = description
    return out


def require_slug(fields, path):
    """The local file owns the public URL. This refuses to let Substack guess.

    Left alone, Substack derives a slug from the title and truncates it, and
    there is no redirect from the invented URL to the one you wanted.
    """
    slug = article_slug(fields)
    if not slug:
        die(f"{Path(path).name} has no `slug` in its frontmatter.\n\n"
            f"The slug is the public URL. Without one Substack invents a truncated\n"
            f"guess at publish time and the URL you wanted returns 404 with no\n"
            f"redirect. Add a line like:\n\n"
            f"    slug: my-post-url\n")
    if not SLUG_OK.match(slug):
        die(f"{Path(path).name} has an invalid slug: {slug!r}\n"
            f"Use lowercase words joined by single hyphens: my-post-url")
    return slug


def resolve_cover(fields, md_path):
    """The hero image path from `cover:` in frontmatter, relative to the file."""
    reference = fm.get(fields, "cover", "cover_image", "image")
    if not reference:
        return None
    if reference.startswith(("http://", "https://")):
        return reference
    path = (Path(md_path).parent / unquote(reference)).resolve()
    if not path.is_file():
        die(f"cover not found: {path}\n"
            f"(from `cover: {reference}` in {Path(md_path).name})")
    return path


# ---------------- slug enforcement ----------------

def require_same_address(draft, wanted, publication_url):
    """Refuse a write that would move the public address of a live post.

    enforce_slug writes the slug in the file, and on a live post Substack applies it at
    once. The old address then returns 404 with no redirect, so a changed line in a file
    must never do that on its own.
    """
    live = draft.get("slug")
    if not draft.get("is_published") or live == wanted:
        return
    post_id = draft.get("id")
    was = f"{publication_url}/p/{live}" if live else "an address Substack did not report"
    die(f"post {post_id} is live at {was}\n"
        f"Your file says `slug: {wanted}`, which would move it. The old address would "
        f"return 404 with no redirect. Nothing was sent.\n\n"
        + (f"To keep the address, write `slug: {live}` in the file.\n" if live else "")
        + f"To move it on purpose: substack set {post_id} --slug {wanted} --yes")


def enforce_slug(client, post_id, wanted, stage, was=None, log=print):
    """Read the live slug back and force it if Substack changed or dropped it.

    Two distinct failures. POST /drafts silently DROPS the slug field, so a new
    draft comes back with slug null and Substack fills in a truncated guess at
    publish time. And a slug set by PUT can still be overridden later. Null is
    never acceptable, it is the invented slug waiting to happen. `was` is the slug before
    the command, so a slug that the writer changed is not blamed on Substack.
    """
    live = client.draft(post_id).get("slug")
    if live == wanted:
        return wanted
    if live is None:
        log(f"  slug was empty after {stage}, setting '{wanted}'")
    elif live == was:
        log(f"  your file changes the slug from '{live}' to '{wanted}'")
    else:
        log(f"  Substack set the slug to '{live}' after {stage}, forcing '{wanted}' back")
    # A slug PUT returns 400 when the post already holds that slug, so this only
    # runs when the two differ.
    post = Post(client, post_id)
    gate.send(client, [gate.Step("PUT", f"/drafts/{post_id}", {"slug": wanted})], post,
              gate.Intent.from_now(post, address=wanted))
    live = client.draft(post_id).get("slug")
    if live != wanted:
        die(f"could not hold the slug: Substack reports '{live}', wanted '{wanted}'. "
            f"Fix it in the editor before sharing the URL.")
    log(f"  slug corrected to '{wanted}'")
    return wanted


# ---------------- templates ----------------

COVER_SLOT = re.compile(r"^[«<\[]*\s*cover\s*[»>\]]*$", re.I)


def _is_cover_placeholder(node):
    if node.get("type") != "paragraph":
        return False
    children = node.get("content") or []
    if len(children) != 1 or children[0].get("type") != "text":
        return False
    return bool(COVER_SLOT.match(children[0].get("text", "").strip()))


def find_template(client, name):
    """(name, head, tail) of a saved post template.

    Everything up to and including the template's subscribe widget goes above the article,
    and the rest goes under it.
    """
    available = client.templates()
    if not available:
        die("This account has no saved post templates. Create one in Substack "
            "(new post > ... > Save as template), or drop --template.")
    chosen = next((t for t in available
                   if t["name"].strip().lower() == name.strip().lower()), None)
    if not chosen:
        names = ", ".join(t["name"] for t in available)
        die(f"No post template named '{name}'. Available: {names}")
    content = read_doc(chosen["body"], f"the template '{chosen['name']}'")["content"]
    split_at = next((i for i, node in enumerate(content)
                     if node["type"] == "subscribeWidget"), len(content) - 1)
    return chosen["name"], content[:split_at + 1], content[split_at + 1:]


def fill_cover(head, cover_url):
    """(head, note) with the «COVER» paragraph swapped for the cover, or taken out.

    Left alone it publishes the literal text «COVER».
    """
    out, note = [], "no cover slot"
    for node in head:
        if not _is_cover_placeholder(node):
            out.append(node)
        elif cover_url:
            out.append({"type": "captionedImage", "content": [
                {"type": "image2", "attrs": {"src": cover_url}}]})
            note = "cover inlined"
        else:
            note = "cover slot dropped, no cover found"
    return out, note


def holds_template(doc, markers, nodes):
    """Whether an article already contains the text and the blocks of a template.

    A pulled file does, because `pull` writes the whole post. Adding the template again
    would print the greeting and the sign-off twice.
    """
    texts = [compare.words_of(node) for node in nodes
             if node.get("type") in MD_NODE_TYPES and not _is_cover_placeholder(node)
             and compare.words_of(node)]
    kinds = [node["type"] for node in nodes if node.get("type") not in MD_NODE_TYPES]
    here = [compare.words_of(node) for node in doc["content"]]
    marked = [marker["kind"] for marker in markers]
    return bool(texts or kinds) and all(text in here for text in texts) \
        and all(marked.count(kind) >= kinds.count(kind) for kind in kinds)


# ---------------- preserving editor-only blocks ----------------

def node_text(node):
    """Flattened text of a node."""
    out = []

    def walk(current):
        if current.get("type") == "text":
            out.append(current.get("text", ""))
        for child in current.get("content", []) or []:
            walk(child)

    walk(node)
    return "".join(out).strip()


def _is_text(node):
    """Blocks the file spells out. `pull` writes a pullquote as a quote."""
    return node.get("type") in MD_NODE_TYPES or node.get("type") == "pullquote"


class Native:
    """One editor-only block, and what it stands behind on Substack.

    A video is an upload and an embed carries a whole payload. Neither can be written in
    Markdown, so the block travels unread and only its place has to be found again.
    `anchor` is the text above it. `behind` is a template block right above it.
    """

    def __init__(self, node, anchor, behind, texts):
        self.node, self.kind = node, node.get("type")
        self.anchor, self.behind = anchor, behind
        self.unique = texts.count(anchor) < 2
        self.unique_start = len(anchor) > 60 \
            and sum(text[:60] == anchor[:60] for text in texts) == 1


def extract_natives(body, supplied=()):
    """The top-level blocks that Markdown cannot rebuild, in order.

    `supplied` lists the blocks that a template puts back by itself. They are matched
    whole, so a "Buy my book" button stays when the template holds a "Share" button. A
    pullquote is left out, because `pull` writes it as a quote.
    """
    left = [compare.key(node) for node in supplied]
    content = body.get("content", []) or []
    texts = [node_text(node) for node in content if _is_text(node)]
    natives, anchor, behind = [], "", None
    for node in content:
        if _is_text(node):
            if node_text(node):
                anchor, behind = node_text(node), None
            continue
        if compare.key(node) in left:
            left.remove(compare.key(node))
            behind = node
            continue
        natives.append(Native(node, anchor, behind, texts))
    return natives


def pick_blocks(natives, names):
    """The blocks that the writer named with --drop-block, and a line for each bad name.

    A name is a kind, such as `video`. When the post holds several of that kind, a number
    says which one: `video:2`.
    """
    found, lines = [], []
    for name in names:
        kind, _, number = name.partition(":")
        same = [native for native in natives if native.kind == kind]
        if number.isdigit() and 0 < int(number) <= len(same):
            found.append(same[int(number) - 1])
        elif len(same) == 1 and not number:
            found += same
        elif same:
            lines.append(f"--drop-block {name} fits {len(same)} blocks. Name one: " + ", ".join(
                f"--drop-block {kind}:{at} ({compare.describe(native.node)})"
                for at, native in enumerate(same, 1)))
        else:
            there = ", ".join(sorted({native.kind for native in natives})) or "none"
            lines.append(f"--drop-block {name} fits no block. Substack holds: {there}")
    return found, lines


def block_name(natives, native):
    """What --drop-block calls this block."""
    same = [other for other in natives if other.kind == native.kind]
    return native.kind if len(same) == 1 else f"{native.kind}:{same.index(native) + 1}"


def _spot(content, native):
    """The position in `content` where a block goes, or None when the text cannot tell."""
    if native.behind is not None:
        wanted = compare.key(native.behind)
        found = [at for at, node in enumerate(content) if compare.key(node) == wanted]
        if len(found) == 1:
            return found[0] + 1
    if not native.anchor:
        return 0                        # it led the article, so it goes back on top
    if not native.unique:
        return None
    texts = {at: node_text(node) for at, node in enumerate(content) if _is_text(node)}
    found = [at for at, text in texts.items() if text == native.anchor]
    if not found and native.unique_start:                # the end of the paragraph changed
        found = [at for at, text in texts.items() if text[:60] == native.anchor[:60]]
    return found[0] + 1 if len(found) == 1 else None


def match_markers(natives, markers, known=None):
    """{position of a block: position of its marker}.

    A marker names only a kind. When a file holds one marker for each block of that kind,
    they pair in order, so a block follows its marker wherever the writer moved it. When
    the counts differ, `known` helps: it holds the block that each marker stood for at the
    last sync. A marker that stays open then decides nothing, and the text decides.
    """
    pairs = {}
    for kind in {marker["kind"] for marker in markers}:
        kinds = [at for at, native in enumerate(natives) if native.kind == kind]
        slots = [at for at, marker in enumerate(markers)
                 if marker["kind"] == kind and not marker.get("nested")]
        stood = (known or {}).get(kind, [])
        if len(kinds) == len(slots):
            pairs.update(zip(kinds, slots))
        elif len(stood) == len(slots):
            keys = [compare.key(natives[at].node) for at in kinds]
            for slot, form in zip(slots, stood):
                if form and keys.count(form) == stood.count(form) == 1:
                    pairs[kinds[keys.index(form)]] = slot
    return pairs


def marker_forms(natives, markers, known=None):
    """{kind: the block each marker stands for now}, saved for the next match_markers."""
    answers = {slot: at for at, slot in match_markers(natives, markers, known).items()}
    out = {}
    for slot, marker in enumerate(markers):
        if not marker.get("nested"):
            out.setdefault(marker["kind"], []).append(
                compare.key(natives[answers[slot]].node) if slot in answers else None)
    return out


def place_natives(doc, natives, markers=(), known=None):
    """Put editor-only blocks back at their marker, or after the text they followed.

    Returns (document, lost). `lost` holds each block whose place the file does not tell.
    Nothing is guessed: a paywall in the wrong place would show paid text to everyone.
    """
    content = list(doc.get("content", []))
    pairs = match_markers(natives, markers, known)
    slots, lost = {}, []
    for at, native in enumerate(natives):
        spot = markers[pairs[at]]["index"] if at in pairs else _spot(content, native)
        if spot is None:
            lost.append(native)
            continue
        slots.setdefault(spot, []).append((pairs.get(at, -1), at))
    out, order = [], []
    for index in range(len(content) + 1):
        here = slots.get(index, [])
        by_marker = all(marker >= 0 for marker, _ in here)
        for _, at in sorted(here, key=lambda slot: slot if by_marker else slot[1]):
            out.append(natives[at].node)
            order.append(at)
        out += content[index:index + 1]
    loose = [at for at in order if at not in pairs]
    if loose and order != sorted(order):
        # Some blocks changed places and the markers do not cover all of them.
        lost += [native for at, native in enumerate(natives)
                 if at not in pairs and native not in lost]
    return {"type": "doc", "content": out}, lost


def unmatched_markers(doc, markers):
    """{kind: count} of the marker lines that no block in the document answers."""
    there = native_census(doc)
    wanted = {}
    for marker in markers:
        wanted[marker["kind"]] = wanted.get(marker["kind"], 0) + 1
    return {kind: count - there.get(kind, 0) for kind, count in wanted.items()
            if count > there.get(kind, 0)}


def unknown_kinds(docs, allowed=()):
    """Kinds of block that this tool never met, and a paywall in an unusual place."""
    known = MD_NODE_TYPES | EDITOR_KINDS | set(allowed)
    found = set()
    for doc in docs:
        found |= set(native_census(doc)) - known
        top = sum(node.get("type") == "paywall" for node in doc.get("content") or [])
        if native_census(doc).get("paywall", 0) > top:
            found.add("a paywall inside another block")
    return sorted(found)


def native_census(body):
    """Count every node type in a live body that markdown cannot express."""
    counts = {}

    def walk(node):
        if isinstance(node, dict):
            kind = node.get("type")
            if kind and kind not in MD_NODE_TYPES:
                counts[kind] = counts.get(kind, 0) + 1
            for child in node.get("content", []) or []:
                walk(child)
        elif isinstance(node, list):
            for child in node:
                walk(child)

    walk(body)
    return counts


def image_census(body):
    """Every image src in a body, in document order."""
    found = []

    def walk(node):
        if isinstance(node, dict):
            if node.get("type") == "image2":
                source = (node.get("attrs") or {}).get("src")
                if source:
                    found.append(source)
            for child in node.get("content", []) or []:
                walk(child)
        elif isinstance(node, list):
            for child in node:
                walk(child)

    walk(body)
    return found


class PaidPictures:
    """The pictures that only paid readers see now, read once and only when needed."""

    def __init__(self, post):
        self.post, self.held, self.unread = post, None, []

    def addresses(self):
        if not self.post:
            return []
        paid_post = audience_name(self.post.get("audience") or "everyone") != "everyone"
        found = []
        for doc in (self.post.live, self.post.staging):
            if doc:
                free, paid = compare.split_at_paywall(doc)
                if paid is None:
                    paid = free if paid_post else []
                found += image_census({"content": paid})
        return list(dict.fromkeys(src for src in found if src.startswith(("http://", "https://"))))

    def twin(self, raw, name):
        """(the address of the paid picture that shows the same, lines that stop the write)."""
        if self.held is None:
            self.held = {}
            for src in self.addresses():
                try:
                    self.held[src] = download(src)
                except Exception as exc:              # network, DNS, 404, timeout
                    self.unread.append(f"{src} ({exc})")
        found = next((src for src, held in self.held.items() if same_picture(raw, held)), None)
        if found or not self.unread:
            return found, []
        return None, [f"could not read a paid picture of this post, so nothing can say whether "
                      f"{name} is the same picture: {self.unread[0]}. Check your connection and "
                      f"run this again"]


def same_picture(one, two):
    """Whether two files show the same picture. A new size or format still counts.

    Without Pillow only two equal files count.
    """
    if one == two:
        return True
    try:
        import io

        from PIL import Image, ImageChops, ImageStat
        looks = [Image.open(io.BytesIO(raw)).convert("RGB") for raw in (one, two)]
        if abs(looks[0].width / looks[0].height - looks[1].width / looks[1].height) > 0.02:
            return False
        looks = [look.resize((96, 96)) for look in looks]
        apart = ImageChops.difference(*looks)
        return max(ImageStat.Stat(apart).mean) < 2 and max(
            high for _, high in apart.getextrema()) < 48
    except Exception:                   # no Pillow, or a format it cannot read
        return False


def read_doc(body, where):
    """A stored document, parsed and checked. An answer that cannot be read stops here."""
    found = body
    if isinstance(body, str):
        try:
            found = json.loads(body)
        except ValueError:
            found = None

    def sound(node):
        if not isinstance(node, dict) or not isinstance(node.get("type"), str):
            return False
        children = node.get("content")
        return (node["type"] != "text" or isinstance(node.get("text"), str)) \
            and isinstance(node.get("attrs") or {}, dict) \
            and isinstance(node.get("marks") or [], list) \
            and all(isinstance(mark, dict) for mark in node.get("marks") or []) \
            and (children is None or isinstance(children, list)
                 and all(sound(child) for child in children))

    if not (sound(found) and found["type"] == "doc"):
        die(f"could not read {where}, so nothing was compared and nothing was sent. "
            f"Open the post in Substack's editor to check it.")
    return dict(found, content=found.get("content") or [])


ALWAYS = ("is_published", "slug", "draft_title", "draft_subtitle", "draft_body")
WHEN_LIVE = ("title", "subtitle", "body")


class Post:
    """One post as Substack holds it at one moment, checked before anyone trusts it."""

    WATCHED = ALWAYS + WHEN_LIVE + (
        "cover_image", "search_engine_title", "search_engine_description", "audience",
        "email_sent_at")

    def __init__(self, client, post_id, record=None):
        self.id, self.record = post_id, record or client.draft(post_id)
        if not isinstance(self.record, dict):
            die(f"could not read post {post_id}. Nothing was sent.")
        needed = ALWAYS + (WHEN_LIVE if self.record.get("is_published") else ())
        absent = [name for name in needed if name not in self.record]
        if absent:
            die(f"could not read post {post_id} in full: Substack's answer lacks "
                f"{', '.join(absent)}. Nothing was sent.")
        self.published = bool(self.record["is_published"])
        self.slug = self.record["slug"]
        self.live = read_doc(self.record["body"], f"the live text of post {post_id}") \
            if self.published else None
        staged = self.record["draft_body"]
        self.staging = {"type": "doc", "content": []} if staged in (None, "") \
            else read_doc(staged, f"the staging text of post {post_id}")
        self.title = self.record["title"] if self.published else self.record["draft_title"]
        self.title = self.title or self.record["draft_title"] or "(untitled)"

    def get(self, name):
        return self.record.get(name)

    def copy(self, name):
        """One of the two texts of the post, in the form of a saved copy."""
        prefix = "draft_" if name == "staging" else ""
        return {"title": self.get(prefix + "title"), "subtitle": self.get(prefix + "subtitle"),
                "body": self.live if name == "live" else self.staging}

    def state(self):
        return {name: self.record.get(name) for name in self.WATCHED}


def still_the_same(client, post):
    """Read the post once more, right before a write, and stop when anything moved."""
    now = Post(client, post.id)
    changed = [name for name, value in post.state().items() if now.state()[name] != value]
    if changed:
        die(f"post {post.id} changed on Substack while this command ran "
            f"({', '.join(changed)}). Nothing was sent. Run the command again to compare "
            f"with the new version.")
    return now
