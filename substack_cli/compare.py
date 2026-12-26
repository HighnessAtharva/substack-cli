"""The three-way comparison that every write goes through.

Three documents take part. The ancestor is what the file stood for after its last pull,
push or update. `theirs` is the copy on Substack now. `mine` is the exact document that
the command would write. A difference between the ancestor and `mine` is the writer's own
edit, so it raises no alarm. A difference between the ancestor and `theirs` came from
somewhere else, and it is a loss when `mine` would undo it. Without an ancestor nobody can
tell the two apart, so any difference between `theirs` and `mine` counts.

Blocks are compared whole: text, marks, link targets, attributes and order. Three things
are left out on purpose, because no reader can see them: empty paragraphs, the length of a
gap between two words, and the two names Substack uses for bold and for italic.
"""
import difflib
import json
import re
from collections import Counter
from urllib.parse import unquote

MARK_NAMES = {"strong": "bold", "em": "italic", "strike": "strikethrough"}
LABELS = {
    "heading": "heading", "blockquote": "quote", "code_block": "code block",
    "bullet_list": "bullet list", "ordered_list": "numbered list", "list_item": "list item",
    "caption": "caption", "horizontal_rule": "dividing line", "paragraph": "paragraph",
    "captionedImage": "image", "hard_break": "line break",
}
LEAVES = {"paragraph", "heading", "code_block", "caption"}
PROXIED = re.compile(r"^https://substackcdn\.com/image/fetch/[^/]+/(https?(?::|%3A).+)$", re.I)
# Scripts without spaces count each character as a word.
DENSE = "\u0e00-\u0eff\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af"
WORD = re.compile(f"[{DENSE}]|[^\\W{DENSE}]+")
RUN = 5                                 # this many paid words in a row count as paid text
ADDRESS = re.compile(r"https?://[^\s<>\"')\]]*[^\s<>\"')\].,;:!?]")
# These blocks look the same in every post, so moving one shows nothing.
PUBLIC_KINDS = {"subscribeWidget", "ctaCaption", "paywall"}
# What Substack notes about a picture file. A reader cannot see it.
FILE_FACTS = {"height", "width", "bytes", "type", "topImage", "belowTheFold",
              "internalRedirect", "isProcessing"}
# Sizing belongs to one picture, so a new picture starts without it.
SIZING = ("resizeWidth", "imageSize", "fullscreen", "align", "alt", "title")
# Words that any letter uses. Text made of these alone gives nothing away.
EVERYDAY = frozenset("""
a about after again all also am an and any are as at back be because been before being but by
can could day did do does doing done down each even ever every everyone everybody few first for
from get go going good got had has have he her here him his how i if in into is it its it's
just know last let like ll look m made make many may me more most much my new next no not now
of off on once one only or other our out over own people please re really s said same see she
should so some still such t take than that the their them then there these they thing things
think this those through time to today too two under until up us ve very vs want was way we week
weekly well were what when where which while who will with without work would year yes yet you
your yours
archive article bonus chapter comment comments community conclusion coming edition email episode
extra feedback free friend friends hello hi hope inbox intro introduction issue join letter like
link links love member members month monthly newsletter note notes paid part piece post posts
read reader readers reading recap resources save section share sharing sign soon stay story
subscribe subscribed subscriber subscribers subscribing subscription substack summary support
supporter supporters supporting takeaways thank thanks tuned upgrade video weekend welcome
write writing
become becoming below button click consider enjoy enjoyed forward found helpful hit leave liked
offer question questions reply send subscribes tap tell thought thoughts useful
""".split())


# ---------------- one form for each block ----------------

def clip(text, limit=80):
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[:limit - 3].rstrip() + "..."


def original_address(src):
    """The address behind Substack's image proxy, which shows the same picture."""
    found = PROXIED.match(src or "")
    return unquote(found.group(1)) if found else src


def _attrs(kind, attrs):
    out = {}
    for name, value in (attrs or {}).items():
        if value is None or value == "" or value is False:
            continue
        if (name, value) in (("textAlign", "left"), ("order", 1), ("start", 1)):
            continue
        if kind == "image2" and name in FILE_FACTS:
            continue
        if kind == "link" and name in ("target", "rel", "class"):
            continue
        out[name] = original_address(value) if kind == "image2" and name == "src" else value
    return out


def _mark(mark):
    kind = MARK_NAMES.get(mark.get("type"), mark.get("type"))
    attrs = _attrs(kind, mark.get("attrs"))
    return [kind, attrs] if attrs else [kind]


def canon(node):
    """The block with every difference that a reader cannot see taken out."""
    kind = node.get("type")
    out = {"type": kind}
    attrs = _attrs(kind, node.get("attrs"))
    if attrs:
        out["attrs"] = attrs
    extra = {name: value for name, value in node.items()
             if name not in ("type", "attrs", "content", "text", "marks")}
    if extra:
        out["extra"] = extra
    children = []
    for child in node.get("content") or []:
        if child.get("type") != "text":
            children.append(canon(child))
            continue
        marks = sorted((_mark(mark) for mark in child.get("marks") or []), key=json.dumps)
        text = child.get("text", "")
        if children and children[-1].get("type") == "text" and children[-1]["marks"] == marks:
            children[-1]["text"] += text
        elif text:
            children.append({"type": "text", "text": text, "marks": marks})
    if kind != "code_block":
        _collapse(children)
    children = [child for child in children if child.get("type") != "text" or child["text"]]
    if children:
        out["content"] = children
    return out


def _collapse(children):
    """One space for each gap, and none at the two ends of a block."""
    space = True
    texts = [child for child in children if child.get("type") == "text"]
    for child in texts:
        text = re.sub(r"\s+", " ", child["text"])
        child["text"] = text[1:] if space and text.startswith(" ") else text
        space = child["text"].endswith(" ") if child["text"] else space
    for child in reversed(texts):
        child["text"] = child["text"].rstrip(" ")
        if child["text"]:
            break


def key(node):
    return json.dumps(canon(node), sort_keys=True, ensure_ascii=False)


def blocks(doc):
    """The top-level blocks of a document, without the empty paragraphs."""
    nodes = doc if isinstance(doc, list) else (doc or {}).get("content") or []
    return [node for node in nodes if canon(node) != {"type": "paragraph"}]


def leaves(node):
    """The text of each paragraph, heading, caption and code block inside a block."""
    if node.get("type") in LEAVES or any(child.get("type") == "text"
                                         for child in node.get("content") or []):
        yield "".join(child.get("text", "") if child.get("type") == "text" else " "
                      for child in node.get("content") or [])
        return
    for child in node.get("content") or []:
        yield from leaves(child)


def facts(node):
    """What Substack knows about the picture files in a block."""
    own = {name: value for name, value in (node.get("attrs") or {}).items()
           if node.get("type") == "image2" and name in FILE_FACTS}
    return [own] + [fact for child in node.get("content") or [] for fact in facts(child)]


def words_of(node):
    return " ".join(" ".join(leaves(node)).split())


# ---------------- sentences for a person ----------------

def describe(node):
    kind = node.get("type")
    if kind == "captionedImage":
        found = [child for child in node.get("content") or [] if child.get("type") == "image2"]
        return "image " + " ".join(str((child.get("attrs") or {}).get("src")) for child in found)
    if kind in LABELS:
        said = words_of(node)
        return LABELS[kind] + (f' "{clip(said)}"' if said else "")
    attrs = canon(node).get("attrs")
    said = words_of(node)
    detail = json.dumps(attrs, ensure_ascii=False) if attrs else f'"{said}"' if said else ""
    return f"{kind} block {clip(detail, 120)}".rstrip()


def features(node):
    """Everything in a block besides its words, each as a short phrase."""
    found = Counter()

    def walk(current, lists):
        kind = current.get("type")
        attrs = dict(current.get("attrs") or {})
        if kind in ("bullet_list", "ordered_list") and lists:
            found["nested list"] += 1
        if kind == "image2":
            found[f"image {attrs.pop('src', '')}"] += 1
        elif kind in LABELS:
            found[LABELS[kind]] += 1
        elif kind and kind != "text":
            found[f"{kind} block {clip(json.dumps(attrs, ensure_ascii=False), 120)}"
                  if attrs else f"{kind} block"] += 1
            attrs = {}
        for name, value in attrs.items():
            label = "first number" if name in ("order", "start") else name
            found[f"{label} {clip(value)}"] += 1
        for child in current.get("content") or []:
            for mark in child.get("marks") or [] if child.get("type") == "text" else []:
                target = mark[1].get("href") if len(mark) > 1 else None
                what = f"link to {target}" if mark[0] == "link" else mark[0]
                found[f'{what} on "{clip(child["text"], 40)}"'] += 1
            walk(child, lists + (kind in ("bullet_list", "ordered_list")))

    walk(canon(node), 0)
    return found


def word_changes(before, after):
    old, new = words_of(before).split(), words_of(after).split()
    out = []
    for tag, a, b, c, d in difflib.SequenceMatcher(None, old, new, autojunk=False).get_opcodes():
        if tag in ("delete", "replace"):
            now = f', and your file has "{clip(" ".join(new[c:d]))}"' if d > c else ""
            out.append(f'the words "{clip(" ".join(old[a:b]))}"{now}')
    return out


def likeness(one, two):
    if one.get("type") == two.get("type") and not words_of(one) and not words_of(two):
        return 0.5
    return difflib.SequenceMatcher(None, words_of(one).split(), words_of(two).split(),
                                   autojunk=False).ratio()


def explain(node, others):
    """What `node` holds that the closest block of `others` lacks, as lines."""
    best = max(others, key=lambda other: likeness(node, other), default=None)
    if best is None or likeness(node, best) < 0.5 or not words_of(node):
        return [describe(node)]
    lines = word_changes(node, best) + list(features(node) - features(best))
    if not lines:                       # `best` only adds something to this block
        more = word_changes(best, node) + list(features(best) - features(node))
        return [f"your file adds {', '.join(more)}, to the {describe(node)}"]
    return [f"{line}, in the {describe(node)}" for line in lines]


def listing(lines, limit=12):
    """The lines indented under a heading, cut short with a count."""
    shown = ["  " + line for line in lines[:limit]]
    if len(lines) > limit:
        shown.append(f"  and {len(lines) - limit} more")
    return shown


# ---------------- the comparison ----------------

def _pairs(one, two):
    matcher = difflib.SequenceMatcher(None, one, two, autojunk=False)
    return {start + at: other + at for start, other, size in matcher.get_matching_blocks()
            for at in range(size)}


def _within(sequence, allowed):
    """`sequence` cut down to the items that `allowed` also holds, count for count."""
    left, out = Counter(allowed), []
    for item in sequence:
        if left[item] > 0:
            left[item] -= 1
            out.append(item)
    return out


def conflicts(ancestor, theirs, mine):
    """Lines for each change on Substack that writing `mine` would undo.

    A change on Substack adds a block, removes a block or moves a block, and an edited
    block is one removed and one added. So three questions cover every change. Each one
    looks at the whole post, because the writer may have moved the same block.
    """
    theirs, mine = blocks(theirs), blocks(mine)
    t, m = [key(node) for node in theirs], [key(node) for node in mine]
    if t == m:
        return []
    if ancestor is None:
        return _every_difference(theirs, mine, t, m)
    ancestor = blocks(ancestor)
    a = [key(node) for node in ancestor]
    if a == t:
        return []
    node_of = dict(zip(a + m + t, ancestor + mine + theirs))
    was, now, new = Counter(a), Counter(t), Counter(m)
    others = [node_of[item] for item in new - now]
    edited = [node_of[item] for item in new - now - was]
    lines = []

    for item in now - was:              # added on Substack
        if new[item] < now[item]:
            lines += explain(node_of[item], others)
    for item in was - now:              # removed on Substack, and an edited version counts
        node = node_of[item]
        if new[item] > now[item] or words_of(node) and any(
                likeness(node, other) >= 0.4 for other in edited):
            lines.append(f"{describe(node)}: Substack no longer has it, and your file would "
                         f"bring it back")
    before, after = _within(a, t), _within(t, a)
    if before != after:                 # moved on Substack
        still = _pairs(before, after)
        moved = [item for at, item in enumerate(before) if at not in still]
        gone = [item for item in moved if not new[item]]
        if gone or _within(after, m) != _within(m, after):
            lines += [f"the new place of the {describe(node_of[item])}"
                      for item in dict.fromkeys(gone or moved)]
    return lines


def _every_difference(theirs, mine, t, m):
    lines = []
    matcher = difflib.SequenceMatcher(None, t, m, autojunk=False)
    for tag, a, b, c, d in matcher.get_opcodes():
        if tag == "equal":
            continue
        for node in theirs[a:b]:
            lines += explain(node, mine[c:d])
        for node in mine[c:d]:
            if not any(likeness(node, other) >= 0.5 and words_of(node) for other in theirs[a:b]):
                lines.append(f"your file adds the {describe(node)}")
    return lines


def missing(theirs, mine):
    """Lines for what `theirs` holds and `mine` lacks. Additions in `mine` are fine."""
    theirs, mine = blocks(theirs), blocks(mine)
    t, m = [key(node) for node in theirs], [key(node) for node in mine]
    found = _pairs(t, m)
    rest = [node for at, node in enumerate(mine) if at not in found.values()]
    return [line for at, node in enumerate(theirs) if at not in found
            for line in explain(node, rest)]


# ---------------- formatting that Markdown cannot hold ----------------

def pair_up(made, origin):
    """Match what a file converts to with the blocks it was pulled from.

    Returns ({position in made: original block}, [original blocks without a match]). The
    first holds only the blocks that changed on the way through Markdown. One block can
    come back as several, such as a list item with two paragraphs. Then the first of them
    holds the original, and the others hold None.
    """
    made, origin = blocks(made), blocks(origin)
    one, two = [key(node) for node in made], [key(node) for node in origin]
    found = _pairs(one, two)

    def close(same):
        """Pair up what is left between two known pairs."""
        stops = sorted(found.items()) + [(len(made), len(origin))]
        a = b = 0
        for x, y in stops:
            left, right = list(range(a, x)), list(range(b, y))
            if left and right:
                same(left, right)
            a, b = x + 1, y + 1

    def by_words(left, right):
        for at, other in _pairs([words_of(made[i]) or str(i) for i in left],
                                [words_of(origin[i]) or f"-{i}" for i in right]).items():
            found[left[at]] = right[other]

    def by_place(left, right):
        if len(left) == len(right):
            found.update(zip(left, right))

    several = {}

    def by_group(left, right):
        for other in right:
            wanted = words_of(origin[other])
            for start in left:
                size = next((size for size in range(2, len(left) + 1) if start + size - 1 in left
                             and " ".join(words_of(made[start + n]) for n in range(size))
                             == wanted), 0)
                if wanted and size:
                    found[start] = other
                    several.update({start + n: None for n in range(1, size)})
                    break

    close(by_words)
    close(by_group)
    close(by_place)
    kept = {at: origin[other] for at, other in found.items()
            if at not in several
            and (one[at] != two[other] or facts(made[at]) != facts(origin[other]))}
    kept.update(several)
    return kept, [node for at, node in enumerate(origin) if at not in found.values()]


YOURS = ", and you edited that block"


def restore(raw, made, kept):
    """Put the original block back wherever the file still converts to the same thing.

    Returns (document, lines). The lines name formatting that disappears because the
    writer edited a block that Markdown cannot hold in full. A picture keeps its size and
    alt text when only the caption changes, and a pull quote stays one.
    """
    nodes, made = blocks(raw), blocks(made)
    r, was = [key(node) for node in nodes], [key(node) for node in made]
    matcher = difflib.SequenceMatcher(None, was, r, autojunk=False)
    codes = matcher.get_opcodes()
    same = {b: a for a, b in _pairs(was, r).items()}
    out, used = list(nodes), set()
    split, lines = {}, []               # {the first block of a group: the group}
    for before in sorted(kept):
        if kept[before] is None:
            split[max(at for at in kept if at < before and kept[at])].append(before)
        else:
            split[before] = [before]
    for first, group in split.items():
        if len(group) == 1:
            continue
        used.update(group)
        forms = [was[at] for at in group]
        spot = next((at for at in range(len(r)) if r[at:at + len(group)] == forms), None)
        if spot is not None:
            out[spot:spot + len(group)] = [kept[first]] + [None] * (len(group) - 1)
        elif any(form in r for form in forms):
            lines.append(cannot_hold(kept[first], [made[at] for at in group]) + YOURS)
    for at, before in same.items():
        if before in kept and before not in used:
            out[at] = kept[before]
            used.add(before)
    for before in sorted(set(kept) - used):              # the writer moved it
        spot = next((at for at in range(len(r)) if at not in same and r[at] == was[before]), None)
        if spot is not None:
            same[spot] = before
            out[spot] = kept[before]
            used.add(before)
    taken = set()
    for before in sorted(set(kept) - used):
        spots = next(range(c, d) for tag, a, b, c, d in codes if a <= before < b)
        near = [nodes[at] for at in spots if at not in same and at not in taken]
        shown = _picture(made[before]) and _media([made[before]])
        best = next((node for node in near if shown and _media([node]) == shown), None)
        if best is None:
            best = max(near, key=lambda node: likeness(made[before], node), default=None)
            if best is None or (words_of(made[before]) and likeness(made[before], best) < 0.3):
                continue                                 # the writer removed the block
        taken.add(next(at for at in spots if nodes[at] is best))
        held = _carry(kept[before], made[before], best)
        if held:
            out[next(at for at in spots if nodes[at] is best)] = held
        elif not _swapped(kept[before], made[before], best):
            lines.append(cannot_hold(kept[before], [made[before]]) + YOURS)
    return {"type": "doc", "content": [node for node in out if node]}, lines


def cannot_hold(node, made):
    """What the Markdown for this block leaves out, as one line."""
    lost = list(features(node) - sum((features(one) for one in made), Counter()))
    said = " ".join(words_of(one) for one in made)
    lost += [f"the words as they are ({line})" for one in made[:1]
             for line in word_changes(node, one)] if said.split() != words_of(node).split() else []
    return f"the {describe(node)}: Markdown cannot hold {', '.join(lost) or 'its exact shape'}"


def _picture(node):
    found = [child for child in node.get("content") or [] if child.get("type") == "image2"]
    return found[0] if node.get("type") == "captionedImage" and len(found) == 1 else None


def _swapped(old, made, new):
    """Whether the writer put another picture there. Sizing belongs to one picture."""
    if not (_picture(old) and _picture(new)) or _media([old]).keys() == _media([new]).keys():
        return False
    return not [line for line in features(old) - features(made) - features(new)
                if not line.startswith(SIZING + ("caption",))]


def _carry(old, made, new):
    """The edited block with everything of `old` that the edit did not touch, or None.

    `made` is what the file gave for this block before the edit, and `new` is the edit.
    """
    if key(old) == key(made):           # only facts about a picture file differ
        return new
    one, two = _picture(old), _picture(new)
    if one and two and _media([old]).keys() == _media([new]).keys():
        words = [child for child in old["content"] if child.get("type") == "caption"]
        shown = [child for child in made.get("content") or [] if child.get("type") == "caption"]
        # A caption that Markdown already changed on the way down is not safe to rewrite.
        if [key(child) for child in words] != [key(child) for child in shown] \
                and words and words_of(words[0]).lower() not in ("image", "img", "screenshot",
                                                                 "diagram", "alt text"):
            return None
        return dict(old, content=[one] + [child for child in new["content"]
                                          if child.get("type") == "caption"])
    if old.get("type") != "pullquote" or new.get("type") != "blockquote":
        return None
    inner, fresh = old.get("content") or [], blocks(new.get("content"))
    apart = [child.get("type") for child in inner] != ["paragraph"]
    if apart and any(child.get("type") != "text" for child in inner) or len(fresh) != 1 \
            or key({"type": "blockquote", "content": inner if not apart else
                    [{"type": "paragraph", "content": inner}]}) != key(made):
        return None
    said = fresh[0].get("content") or []
    return dict(old, content=said if apart else [dict(inner[0], content=said)])


def lost_in_markdown(made, kept, unpaired):
    """What a pulled file does not hold, one line for each block.

    A line that stays quiet: a size, an alt text or a pull quote, because an edit keeps them.
    """
    made, lines = blocks(made), []
    for at, node in sorted(kept.items()):
        if not node or _carry(node, made[at], made[at]):
            continue
        more = [made[at]]
        while kept.get(at + len(more), node) is None:
            more.append(made[at + len(more)])
        lines.append(cannot_hold(node, more))
    return lines + [f"the {describe(node)}: Markdown cannot hold it" for node in unpaired]


# ---------------- text behind a paywall ----------------

def split_at_paywall(doc):
    """(free blocks, paid blocks), or (every block, None) without a paywall."""
    nodes = blocks(doc)
    for at, node in enumerate(nodes):
        if node.get("type") == "paywall":
            return nodes[:at], nodes[at + 1:]
    return nodes, None


def _tokens(text):
    return [word.lower() for word in WORD.findall(text)]


# A full stop after one of these ends no sentence. Neither does one after a single letter.
SHORT_FORMS = frozenset("mr mrs ms dr st vs etc prof jr sr inc ltd co no fig approx dept est".split())


def sentences(text):
    """Each complete sentence of a text. The whole text counts as one when it has no stop."""
    out, start = [], 0
    for stop in re.finditer(r"[.!?\u2026]+[\"'\u201d\u2019)\]]*\s+|[\u3002\uff01\uff1f\n]+", text):
        last = _tokens(text[start:stop.start()])[-1:]
        if stop.group(0).startswith(".") and last and (
                last[0] in SHORT_FORMS or len(last[0]) == 1 and last[0].isalpha()
                or text[stop.end():stop.end() + 1].islower()):
            continue
        out.append(text[start:stop.end()])
        start = stop.end()
    return [clip(part, 9999) for part in out + [text[start:]] if _tokens(part)]


def _runs(tokens, size):
    return {tuple(tokens[at:at + size]) for at in range(len(tokens) - size + 1)}


def distance(one, two):
    """How many blocks two documents do not share in the same order."""
    a, b = [key(node) for node in blocks(one)], [key(node) for node in blocks(two)]
    return len(a) + len(b) - 2 * len(_pairs(a, b))


def _score(tokens):
    """How much a piece of text gives away. Everyday words count for nothing."""
    total = 0
    for word in set(tokens):
        if word in EVERYDAY:
            continue
        letters, digits = any(c.isalpha() for c in word), any(c.isdigit() for c in word)
        total += 3 if digits and (letters or len(word) > 4) else 0.5 if re.match(f"[{DENSE}]", word) \
            else 1
    return total


def _texts(nodes):
    """(text, whether a short heading holds it) for each piece of text, alt text included."""
    def walk(node):
        for name in ("alt", "title", "text", "caption"):
            value = (node.get("attrs") or {}).get(name)
            if isinstance(value, str) and value.strip():
                yield value, False
        for child in node.get("content") or []:
            yield from walk(child)

    for node in nodes:
        for text in leaves(node):
            yield text, node.get("type") == "heading" and len(_tokens(text)) < RUN
        yield from walk(node)


def _media(nodes):
    """Every picture and every editor block that holds something, by its form."""
    out = {}

    def walk(node):
        attrs = node.get("attrs") or {}
        if node.get("type") == "image2":
            src = original_address(attrs.get("src") or "")
            out[src] = src
        elif node.get("type") not in LABELS and node.get("type") not in PUBLIC_KINDS \
                and attrs and "%%" not in str(attrs.get("url")):
            out[key(node)] = describe(node)
        for child in node.get("content") or []:
            walk(child)

    for node in nodes:
        walk(node)
    return out


def _links(nodes, texts=()):
    """{one form for each address: the address}, without home pages and public posts."""
    found = [address for text in texts for address in ADDRESS.findall(text)]

    def walk(node):
        attrs = node.get("attrs") or {}
        found.extend(attrs[name] for name in ("href", "url") if isinstance(attrs.get(name), str))
        for mark in node.get("marks") or []:
            found.append(str((mark.get("attrs") or {}).get("href") or ""))
        found.extend(ADDRESS.findall(node.get("text") or ""))
        for child in node.get("content") or []:
            walk(child)

    for node in nodes:
        walk(node)
    out = {}
    for address in found:
        form = re.sub(r"^https?://(?:www\.)?", "", address.strip(), flags=re.I).split("#")[0]
        form, _, query = form.partition("?")
        query = "&".join(part for part in query.split("&") if part and not part.startswith("utm_"))
        host, _, path = form.rstrip("/").partition("/")
        if "%%" in address or not (path or query) or path.startswith("p/") \
                or path.endswith("subscribe"):
            continue
        out[f"{host.lower()}/{path}?{query}"] = address
    return out


def paid_to_free(theirs, mine, other=None, said=(), says=(), paid_post=False):
    """Each piece that sits behind the paywall now and that `mine` would show to everyone.

    `other` is a second copy of the post. Text it already shows for free crosses nothing.
    A complete sentence counts however short it is. Only a sentence that was free before
    this write is excused, and so is a short heading made of everyday words.
    `said` and `says` hold the public fields before and after, such as the subtitle. With
    `paid_post`, a post without a paywall is for paid readers as a whole. `mine` is None
    when the write leaves the body alone.
    """
    was_free, paid = split_at_paywall(theirs)
    if paid is None and paid_post:
        was_free, paid = [], was_free
    if not paid:
        return []
    if other:
        free, hidden = split_at_paywall(other)
        was_free = was_free + (free if hidden is not None or not paid_post else [])
    free, still = split_at_paywall(mine) if mine else ([], paid)
    if still is None and paid_post and split_at_paywall(theirs)[1] is None:
        free, still = [], free

    old_texts = [text for text, _ in _texts(was_free)] + list(said)
    new_texts = [text for text, _ in _texts(free)] + list(says)
    old, new = [_tokens(text) for text in old_texts], [_tokens(text) for text in new_texts]
    fresh = [tokens for tokens in new if tokens and tokens not in old]
    whole = Counter(clip(text, 9999) for text in new_texts)
    whole.subtract(clip(text, 9999) for text in old_texts)
    held = Counter(clip(text, 9999) for text, _ in _texts(paid))
    kept = Counter(clip(text, 9999) for text, _ in _texts(still or []))

    def runs(size):
        # Every gap between two texts breaks a run in the old text and none in the new one,
        # so a paragraph that the writer cut in two is still found.
        before = set().union(*[_runs(tokens, size) for tokens in old + [sum(old, [])]])
        return _runs(sum(new, []), size) - before
    known = {size: runs(size) for size in range(1, RUN + 1)}
    was_said, now_said = [{tuple(_tokens(one)) for text in texts for one in sentences(text)}
                          for texts in (old_texts, new_texts)]

    def told(text):
        """The complete sentences of a paid text that become free in this write."""
        for one in sentences(text):
            tokens = tuple(_tokens(one))
            size = len(tokens)
            if tokens in was_said or size > 2 and any(
                    tokens in _runs(other, size) for other in old):
                continue
            inside = size > 2 and _score(tokens) >= 1 \
                and any(tokens in _runs(other, size) for other in new)
            # "Get it" on a link is a label. "Get out!" is a sentence. "1." opens a list.
            label = size < 3 and not _score(tokens) and one[-1].isalnum()
            number = size == 1 and tokens[0].isdigit() and one != clip(text, 9999)
            if inside or tokens in now_said and not (label or number):
                yield one

    def alike(one, two):
        return difflib.SequenceMatcher(None, one, two, autojunk=False).ratio()

    def crosses(text):
        tokens, words = _tokens(text), clip(text, 9999)
        left = kept[words] < held[words]                    # the paid part no longer has it
        if left and whole[words] > 0 and _score(tokens):
            return True
        size, stretch = min(RUN, len(tokens)), []
        for at in range(len(tokens) - size + 1 if tokens else 0):
            if tuple(tokens[at:at + size]) not in known[size]:
                stretch = []
                continue
            stretch = stretch + [tokens[at + size - 1]] if stretch else tokens[at:at + size]
            if _score(stretch) >= 3:
                return True
        # A free paragraph that reads like this one, and less like any free one before, is
        # an edited copy of it.
        near = [other for other in fresh if _score(set(tokens) & set(other)) >= 3]
        return any(alike(tokens, other) >= (0.4 if left else 0.6)
                   and alike(tokens, other) > max((alike(was, other) for was in old), default=0)
                   for other in near)

    out = []
    for node in paid:
        hit = []
        for text, small in _texts([node]):
            if small and _score(_tokens(text)) < 3:
                continue
            hit += [clip(text, 9999)] if not small and crosses(text) else told(text)
        small = node.get("type") == "heading" and len(_tokens(words_of(node))) < RUN
        if not hit and not small and crosses(words_of(node)):
            hit = [words_of(node)]
        out += hit
    seen, shown = _media(was_free), _media(free)
    seen.update((original_address(text), text) for text in said)
    shown.update((original_address(text), text) for text in says)
    out += [name for form, name in _media(paid).items() if form in shown and form not in seen]
    seen, shown = _links(was_free, said), _links(free, says)
    out += [address for form, address in _links(paid).items()
            if form in shown and form not in seen]
    return list(dict.fromkeys(out))


def shortest_name(piece, pieces):
    """The first words of a piece that no other piece starts with, safe to paste in a shell."""
    words = re.sub(r'["`$\\!]', "", piece).split()
    for size in range(3, len(words) + 1):
        name = " ".join(words[:size])
        if len(_tokens(name)) >= 3 and _named(name, pieces) == [piece]:
            return name
    return " ".join(words)


def _named(name, pieces):
    exact = [piece for piece in pieces if clip(name, 9999) == piece
             or _tokens(name) == _tokens(piece) and _tokens(name)]
    said = _tokens(name)
    return exact[:1] or [piece for piece in pieces
                         if len(said) >= 3 and _tokens(piece)[:len(said)] == said]


def name_pieces(pieces, names):
    """(pieces that nobody named, a line for each name that fits no piece or several)."""
    left, lines = list(pieces), []
    for name in names:
        found = _named(name, pieces)
        if len(found) == 1:
            left = [piece for piece in left if piece != found[0]]
        elif found:
            lines.append(f"the name '{name}' matches {len(found)} pieces of paid text. Give one "
                         f"name for each piece")
        else:
            lines.append(f"the name '{name}' matches nothing that would become free. Use the "
                         f"first three words or more of a piece, or take the flag out")
    return left, lines


# ---------------- what a write takes away ----------------

def weight(doc):
    """Roughly how much a reader gets: one for each word and ten for each picture or video."""
    nodes = doc if isinstance(doc, list) else (doc or {}).get("content") or []
    return sum(len(_tokens(words_of(node))) for node in nodes
               if node.get("type") not in PUBLIC_KINDS) + 10 * len(_media(nodes))


def removed(theirs, mine):
    """A line for each block and each run of words that `mine` no longer holds."""
    theirs, mine = blocks(theirs), blocks(mine)
    was, new = [key(node) for node in theirs], [key(node) for node in mine]
    gone, added = Counter(was) - Counter(new), Counter(new) - Counter(was)
    rest = [node for node, form in zip(mine, new) if form in added]
    said = " ".join(sum((_tokens(words_of(node)) for node in rest), []))

    def moved(node):                    # the writer cut one paragraph in two
        return _tokens(words_of(node)) and not features(node) - Counter(
            {LABELS.get(node.get("type"), ""): 1}) and " ".join(_tokens(words_of(node))) in said
    return [line for node, form in zip(theirs, was) if form in gone and not moved(node)
            for line in explain(node, rest) if not line.startswith("your file adds")]
