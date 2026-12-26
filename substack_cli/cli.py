"""Command line entry point."""
import argparse
import hashlib
import json
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from . import __version__, agent, base, compare, covers, gate, posts, sitemap, ui
from . import config as config_module
from . import frontmatter as fm
from .api import Client
from .errors import CLIError, die
from .gate import ACCEPT, same
from .md2pm import HTML_COMMENT, Converter
from .pm2md import ImageStore, doc_to_markdown

CREDIT = "Made by Atharva Shah, https://atharvashah.com"

EPILOG = """\
examples:
  substack init                              save credentials, verify them
  substack agent install                     let Claude Code or Cursor drive this for you
  substack doctor                            check auth, print what is configured
  substack list --limit 10                   your ten most recent drafts
  substack push post.md                      create or update a draft from markdown
  substack push post.md --template Standard  wrap it in a saved post template
  substack render post.md                    convert offline, print the JSON, send nothing
  substack audit post.md                     what an update would undo, before it does
  substack update post.md --yes              rewrite a LIVE post, no email, no feed bump
  substack pull my-post-slug -o ./posts      bring a live post down as markdown + images
  substack pull --published -o ./posts       save up to 500 live posts
  substack publish 12345 --yes --no-email    go live now, without emailing subscribers
  substack schedule 12345 --at "2027-01-09 09:00"
  substack note "shipping something small today"

docs: https://github.com/HighnessAtharva/substack-cli
""" + CREDIT + "\n"


# ---------------------------------------------------------------- helpers

def read_article(path):
    path = Path(path).resolve()
    if not path.is_file():
        die(f"file not found: {path}")
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        die(f"{path.name} is not saved as UTF-8 text. Save it as UTF-8 and run this again.")
    trouble = fm.unreadable_id(text)
    if trouble:
        die(f"{path.name}: {trouble}. Without a sure id this could make a second post, so nothing "
            f"was sent.")
    fields, body = fm.split(text)
    return path, fields, body


def count_kinds(counts):
    return ", ".join(f"{count} x {kind}" for kind, count in sorted(counts.items()))


def require_writable(path):
    """A new draft gets its id written into the file, so the file has to take it."""
    try:
        with open(path, "r+b"):
            pass
    except OSError as exc:
        die(f"cannot write to {path.name} ({exc.strerror}). `push` writes the id of the new draft "
            f"into the file, and without the id the next push would make a second draft. Make the "
            f"file writable, then run this again. Nothing was sent.")


def no_paywall(name, post):
    """Why a typed paywall line stops, and how to get a real paywall."""
    how = ("In Substack's editor, put the cursor where the free part ends, open More in the "
           "toolbar and choose Paywall")
    return (f"{name} has a paywall line, and Substack has no paywall for it. A line in a file "
            f"cannot make one, so everyone could read the text under it. "
            + (f"{how}. Then run `substack pull {post.id} -o saved` and write the paid text under "
               f"the paywall line of that file" if post else
               f"Take the line and the paid text out of the file and push the free part. {how}. "
               f"Then pull the draft and write the paid text under the paywall line"))


SEARCH = ("search_engine_title", "search_engine_description")


class Plan:
    """The document and the fields a file would write, worked out before anything is sent.

    `push`, `update` and `audit` all build one. It turns the file into exact requests and
    says what the file was built from. The gate compares them with the post, and `found`
    holds the answer.
    """

    def __init__(self, client, args, path, fields, body, post, live):
        self.client, self.args, self.path = client, args, path
        self.fields, self.body, self.post, self.live = fields, body, post, live
        self.published = bool(post and post.published)
        self.base = base.load(client, post.id, path) if post else None
        self.images = dict(self.base["images"]) if self.base else {}
        self.with_images = not getattr(args, "no_images", False)
        self.cover = posts.resolve_cover(fields, path) if self.with_images else None
        self.template = self._template()
        self.notes, self.blockers = [], []
        self.paid = posts.PaidPictures(post)

        self.doc, self.report = self.build()
        self._read_fields()
        self._read_file()
        self.found = gate.check(post, self.steps(self.doc), self.intent())

    # ---------------- the document ----------------

    def _template(self):
        """(name, head, tail), or None when the file holds the whole post already."""
        name = template_name(self.client, self.args)
        if not name:
            return None
        name, head, tail = posts.find_template(self.client, name)
        nodes = head + tail
        doc, report = Converter(base_dir=self.path.parent, upload=lambda _: "local://",
                                ).convert(self.body)
        whole = posts.holds_template(doc, report.markers, nodes)
        if not whole and self.base and self.base["whole"]:
            wanted = {compare.key(node) for node in nodes}
            there = self.post.live or self.post.staging
            whole = not getattr(self.args, "template", None) \
                or any(compare.key(node) in wanted for node in there["content"])
        if whole:
            ui_note = (f"the template '{name}' was not added, because {self.path.name} "
                       f"already holds the whole post")
            print(ui.dim(f"  {ui_note}"), file=sys.stderr)
            return None
        return name, head, tail

    def _upload(self, real):
        """A picture that Substack already has keeps its address, by its content."""
        def upload(local):
            raw = Path(local).read_bytes()
            digest = hashlib.sha256(raw).hexdigest()
            known = self.images.get(digest)
            if known is None or not self._shown(known):
                known = self._paid_twin(raw, Path(local).name) or known
            if known:
                self.images[digest] = known
                return known
            if not self.with_images:
                return None
            if not real:
                return f"local://{Path(local).name}"
            self.images[digest] = self.client.upload_image(local)
            return self.images[digest]
        return upload

    def _shown(self, address):
        """Whether the post on Substack holds a picture under this address."""
        docs = [doc for doc in (self.post and self.post.live, self.post and self.post.staging)
                if doc]
        return any(compare.original_address(src) == compare.original_address(address)
                   for doc in docs for src in posts.image_census(doc))

    def _paid_twin(self, raw, name):
        """The address of the same picture in the paid part, found by its content.

        A picture that goes up again gets a new address. Without this check a paid picture
        could move into the free part and look like a new one.
        """
        twin, trouble = self.paid.twin(raw, name)
        self.picture_trouble += trouble
        return twin

    def build(self, real=False):
        quiet = ui.step if real else (lambda line: None)
        upload = self._upload(real)
        self.picture_trouble = []
        doc, report = Converter(base_dir=self.path.parent, upload=upload).convert(self.body)
        if real:
            report_warnings(report)
        self.cover_url = self.cover if self.cover is None or isinstance(self.cover, str) \
            else upload(self.cover)

        head, tail = [], []
        if self.template:
            name, head, tail = self.template
            head, slot = posts.fill_cover(head, self.cover_url)
            quiet(f"wrapped in template '{name}' ({slot})")
        for marker in report.markers:
            marker["index"] += len(head)
        self.furniture = head + tail
        doc = {"type": "doc", "content": head + doc["content"] + tail}

        natives, markers, known = self._natives(report.markers)
        doc, lost = posts.place_natives(doc, natives, markers, known)
        self.marks = posts.marker_forms(natives, markers, known)
        self.raw = doc
        self.preserved = posts.native_census([native.node for native in natives])
        self.blockers = self.bad_names + [
            f"{self.path.name} no longer has the marker line of the "
            f"{compare.describe(native.node)}. To take the block out of the post, add "
            f"--drop-block {self.block_names[native]} to the command. To keep it, put this line back: "
            f"{posts.MARKER.format(native.kind)}" for native in self.unmarked] + [
            f"{self.path.name} does not say where the {compare.describe(native.node)} goes. "
            + (f'It follows "{compare.clip(native.anchor, 60)}" on Substack, and that text is '
               f"{'there more than once' if not native.unique else 'gone or changed'}. "
               if native.anchor else "")
            + f"Put this marker line where the block belongs: "
              f"{posts.MARKER.format(native.kind)} To take it out of the post, add "
              f"--drop-block {self.block_names[native]} to the command" for native in lost
            if native not in self.unmarked]
        if natives and not lost:
            kinds = posts.native_census([native.node for native in natives])
            quiet(f"kept from the copy on Substack: {count_kinds(kinds)}")

        self.edited = []
        if self.base:
            doc, self.edited = compare.restore(doc, self.base["made"]["body"],
                                               self.base["kept"])
        self.unmatched = posts.unmatched_markers(doc, markers)
        self.unmatched.pop("paywall", None)
        if self.template:               # the template brings these back by itself
            supplied = posts.native_census({"type": "doc", "content": self.furniture})
            self.unmatched = {kind: count for kind, count in self.unmatched.items()
                              if kind not in supplied}
        self.unmatched = {kind: count - self.typed[kind] for kind, count
                          in self.unmatched.items() if count > self.typed[kind]}
        self.blockers += self._unanswered(natives, markers, known) + self.picture_trouble
        return doc, report

    def _unanswered(self, natives, markers, known):
        """A line for each marker that no block on Substack answers."""
        out, name = [], self.path.name
        for kind, count in sorted(self.unmatched.items()):
            have = sum(native.kind == kind for native in natives)
            flag = f"{kind}:{have + count}" if have else kind
            out.append(f"{name} has {count} marker line(s) for '{kind}' that no block on Substack "
                       f"answers. Delete the line, or add the block in Substack's editor and pull. "
                       f"To leave the line out of the post, add --drop-block {flag} to the command")
        # A paywall counts only when its own line met it. Nothing else may pass for one.
        walls = [marker for marker in markers if marker["kind"] == "paywall"]
        met = [at for at in posts.match_markers(natives, markers, known)
               if natives[at].kind == "paywall"]
        if len(walls) > len(met):
            self.unmatched["paywall"] = len(walls) - len(met)
            held = any(native.kind == "paywall" for native in natives)
            out.append(f"{name} has {len(walls)} paywall lines, and Substack has {len(met) or 1} "
                       f"paywall. Keep one line, alone between two empty lines, where the paid part "
                       f"starts" if held else no_paywall(name, self.post))
        elif any(not marker.get("alone") for marker in walls):
            out.append(f"{name} has other text on the paywall line. Put the paywall line alone "
                       f"between two empty lines, where the paid part starts")
        return out

    def _natives(self, markers):
        """(the editor-only blocks to carry over, the markers, the block of each marker).

        A block that the writer named with --drop-block leaves together with its marker.
        """
        natives = self._found_natives(markers)
        known = self.base and self.base["marks"]
        self.typed, names = Counter(), []
        for name in getattr(self.args, "drop_block", None) or []:
            kind, _, number = name.partition(":")
            have = sum(native.kind == kind for native in natives)
            lines = sum(marker["kind"] == kind for marker in markers)
            if kind != "paywall" and lines > have and (
                    not have if not number else number.isdigit() and have < int(number) <= lines):
                self.typed[kind] += 1 if number else lines      # a line that no block answers
            else:
                names.append(name)
        gone, self.bad_names = posts.pick_blocks(natives, names)
        self.dropped = [native.node for native in gone]     # named, so it is no loss
        if getattr(self.args, "no_preserve", False):
            # No flag drops the paywall as a side effect. Only its own name does.
            gone += [native for native in natives if native.kind != "paywall"
                     and native not in gone]
        self.block_names = {native: posts.block_name(natives, native) for native in natives}
        pairs = posts.match_markers(natives, markers, known)
        slots = {pairs[at] for at, native in enumerate(natives) if native in gone and at in pairs}

        def left(kind):
            return [marker for marker in markers if marker["kind"] == kind
                    and not marker.get("nested")]
        fewer = {kind for kind, forms in (known or {}).items() if len(left(kind)) < len(forms)}
        known = {kind: [form for form, marker in zip(forms, left(kind))
                        if markers.index(marker) not in slots]
                 if len(forms) == len(left(kind)) else forms
                 for kind, forms in (known or {}).items()}
        natives = [native for native in natives if native not in gone]
        markers = [marker for at, marker in enumerate(markers) if at not in slots]
        pairs = posts.match_markers(natives, markers, known)
        self.unmarked = [native for at, native in enumerate(natives)
                         if at not in pairs and native.kind in fewer]
        return natives, markers, known

    def _found_natives(self, markers):
        """The editor-only blocks in the copy that this write replaces."""
        if not self.post:
            return []
        old = self.base["furniture"] if self.base and self.template else []
        new = [node for node in self.furniture
               if compare.key(node) not in {compare.key(other) for other in old}]
        supplied = old + new
        if self.live:
            return posts.extract_natives(self.post.live, supplied)
        # `push` replaces staging, so staging is read first. The live copy is the fallback
        # for a post whose staging lost a block that the file still marks.
        best, fewest = [], None
        for source in (self.post.staging, self.post.live or {}):
            found = posts.extract_natives(source, supplied)
            known = self.base and self.base["marks"]
            left = len(markers) - len(posts.match_markers(found, markers, known))
            if fewest is None or left < fewest:
                best, fewest = found, left
        return best

    # ---------------- the fields ----------------

    def _read_fields(self):
        """The file's fields. One that the file did not change keeps Substack's value."""
        made = self.base["made"] if self.base else {}
        now = self.base["now"] if self.base else {}

        def settle(name, value):
            if self.base and same(made.get(name), value) and now.get(name) is not None \
                    and not same(now[name], value):
                self.notes.append(f"kept the {name} '{compare.clip(now[name])}', set after "
                                  f"the last sync. Your file still says "
                                  f"'{compare.clip(value or '')}'")
                return now[name]
            return value

        self.audience = posts.article_audience(self.fields, self.path)
        self.said = {"title": posts.article_title(self.fields, self.path),
                     "subtitle": posts.article_subtitle(self.fields) or "",
                     "slug": posts.article_slug(self.fields)}
        self.said.update(posts.seo_payload(self.fields))
        if self.cover_url:
            self.said["cover_image"] = self.cover_url
        self.values = {name: settle(name, value) for name, value in self.said.items()}
        if self.published:              # require_same_address owns a live address
            self.values["slug"] = self.said["slug"]
        for name in ("cover_image",) + SEARCH:
            if made.get(name) and name not in self.said and self.with_images:
                self.notes.append(f"your file no longer sets {name}, and Substack keeps the "
                                  f"old value. Clear it in Substack's editor")

    def _public(self):
        return {name: self.values[name] for name in ("cover_image",) + SEARCH
                if name in self.values}

    # ---------------- the comparison ----------------

    def _read_file(self):
        """What only the file can tell: a title that got lost, an empty text, a cut value."""
        post, fields, cut = self.post, self.fields, getattr(self.fields, "cut", {})
        self.trouble_in_file = trouble = []
        for name, line in cut.items():
            if name.lower() not in ("title", "subtitle") + SEARCH:
                continue
            quoted = fm.dump({name: line}).splitlines()[1]
            held = [post.get(name), post.get("draft_" + name)] if post else []
            if line in held:
                trouble.append(f"`{name}: {line}` reads as '{fields[name]}', because # starts a "
                               f"comment. Put the value in quotes: {quoted}")
            else:
                self.notes.append(f"the {name} reads as '{fields[name]}', because # starts a "
                                  f"comment. To keep the rest, write {quoted}")
        if not post:
            return
        held = post.get("title") if self.live else post.get("draft_title")
        if not fm.get(fields, "title") and held and self.values["title"] != held:
            trouble.append(f"{self.path.name} has no `title`, so '{self.values['title']}' would "
                           f"become the title. Put this line back: "
                           f"{fm.dump({'title': held}).splitlines()[1]}")
        there = post.live if self.live else post.staging
        # A file with only the marker line of a video still holds a post. The gate weighs that one.
        if not HTML_COMMENT.sub("", self.body).strip() and "substack node" not in self.body \
                and compare.weight(there):
            trouble.append(f"{self.path.name} holds no text, so this would leave the post empty. "
                           f"To bring the text back: substack pull {post.id} -o saved")
        unknown = posts.unknown_kinds([doc for doc in (post.live, post.staging) if doc],
                                      getattr(self.args, "allow_block", None) or ())
        trouble += [
            f"the post holds '{kind}', which this tool does not know. It could split free text "
            f"from paid text. Look at it in Substack's editor, then rerun with --allow-block "
            f"{kind}" for kind in unknown]
        if self.audience and posts.audience_name(post.get("audience")) != self.audience:
            trouble.append(
                f"your file says `audience: {self.audience}`, and Substack has "
                f"'{post.get('audience')}'. This tool sets the audience only when it creates a "
                f"draft. Change it in Substack's editor, or change the line in the file")

    def intent(self):
        saved, args = self.base, self.args
        # The live page can hold what the file last sent there, or what it last pushed when
        # somebody pressed Publish in the editor. Both are texts this file stood for.
        ancestors = {"staging": [saved["staging"]],
                     "live": saved["live"] + [saved["staging"]]} if saved else None
        known = {name: [saved["now"].get(name)] for name in ("cover_image", "slug") + SEARCH} \
            if saved else None
        absent = self.report.missing_images + self.report.offline_images
        return gate.Intent(
            ancestors, known, accept_losses=getattr(args, "accept_losses", False),
            make_free=getattr(args, "make_free", None), can=(ACCEPT, "--make-free"),
            blockers=self.trouble_in_file + self.blockers, dropped=self.dropped,
            losses=self.edited
            + [f"the image {src}, which your file names and this run cannot read"
               for src in absent]
            + [f"a table: {line}" for line in self.report.table_failures])

    def steps(self, doc, slug=True):
        """The exact requests. `slug` adds the address of a draft, which goes out last."""
        payload = {"draft_title": self.values["title"], "draft_subtitle": self.values["subtitle"],
                   "draft_body": json.dumps(doc)}
        if self.live or not self.published:
            # These fields have no staging copy, so `push` keeps them off a live post.
            payload.update(self._public())
        if not self.post:
            payload.update({"draft_bylines": [{"id": self.client.user_id, "is_guest": False}],
                            "type": "newsletter", "audience": self.audience or "everyone"})
            return [gate.Step("POST", "/drafts", payload)]
        where = f"/drafts/{self.post.id}"
        steps = [gate.Step("PUT", where, payload)]
        if self.live:
            steps.append(gate.Step("POST", where + "/publish",
                                   {"send": False, "share_automatically": False}))
        elif slug and not self.published and self.post.slug != self.values["slug"]:
            steps.append(gate.Step("PUT", where, {"slug": self.values["slug"]}))
        return steps

    def send(self, doc):
        return gate.send(self.client, self.steps(doc, slug=False), self.post, self.intent())

    def trouble(self):
        """(lines, flags) for everything that stops this write."""
        found = self.found
        out, flags = gate.report(found, self.intent())
        if (found.losses or found.staging) and not self.args.accept_losses:
            if not self.base:
                out += ["", f"This computer has no saved copy of the post for {self.path.name}, "
                            f"so every difference counts."]
                others = base.other_files(self.client, self.post.id, self.path)
                out += [f"The post was last written from {other}" for other in others]
            told = found.losses + found.staging
            if self.edited:
                out += ["", f"Markdown cannot hold all of a block you edited. Put its lines back in "
                            f"{self.path.name} and run this again. Then edit this in Substack's "
                            f"editor, then pull: substack pull {self.post.id} -o saved"]
            if len(told) > len(self.edited):
                out += ["", f"Copy what you want to keep into the file. `substack pull "
                            f"{self.post.id} -o saved` writes the "
                            f"{'live' if self.published else 'draft'} text to a new file."]
        return out, flags

    def taken_out(self):
        return ["", "Your file no longer holds this, so it goes away:"] \
            + compare.listing(self.found.removed, 40) if self.found.removed else []

    def stop_on_trouble(self, opening):
        out, flags = self.trouble()
        if out:
            die("\n".join([opening, "Nothing was sent."] + out
                          + ([f"To replace it anyway, add {' '.join(flags)}."] if flags else [])))
        told = self.found.losses + self.found.staging
        if told:
            ui.warn("replacing what Substack holds:")
            print("\n".join(compare.listing(told, 1000)))
        print("\n".join(self.taken_out()[1:]), end="\n" if self.found.removed else "")

    # ---------------- the write ----------------

    def _live_origins(self, after):
        """Every text this file may have left on the live page.

        `push` writes staging only, and somebody can publish that in the editor at any time.
        So the page can hold the last known live text or any later push. The list shrinks to
        one entry as soon as the page matches it.
        """
        if not self.base or not after.published:
            return self.base["live"] if self.base else []
        known = self.base["live"] + [self.base["staging"]]
        exact = [copy for copy in known if not compare.distance(copy["body"], after.live)]
        return exact[-1:] or known[-10:]

    def remember(self, after, sent):
        """Save what this file stands for now, for the next comparison."""
        body = adopt(after.staging, sent)
        kept, _ = compare.pair_up(self.raw, body)
        here = {"title": self.values["title"], "subtitle": self.values["subtitle"],
                "body": body}
        if self.live:
            live = [here]
        else:
            live = self._live_origins(after)
        now, made = dict(self.values), dict(self.said)
        was = self.base or {"now": {}, "made": {}}
        for name in ("cover_image",) + SEARCH:
            if name in now and (self.live or not after.published):
                continue                # this write sent it
            for new, old in ((now, was["now"]), (made, was["made"])):
                new.pop(name, None)
                if name in old:
                    new[name] = old[name]
        note = base.save(self.client, after.id, self.path, {
            "staging": here, "live": live, "now": now, "kept": kept,
            "made": dict(made, body=compare.blocks(self.raw)),
            "images": self.images, "furniture": self.furniture, "marks": self.marks,
            "whole": not self.template})
        if note:
            ui.warn(note)


def adopt(stored, sent):
    """The document as Substack stored it, when only its bookkeeping differs from `sent`.

    A block with other words, links or pictures came from someone else, so the document
    that was sent stays the reference and the next comparison reports the difference.
    """
    one, two = compare.blocks(sent), compare.blocks(stored)

    def seen(node):
        text = json.dumps(compare.canon(node), ensure_ascii=False)
        return (node.get("type"), compare.words_of(node),
                sorted(re.findall(r'"(?:href|src|url)": "[^"]*"', text)))
    if [seen(node) for node in one] != [seen(node) for node in two]:
        return {"type": "doc", "content": one}
    return {"type": "doc", "content": two}


def report_warnings(report):
    for line in report.warnings + report.notices:
        ui.warn(line)
    for name in report.uploaded:
        ui.step(f"uploaded image: {name}")
    for name in report.tables:
        ui.step(f"rendered table: {name}")


def template_name(client, args):
    """--template beats config, --no-template beats both."""
    if getattr(args, "no_template", False):
        return None
    explicit = getattr(args, "template", None)
    return explicit or client.config.template


def post_url(client, slug):
    return f"{client.config.publication_url}/p/{slug}"


def edit_url(client, post_id):
    return f"{client.config.publication_url}/publish/post/{post_id}"


def parse_when(value):
    """RFC3339, 'YYYY-MM-DD HH:MM' local, or 'YYYY-MM-DD' (09:00 local) -> UTC."""
    value = value.strip()
    for pattern, date_only in (("%Y-%m-%dT%H:%M:%S%z", False),
                               ("%Y-%m-%d %H:%M", False),
                               ("%Y-%m-%d", True)):
        try:
            when = datetime.strptime(value.replace("Z", "+0000"), pattern)
        except ValueError:
            continue
        if when.tzinfo is None:
            if date_only:
                when = when.replace(hour=9)
            when = when.astimezone()
        return when.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    die(f"cannot read the time '{value}'. Use '2027-01-09T09:00:00Z', "
        f"'2027-01-09 09:00' (local time), or '2027-01-09' (9am local).")


def resolve_post(client, reference):
    """Accept a numeric id or a slug and return the post id."""
    text = str(reference).strip()
    if text.isdigit():
        return int(text)
    slug = text.rstrip("/").rsplit("/p/", 1)[-1]
    for published in (True, False):
        for record in client.posts(published=published, limit=200):
            if record.get("slug") == slug:
                return int(record["id"])
    die(f"no post found with id or slug '{reference}'")


def release_time(client, post_id):
    """(time, known). `known` is False when nobody could ask Substack."""
    if not client.config.hub_session_token:
        return None, False
    try:
        found = client.get(client.schedule_path(post_id), hub=True)
    except CLIError:
        return None, False
    return (found[0].get("trigger_at") if found else None), True


def know_about_email(post):
    if "email_sent_at" not in post.record:
        die(f"Substack's answer for post {post.id} lacks email_sent_at, so nothing can say "
            f"whether subscribers already got it. Rerun with --no-email, or use Substack's "
            f"editor. Nothing was sent.")
    return post.get("email_sent_at")


# ---------------------------------------------------------------- commands

def cmd_init(client, args):
    """Save credentials and prove they work."""
    target = Path(args.config) if args.config else (
        Path.cwd() / config_module.PROJECT_FILE if args.local
        else config_module.user_config_path())
    existing = {}
    if target.is_file():
        existing = json.loads(target.read_text(encoding="utf-8"))

    ui.heading("substack-cli setup")
    print()
    print("Two values, both from a browser where you are logged in.")
    print()

    url = args.url or existing.get("publication_url")
    if not args.url:
        prompt = f"Publication URL [{url}]: " if url else \
            "Publication URL (https://yourname.substack.com): "
        entered = _ask(prompt)
        url = entered or url
    if not url:
        die("A publication URL is required.")
    url = url.strip().rstrip("/")
    if not url.startswith("http"):
        url = "https://" + url

    print()
    print(f"  Open {url} in your browser, press F12,")
    print("  go to Application > Cookies > that domain, and copy connect.sid")
    print()
    token = args.token or _ask("connect.sid: ", secret=True) or existing.get("session_token")
    if not token:
        die("A connect.sid cookie is required.")

    values = dict(existing)
    values.update({"publication_url": url, "session_token": token.strip()})

    if args.hub_token is not None:
        print()
        print("  Scheduling needs a second cookie, substack.sid, from substack.com.")
        print("  Leave blank to skip it (everything else still works).")
        hub = args.hub_token or _ask("substack.sid: ", secret=True)
        if hub:
            values["hub_session_token"] = hub.strip()

    config_module.write_config(target, values)
    print()
    ui.ok(f"wrote {target}")

    probe = Client(config_module.Config(values, target))
    publication_id, user_id = probe.whoami()
    details = probe.publication()
    ui.ok(f"authenticated as user {user_id} on '{details.get('name')}' "
          f"(publication {publication_id})")
    print()
    print("Next: " + ui.bold("substack list") + "  or  " + ui.bold("substack push post.md"))


def _ask(prompt, secret=False):
    if not sys.stdin.isatty():
        die("substack init needs a terminal. Pass --url and --token instead, "
            "or set the SUBSTACK_PUBLICATION_URL and SUBSTACK_SESSION_TOKEN "
            "environment variables.")
    if secret:
        import getpass
        return getpass.getpass(prompt).strip()
    return input(prompt).strip()


def cmd_doctor(client, args):
    """Verify auth and print the resolved configuration."""
    publication = client.config.publication_url   # raises the setup hint first
    ui.kv("config", client.config.source or "environment variables", 14)
    ui.kv("publication", publication, 14)

    publication_id, user_id = client.whoami()
    details = client.publication()
    ui.kv("name", details.get("name", "?"), 14)
    ui.kv("ids", f"publication {publication_id}, user {user_id}", 14)

    drafts = client.posts(limit=50)
    published = client.posts(published=True, limit=50)
    ui.ok("connect.sid works")
    ui.kv("posts", f"{len(drafts)} draft(s), {len(published)}+ published", 14)

    templates = client.templates()
    if templates:
        ui.kv("templates", ", ".join(f"{t['name']} (id {t['id']})" for t in templates), 14)
    else:
        ui.kv("templates", "none saved on this account", 14)
    if client.config.template:
        ui.kv("default", f"template '{client.config.template}'", 14)

    if client.config.hub_session_token:
        profile = client.get("/user/profile/self", hub=True)
        ui.ok(f"substack.sid works (scheduling available, {profile.get('name')})")
    else:
        ui.warn("no substack.sid cookie, so `schedule` and `unschedule` are unavailable. "
                "Add one with: substack init --hub-token")

    try:
        from PIL import Image  # noqa: F401
        ui.ok("Pillow installed, markdown tables will render")
    except ImportError:
        ui.warn("Pillow missing, markdown tables will be skipped "
                "(pip install Pillow, or pipx inject substack-cli Pillow)")
    print(ui.dim(CREDIT))


def cmd_list(client, args):
    records = client.posts(published=args.published, limit=args.limit)
    if args.json:
        print(json.dumps(records, indent=2))
        return
    rows = []
    for record in records:
        title = record.get("draft_title") or record.get("title") or "(untitled)"
        date = (record.get("post_date") or record.get("draft_updated_at") or "")[:10]
        rows.append([str(record["id"]), date, title[:70]])
    ui.table(rows, headers=["ID", "DATE", "TITLE"])
    print()
    print(ui.dim(f"{len(records)} {'published post' if args.published else 'draft'}"
                 f"{'s' if len(records) != 1 else ''}"))


def cmd_get(client, args):
    draft = client.draft(resolve_post(client, args.id))
    if args.json:
        print(json.dumps(draft, indent=2))
        return
    keys = ("id", "draft_title", "title", "draft_subtitle", "slug", "is_published",
            "post_date", "audience", "draft_updated_at", "word_count")
    summary = {key: draft.get(key) for key in keys}
    if client.config.hub_session_token and not draft.get("is_published"):
        scheduled = client.get(client.schedule_path(draft["id"]), hub=True)
        summary["scheduled_release"] = scheduled[0]["trigger_at"] if scheduled else None
    print(json.dumps(summary, indent=2))


def cmd_templates(client, args):
    records = client.templates()
    if not records:
        print("No saved post templates on this account.")
        return
    ui.table([[str(t["id"]), t["name"]] for t in records], headers=["ID", "NAME"])


def cmd_render(client, args):
    """Convert markdown to ProseMirror offline. Nothing is sent anywhere."""
    path, fields, body = read_article(args.file)
    if args.out and Path(args.out).resolve() == path:
        die(f"--out points at {path.name} itself, which would replace your Markdown.")
    converter = Converter(base_dir=path.parent, upload=None, with_images=False)
    doc, report = converter.convert(body)
    if args.out:
        Path(args.out).write_text(json.dumps(doc, indent=2), encoding="utf-8")
        ui.ok(f"wrote {args.out} ({len(doc['content'])} top-level nodes)")
    else:
        print(json.dumps(doc, indent=2))
    warnings = report.warnings + report.notices
    if report.markers:
        kinds = posts.unmatched_markers(doc, report.markers)
        warnings.append(f"left out {count_kinds(kinds)}, which only Substack's editor can "
                        f"make. `update` and `push` put it back when the post on Substack "
                        f"has it, and stop when it does not.")
    try:
        posts.resolve_cover(fields, path)
    except CLIError as exc:
        warnings.append(str(exc).replace("\n", " ") + ". `push` stops until the file exists.")
    for line in warnings:
        print(ui.yellow("WARN  " + line), file=sys.stderr)


def cmd_push(client, args):
    path, fields, body = read_article(args.file)
    slug = posts.require_slug(fields, path)       # fail before uploading anything
    post_id = posts.article_id(fields)
    post = posts.Post(client, post_id) if post_id else None
    published = bool(post and post.published)
    if post:
        posts.require_same_address(post.record, slug, client.config.publication_url)
    else:
        require_writable(path)

    plan = Plan(client, args, path, fields, body, post, live=False)
    for line in plan.notes:
        ui.step(line)
    plan.stop_on_trouble(f"`push` stopped before it changed the staging copy of post {post_id}."
                         if post else "`push` stopped before it made a draft.")

    ui.heading(f"push {path.name}")
    doc, _ = plan.build(real=True)
    plan._read_fields()                 # the cover has its real address now

    if published and plan._public():
        ui.step("the cover and the search fields wait for `substack update`, because "
                "they have no staging copy")

    response = plan.send(doc)
    if post:
        # Substack returns 400 for the slug that a post already has, so it goes out alone
        # and only when it differs.
        if not published:
            posts.enforce_slug(client, post_id, plan.values["slug"], "push", post.slug,
                               log=ui.step)
        ui.ok(f"updated {'the staging copy of live post' if published else 'draft'} "
              f"{post_id}: {plan.values['title']}")
        if published:
            ui.step("the live page has not changed. `substack update` changes it")
        else:
            when, known = release_time(client, post_id)
            if when:
                ui.warn(f"this draft is scheduled for {when}. The new text goes out then")
            elif not known:
                ui.step("could not check for a scheduled release. That needs the substack.sid "
                        "cookie: substack init --hub-token")
    else:
        post_id = response["id"]
        path.write_text(fm.set_field(path.read_text(encoding="utf-8"), "id", post_id),
                        encoding="utf-8")
        posts.enforce_slug(client, post_id, slug, "draft creation", log=ui.step)
        ui.ok(f"created draft {post_id}: {plan.values['title']}")
        ui.step(f"wrote `id: {post_id}` into {path.name}, so the next push updates "
                f"this draft instead of making another")
    plan.remember(posts.Post(client, post_id), doc)
    print()
    ui.kv("slug", plan.values["slug"])
    ui.kv("edit", edit_url(client, post_id))


def live_post(client, path, fields, what):
    """The live post a file names, or a message that says why there is none."""
    post_id = posts.article_id(fields)
    if not post_id:
        die(f"{path.name} has no `id` in its frontmatter, so there is no live post to {what}. "
            f'Push it first: substack push "{path}"')
    post = posts.Post(client, post_id)
    if not post.published:
        die(f"post {post_id} ('{post.title}') is not published. Use `push` for a draft. It "
            f"compares by itself. `{'audit' if what == 'compare' else 'update'}` is for live "
            f"posts only.")
    return post


def cmd_update(client, args):
    """Rewrite an already published post and make the change public.

    Publishing splits a post in two: the live title/subtitle/body readers see,
    and the draft_* staging copy. `push` writes only staging, so it never
    changes the public page. This writes staging, then re-publishes with
    send=false to copy staging over live. post_date and email_sent_at are left
    alone, so there is no feed bump and no email.
    """
    path, fields, body = read_article(args.file)
    post = live_post(client, path, fields, "update")
    slug = posts.require_slug(fields, path)
    posts.require_same_address(post.record, slug, client.config.publication_url)
    plan = Plan(client, args, path, fields, body, post, live=True)

    if not args.yes:
        lines = [f"`update` rewrites the LIVE page for '{post.title}'. Nothing was sent.", "",
                 "The body is regenerated from your markdown, so the current live",
                 "body is replaced wholesale, not patched."]
        if plan.preserved:
            lines += ["", "PRESERVED, at the marker or after the text they follow:"]
            lines += [f"  {count} x {kind}" for kind, count in sorted(plan.preserved.items())]
            lines += ["  (--drop-block KIND takes one of them out)"]
        lines += plan.taken_out()
        trouble, flags = plan.trouble()
        lines += trouble or ["", "The comparison found no change on Substack that this would "
                                 "undo."]
        if plan.notes or plan.report.warnings:
            lines += ["", "About the file:"]
            lines += compare.listing(plan.notes + plan.report.warnings)
        lines += ["", "Fix that first, then rerun with --yes."
                  if plan.found.blockers or plan.found.paid
                  else f"Rerun with {' '.join(['--yes'] + flags)} to confirm."]
        die("\n".join(lines))
    for line in plan.notes:
        ui.step(line)
    plan.stop_on_trouble(f"`update` stopped before it changed live post {post.id}.")

    ui.heading(f"update {path.name}")
    doc, _ = plan.build(real=True)
    plan._read_fields()                 # the cover has its real address now
    plan.send(doc)
    posts.enforce_slug(client, post.id, slug, "update", post.slug, log=ui.step)

    after = posts.Post(client, post.id)
    plan.remember(after, doc)
    print()
    ui.ok(f"live post {post.id} updated: {after.title}")
    ui.step(f"post_date unchanged: {after.get('post_date')}")
    ui.step(f"no email sent: email_sent_at is still {after.get('email_sent_at')}")
    ui.kv("live", post_url(client, after.slug))


def audit_report(client, args, path, fields, body):
    """Compare a live post against what the local file would write.

    Returns a plain dict so the same computation serves the human output and
    `--json`. `clean` is the only field a caller needs to gate on.
    """
    post = live_post(client, path, fields, "compare")
    plan = Plan(client, args, path, fields, body, post, live=True)
    slug = posts.article_slug(fields)

    problems = [name for name, found in (
        ("address", slug != post.slug),
        ("stopped", plan.found.blockers),
        ("paid_text", plan.found.paid),
        ("live", plan.found.losses),
        ("staging", plan.found.staging),
        ("conversion", plan.report.warnings),
        ("markers", plan.unmatched)) if found]
    kept = posts.native_census(plan.doc)
    pictures = {"local": len(posts.image_census(plan.doc)),
                "live": len(posts.image_census(post.live))}

    return {
        "file": str(path),
        "post_id": post.id,
        "clean": not problems,
        "problems": problems,
        "base": plan.base and plan.base.get("saved_at"),
        "live_title": post.title,
        "local_title": plan.values["title"],
        "live_slug": post.slug,
        "local_slug": slug,
        "blockers": plan.found.blockers,
        "paid_to_free": plan.found.paid,
        "losses": plan.found.losses,
        "staging_losses": plan.found.staging,
        "removed": plan.found.removed,
        "images": dict(pictures, live_only=max(0, pictures["live"] - pictures["local"])),
        "preserved": plan.preserved,
        "destroyed": {kind: count - kept.get(kind, 0) for kind, count
                      in posts.native_census(post.live).items() if count > kept.get(kind, 0)},
        "unmatched_markers": plan.unmatched,
        "warnings": list(plan.report.warnings),
        "notices": list(plan.report.notices) + plan.notes,
    }


def cmd_audit(client, args):
    """Say what `update` would undo, before it does.

    `update` builds the same Plan and stops on the same findings. An audit also fails on a
    conversion warning, such as an HTML line that is left out, and `update` only prints it.
    An audit is no protection by itself, because the post can change after it.
    """
    path, fields, body = read_article(args.file)
    result = audit_report(client, args, path, fields, body)

    if args.json:
        print(json.dumps(result, indent=2))
        return 0 if result["clean"] else 1

    ui.heading(f"audit {path.name} against live post {result['post_id']}")
    ui.kv("live title", result["live_title"], 14)
    ui.kv("local title", result["local_title"], 14)
    ui.kv("saved copy", result["base"] or "none, so every difference counts", 14)
    print()

    for kind, count in sorted(result["preserved"].items()):
        ui.ok(f"{count} x {kind} will be kept, at its marker or after the text it follows")
    if result["live_slug"] != result["local_slug"]:
        ui.fail(f"the address differs: live is '{result['live_slug']}', your file says "
                f"'{result['local_slug']}'. `update` refuses to move it")
    for line in result["blockers"]:
        ui.fail(f"fix this first: {line}")
    for piece in result["paid_to_free"]:
        ui.fail(f"paid text would become free: {compare.clip(piece, 160)}")
    for line in result["losses"]:
        ui.fail(f"on the live page: {line}")
    for line in result["staging_losses"]:
        ui.fail(f"only in the staging copy, where nobody published it: {line}")

    for line in result["removed"]:
        ui.step(f"your file no longer holds {line}")

    for line in result["warnings"] + result["notices"]:
        ui.warn(line)

    print()
    if result["clean"]:
        ui.ok("clean. The comparison found no change on Substack that an update would undo.")
        return 0
    stops = [name for name in result["problems"] if name != "conversion"]
    ui.fail(f"{len(result['problems'])} kind(s) of trouble: {', '.join(result['problems'])}. "
            + (f"`update` stops on {', '.join(stops)}." if stops else
               "`update` prints these warnings and goes on."))
    return 1


def cmd_cover(client, args):
    """Replace a post's hero image without touching its text.

    Two things change and nothing else: the `cover_image` field, which is the
    thumbnail Substack serves to the feed, the archive, and social embeds, and
    the one image node in the body that holds the hero.
    """
    given = args.image.startswith(("http://", "https://"))
    if not given and not Path(args.image).is_file():
        die(f"image not found: {args.image}. Nothing was sent.")
    post = posts.Post(client, resolve_post(client, args.id))
    # Publishing copies staging over live. So a live post is patched from its live copy,
    # and a draft from the only copy it has.
    copy = "" if post.published else "draft_"
    body = post.live if post.published else post.staging
    nodes = body["content"]

    index, reason = covers.find_hero(nodes, post.get("cover_image"),
                                     banner_marker=args.banner)
    ui.heading(f"cover {post.id}: {post.title}")
    ui.kv("hero", f"node {index} ({reason})" if index is not None else f"none, {reason}", 12)

    inserting = index is None and args.insert_hero
    if index is None and not args.insert_hero:
        ui.warn("only `cover_image` will change, the body keeps its current first image "
                "(pass --insert-hero to add the cover above it)")

    # `cover` builds on the text it just read. On a live post the live text also replaces the
    # staging copy, so the live text is the ancestor of both.
    intent = gate.Intent.from_now(post, accept_losses=args.accept_losses, can=(ACCEPT,))
    if post.published:
        intent.ancestors["staging"] = [post.copy("live")]

    def steps(url):
        updated = covers.insert_hero(nodes, url) if inserting \
            else covers.patch(nodes, index, url) if index is not None else nodes
        payload = {"cover_image": url, "draft_title": post.get(copy + "title"),
                   "draft_subtitle": post.get(copy + "subtitle") or "",
                   "draft_body": json.dumps(dict(body, content=updated))}
        out = [gate.Step("PUT", f"/drafts/{post.id}", payload)]
        if post.published:
            out.append(gate.Step("POST", f"/drafts/{post.id}/publish",
                                 {"send": False, "share_automatically": False}))
        return updated, out

    if not given:                       # a cover is public, so a paid picture must not become one
        twin, intent.blockers = posts.PaidPictures(post).twin(
            Path(args.image).read_bytes(), Path(args.image).name)
        given, args.image = bool(twin), twin or args.image
    found = gate.check(post, steps(args.image if given else "local://cover")[1], intent)
    if args.dry_run:
        ui.kv("would set", str(Path(args.image).name), 12)
        print(ui.dim("dry run, nothing sent"))
        return 0
    if found.staging:
        ui.warn("the staging copy holds edits that nobody published, and this would remove them:")
        print("\n".join(compare.listing(found.staging)))
    if not args.yes:
        die(f"this changes the cover and the first image of {'LIVE post' if post.published else 'draft'} "
            f"{post.id}. Rerun with --yes to confirm. Nothing was sent.")
    opening = "`cover` publishes the live text again with the new image." if post.published else None
    gate.stop(found, intent, opening)

    url = args.image if given else client.upload_image(args.image)
    ui.step("using the url as given" if given else f"uploaded {Path(args.image).name}")
    updated, requests = steps(url)
    if inserting:
        covers.assert_only_the_hero_moved(nodes, updated, 0, expect_insert=True)
        ui.step("inserted the cover as a new first node")
    elif index is not None:
        covers.assert_only_the_hero_moved(nodes, updated, index)
        ui.step(f"patched node {index}, every other node is byte-identical")
    gate.send(client, requests, post, intent, opening)

    after = posts.Post(client, post.id)
    if after.get("cover_image") != url:
        die("the write returned OK but cover_image did not change. Check the post in "
            "the Substack editor.")
    swapped = {} if inserting or index is None else {compare.key(nodes[index]): updated[index]}
    base.change(client, post.id, lambda data: follow_cover(data, post, url, swapped))
    print()
    ui.ok(f"cover replaced on {post.id}")
    if not post.published:
        return 0
    ui.step(f"post_date unchanged: {after.get('post_date')}")
    ui.step(f"no email sent: email_sent_at is still {after.get('email_sent_at')}")
    if after.slug:
        ui.kv("live", post_url(client, after.slug))
    return 0


def staging_only(post):
    """What the staging copy of a live post holds that the live copy does not."""
    lines = [f"the {name}: {compare.clip(post.get('draft_' + name) or 'empty')}"
             for name in ("title", "subtitle")
             if not same(post.get(name), post.get("draft_" + name))]
    return lines + compare.missing(post.staging, post.live) \
        + [f"without the {line}" for line in compare.missing(post.live, post.staging)]


def follow_cover(data, post, url, swapped):
    """Carry a new cover into a saved copy, so the next push does not report it."""
    if same(data["now"].get("cover_image"), post.get("cover_image")):
        data["now"]["cover_image"] = url
    made = compare.blocks(data["made"]["body"])
    for at, node in enumerate(made):
        held = data["kept"].get(at, node)
        new = held and swapped.get(compare.key(held))
        if new:
            data["kept"][at] = new
    if post.published and data["live"]:
        # The command wrote the live text to both copies.
        data["staging"] = dict(min(data["live"] + [data["staging"]], key=lambda copy:
                                   compare.distance(copy["body"], post.live)))
    for copy in data["live"] + [data["staging"]]:
        copy["body"] = {"type": "doc", "content": [
            swapped.get(compare.key(node), node) for node in compare.blocks(copy["body"])]}


def cmd_agent(client, args):
    """Install these instructions into the user's coding agent."""
    if args.action == "print":
        print(agent.render(args.target or "claude"))
        return 0
    target = args.target or ("claude" if args.user_wide else agent.detect(args.dir))
    path, action = agent.install(target, root=args.dir, force=args.force,
                                 user_wide=args.user_wide)
    verb = {"written": "wrote", "updated": "updated", "appended": "appended to",
            "unchanged": "already current"}[action]
    ui.ok(f"{verb} {path}")
    print()
    print("Your agent can now drive Substack for you. Try asking it:")
    print(ui.dim('  "what Substack drafts do I have?"'))
    print(ui.dim('  "push posts/my-article.md to Substack as a draft"'))
    print(ui.dim('  "back up my whole Substack archive into ./archive"'))
    return 0


def cmd_pull(client, args):
    """Bring live posts down as markdown, with their images."""
    out_dir = Path(args.out or ".").resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    cut_short = False
    if args.all or args.published:
        records = client.posts(published=True, limit=args.limit + 1)
        cut_short = len(records) > args.limit
        targets = [int(record["id"]) for record in records[:args.limit]]
    elif args.id:
        targets = [resolve_post(client, reference) for reference in args.id]
    else:
        die("pass a post id or slug, or --published to pull your live posts")

    written, blocks, trouble = 0, {}, None
    for index, post_id in enumerate(targets, 1):
        post = posts.Post(client, post_id)
        copy = "" if post.published else "draft_"
        slug = post.slug or f"post-{post_id}"
        target = out_dir / f"{slug}.md"
        label = f"[{index}/{len(targets)}] {slug}"
        if target.exists() and not args.force:
            print(f"{label}  exists, skipping (--force to overwrite)")
            continue

        images = ImageStore(out_dir / slug, slug, prefix=f"{slug}/",
                            enabled=not args.no_images)
        body = post.live if post.published else post.staging
        markdown = doc_to_markdown(body, images, skip_leading_images=args.skip_leading_images)

        fields = {
            "title": post.get(copy + "title") or slug,
            "subtitle": post.get(copy + "subtitle") or "",
            "slug": slug,
            "date": (post.get("post_date") or "")[:10],
            "id": post_id,
        }
        for name in ("cover_image",) + SEARCH:
            if post.get(name):
                fields[name] = post.get(name)
        if post.get("audience") and post.get("audience") != "everyone":
            fields["audience"] = post.get("audience")
        target.write_text(fm.dump(fields) + "\n" + markdown, encoding="utf-8")
        written += 1
        print(f"{label}  {target.name}  ({len(images.seen)} image(s))")
        for failure in images.failures:
            ui.warn(f"  {failure}")
        note, lost = remember_pull(client, post, target, body, images.hashes,
                                   args.skip_leading_images)
        trouble = trouble or note
        for line in lost:
            ui.warn(f"  {line}")
        if lost:
            ui.warn("  Each of these stays on Substack while you leave its lines alone in the "
                    "file. To change one, edit it in Substack's editor, then pull again")
        if post.published:
            staged = staging_only(post)
            if staged:
                ui.warn(f"  this is the live text. Substack also holds {len(staged)} "
                        f"unpublished edit(s) that this file lacks")
        for kind, count in posts.native_census(
                [native.node for native in posts.extract_natives(body)]).items():
            blocks[kind] = blocks.get(kind, 0) + count

    print()
    ui.ok(f"wrote {written} file(s) to {out_dir}")
    if trouble:
        ui.warn(trouble)
    if blocks:
        ui.step(f"left a comment line in place of {count_kinds(blocks)}. Keep each line, "
                f"and `update` puts the block back there")
    if cut_short:
        ui.warn(f"stopped at {args.limit} posts, and Substack holds more. Rerun with a "
                f"higher --limit to save the rest")


def remember_pull(client, post, path, body, images, skipped):
    """Save what a pulled file stands for. Returns (trouble, what Markdown cannot hold)."""
    _, fields, text = read_article(path)
    nodes = list(body["content"])
    while skipped and nodes and nodes[0].get("type") == "captionedImage":
        nodes.pop(0)
        skipped -= 1
    body = {"type": "doc", "content": nodes}

    def known(local):
        return images.get(hashlib.sha256(Path(local).read_bytes()).hexdigest())
    doc, report = Converter(base_dir=path.parent, upload=known).convert(text)
    natives = posts.extract_natives(body)
    raw, _ = posts.place_natives(doc, natives, report.markers)
    kept, unpaired = compare.pair_up(raw, body)
    made = {"title": posts.article_title(fields, path),
            "subtitle": posts.article_subtitle(fields) or "",
            "slug": posts.article_slug(fields)}
    made.update(posts.seo_payload(fields))
    if fm.get(fields, "cover_image"):
        made["cover_image"] = fm.get(fields, "cover_image")
    shown = [kept.get(at, node) for at, node in enumerate(compare.blocks(raw))]
    stands = {"title": made["title"], "subtitle": made["subtitle"],
              "body": {"type": "doc", "content": [node for node in shown if node]}}
    note = base.save(client, post.id, path, {
        "staging": stands, "live": [stands] if post.published else [], "now": dict(made),
        "made": dict(made, body=compare.blocks(raw)), "kept": kept, "images": images,
        "furniture": [], "whole": True,
        "marks": posts.marker_forms(natives, report.markers)})
    return note, compare.lost_in_markdown(raw, kept, unpaired)


def cmd_set(client, args):
    payload = {}
    if args.title:
        payload["draft_title"] = args.title
    if args.subtitle:
        payload["draft_subtitle"] = args.subtitle
    if args.slug:
        payload["slug"] = args.slug.strip()
    if not payload:
        die("nothing to set: pass --title, --subtitle, or --slug")
    post = posts.Post(client, resolve_post(client, args.id))
    if payload.get("slug") == post.slug:
        payload.pop("slug", None)       # Substack returns 400 for a slug a post already has
        if not payload:
            print(f"post {post.id} already has the slug '{args.slug}', nothing to do")
            return
    steps = [gate.Step("PUT", f"/drafts/{post.id}", payload)]
    intent = gate.Intent.from_now(post, address=payload.get("slug"))
    gate.stop(gate.check(post, steps, intent), intent)
    emailed = post.get("email_sent_at")
    if (post.published or emailed) and post.slug and "slug" in payload and not args.yes:
        die((f"post {post.id} is live at {post_url(client, post.slug)}\n" if post.published else
             f"subscribers got post {post.id} by email on {emailed}, with the address "
             f"{post_url(client, post.slug)}\n")
            + f"A new slug moves it at once to {post_url(client, args.slug)}\n"
            f"The old address then returns 404 with no redirect, and links to it break.\n\n"
            f"Rerun with --yes to confirm. Nothing was sent.")
    gate.send(client, steps, post, intent)

    def follow(data):
        for field, name in (("draft_title", "title"), ("draft_subtitle", "subtitle"),
                            ("slug", "slug")):
            known = data["now"].get(name) if name == "slug" else data["staging"][name]
            if field in payload and same(known, post.get(field)):
                data["now"][name] = payload[field]
                if name != "slug":
                    data["staging"] = dict(data["staging"], **{name: payload[field]})
    base.change(client, post.id, follow)
    ui.ok(f"updated {post.id}: {json.dumps(payload)}")
    if post.published and (args.title or args.subtitle):
        ui.step("the live page still shows the old words. They wait in the staging copy until "
                "`substack update`")


def cmd_delete(client, args):
    post = posts.Post(client, resolve_post(client, args.id))
    if post.published:
        die(f"post {post.id} ('{post.title}') is PUBLISHED. This refuses to delete a live "
            f"post. Run `substack unpublish {post.id} --yes` first if you mean it.")
    gate.send(client, [gate.Step("DELETE", f"/drafts/{post.id}")], post)
    ui.ok(f"deleted draft {post.id}: {post.title}")


def cmd_publish(client, args):
    if not args.yes:
        die("`publish` goes live IMMEDIATELY and emails your subscribers unless you "
            "pass --no-email. The API ignores future dates, so use `schedule` for "
            "those. Rerun with --yes to confirm.")
    post = posts.Post(client, resolve_post(client, args.id))
    if post.published:
        die(f"post {post.id} ('{post.title}') is already live. Publishing it again "
            f"could email your subscribers twice and would put staging edits on the live "
            f"page. To change the live page, use `substack update`. Nothing was sent.")
    emailed = None if args.no_email else know_about_email(post)
    send = not args.no_email and (not emailed or args.resend_email)
    response = gate.send(client, [gate.Step("POST", f"/drafts/{post.id}/publish", {
        "send": send, "share_automatically": False})], post, gate.Intent.from_now(
            post, email=True if send else None, resend=args.resend_email))
    base.change(client, post.id, lambda data: data.update(live=[data["staging"]]))
    ui.ok(f"published {post.id}: {post.get('draft_title')} "
          f"(email {'sent' if send else 'skipped'})")
    if emailed and not send and not args.no_email:
        ui.warn(f"subscribers already got this post by email on {emailed}, so this run sent "
                f"none. To email them again, unpublish it and publish with --resend-email")
    slug = (response or {}).get("slug") or client.draft(post.id).get("slug")
    if slug:
        ui.kv("live", post_url(client, slug))


def cmd_unpublish(client, args):
    if not args.yes:
        die("`unpublish` removes the post from your public site and its URL starts "
            "returning 404. The content survives as a draft. Rerun with --yes.")
    post = posts.Post(client, resolve_post(client, args.id))
    if not post.published:
        print(f"{post.id} ('{post.title}') is already a draft, nothing to do")
        return
    # The draft copy is what stays in the editor, so live words it lacks could go.
    gate.send(client, [gate.Step("POST", f"/drafts/{post.id}/unpublish", {})], post,
              gate.Intent(accept_losses=args.accept_losses, can=(ACCEPT,)),
              f"After `unpublish` you keep the staging copy, and live post {post.id} holds more. "
              f"Run `substack pull {post.id} -o saved` to save the live text.")
    if client.draft(post.id).get("is_published"):
        die(f"the unpublish call returned OK but {post.id} is still published. "
            f"Do it in the Substack UI.")
    ui.ok(f"unpublished {post.id}: {post.title} (now a draft, the public URL is dead)")
    if post.get("email_sent_at"):
        ui.step(f"subscribers got this post by email on {post.get('email_sent_at')}. A later "
                f"`publish` or `schedule` sends no second email unless you add --resend-email")


def cmd_schedule(client, args):
    when = parse_when(args.at)
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if when <= now:
        die(f"{when} is in the past, and it is {now} now. Substack could send the post at "
            f"once. Pick a later time. Nothing was sent.")
    post = posts.Post(client, resolve_post(client, args.id))
    post_id = post.id
    if post.published:
        die(f"post {post_id} is already published")
    audience = posts.audience_name(args.audience or post.get("audience"))
    # JSON null asks for no email. The string "none" gets a 500 with an empty error body.
    # docs/api-notes.md says which parts of this nobody has confirmed.
    release = {"trigger_at": when, "post_audience": audience,
               "email_audience": None if args.no_email else audience}
    steps = [gate.Step("POST", client.schedule_path(post_id), release, hub=True)]
    intent = gate.Intent.from_now(post, email=True, resend=args.resend_email)
    gate.stop(gate.check(post, steps, intent), intent)
    ui.kv("post", f"{post_id} ('{post.title}')", 9)
    ui.kv("time", when, 9)
    ui.kv("readers", audience, 9)
    ui.kv("email", release["email_audience"] or "nobody", 9)
    gate.send(client, steps, post, intent)
    ui.ok(f"scheduled {post_id}. Look at the release in Substack's editor, because nobody has "
          f"confirmed which readers Substack emails for each group")


def cmd_unschedule(client, args):
    post = posts.Post(client, resolve_post(client, args.id))
    existing = client.get(client.schedule_path(post.id), hub=True)
    if not existing:
        print(f"post {post.id} has no scheduled release")
        return
    gate.send(client, [gate.Step("DELETE", client.schedule_path(post.id), hub=True)], post)
    ui.ok(f"unscheduled {post.id} (was set for {existing[0].get('trigger_at')})")


def cmd_note(client, args):
    from .md2pm import hide, parse_inline, split_markers
    if args.file:
        _, text = fm.split(Path(args.file).read_text(encoding="utf-8"))
    else:
        text = args.text or ""
    text = text.strip()
    if not text:
        die("empty note")
    if any(marker.get("kind") == "paywall" for line in text.split("\n")
           for marker in split_markers(hide(line))[0]):
        die("this text has a paywall line, and everyone can read a Note. Take the line and the "
            "paid text out. Nothing was sent.")

    paragraphs = [part.strip() for part in re.split(r"\n\s*\n", text) if part.strip()]
    content = [{"type": "paragraph", "content": parse_inline(hide(part.replace("\n", " ")))}
               for part in paragraphs]
    payload = {"bodyJson": {"type": "doc", "attrs": {"schemaVersion": "v1"},
                            "content": content},
               "tabId": "for-you", "surface": "feed", "replyMinimumRole": "everyone"}

    if args.dry_run:
        print(ui.bold(f"note preview  ({len(text)} chars, {len(paragraphs)} paragraphs)"))
        for part in paragraphs:
            print("  | " + part)
        for reference in args.image:
            print(f"  [image] {reference}")
        print(ui.dim("dry run, nothing posted"))
        return

    attachments = []
    for reference in args.image:
        url = reference if reference.startswith("http") \
            else client.upload_image(Path(reference))
        # /comment/attachment is a separate pipeline from the post image endpoint.
        # It returns null rather than an error for video, so notes are images only.
        attachment = gate.send(client, [gate.Step("POST", "/comment/attachment",
                                                  {"type": "image", "url": url})])
        if not attachment or not attachment.get("id"):
            die(f"Substack refused the attachment for {reference}. Notes take images "
                f"only, and the url has to be publicly reachable.")
        attachments.append(attachment["id"])
        ui.step(f"attached image {attachment['id']}")
    if attachments:
        payload["attachmentIds"] = attachments

    response = gate.send(client, [gate.Step("POST", "/comment/feed", payload)])
    ui.ok(f"posted note {response['id']}")
    ui.step("this command posts at once. To schedule a Note, use Substack's own app or editor")


def cmd_note_delete(client, args):
    # Deleting a note that is already gone returns 403, which the generic handler
    # would report as an expired cookie. Check first so the message is the truth.
    # A note is only readable at /reader/comment/{id} on substack.com.
    try:
        client.get(f"/reader/comment/{int(args.id)}", hub=True)
    except CLIError:
        die(f"note {args.id} does not exist (already deleted, or not yours).")
    gate.send(client, [gate.Step("DELETE", f"/comment/{int(args.id)}")])
    ui.ok(f"deleted note {args.id}")


def cmd_sitemap(client, args):
    pairs = sitemap.collect(client.config.publication_url, log=ui.step)
    if not pairs:
        die("nothing fetched from the feed or sitemap.xml, so nothing was written")
    if args.json:
        payload = [{"title": title, "url": url} for title, url in pairs]
        text = json.dumps(payload, indent=2)
    else:
        text = sitemap.to_markdown(pairs, client.config.publication_url)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
        ui.ok(f"wrote {args.out} ({len(pairs)} posts)")
    else:
        print(text)


# ---------------------------------------------------------------- parser

NO_CLIENT = {"init", "render", "agent"}


def build_parser():
    parser = argparse.ArgumentParser(
        prog="substack",
        description="Push, pull, and publish Substack posts from the command line.",
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--version", action="version", version=f"substack-cli {__version__}\n{CREDIT}")
    parser.add_argument("--config", metavar="PATH", help="use this config file")
    parser.add_argument("-v", "--verbose", action="store_true", help="log every HTTP call")
    sub = parser.add_subparsers(dest="command", required=True, metavar="<command>")

    def add(name, help_text):
        return sub.add_parser(name, help=help_text, description=help_text)

    setup = add("init", "save credentials and verify them")
    setup.add_argument("--url", help="publication URL, skips the prompt")
    setup.add_argument("--token", help="connect.sid cookie, skips the prompt")
    setup.add_argument("--hub-token", nargs="?", const="", default=None,
                       help="also store the substack.sid cookie, which enables scheduling")
    setup.add_argument("--local", action="store_true",
                       help="write ./.substack.json instead of the user config")

    add("doctor", "check auth and print the resolved configuration")

    listing = add("list", "list drafts, or published posts with --published")
    listing.add_argument("--published", action="store_true")
    listing.add_argument("--limit", type=int, default=25)
    listing.add_argument("--json", action="store_true")

    get = add("get", "print one post's metadata")
    get.add_argument("id", help="post id or slug")
    get.add_argument("--json", action="store_true", help="the full API record")

    add("templates", "list the saved post templates on this account")

    render = add("render", "convert markdown to ProseMirror JSON offline, send nothing")
    render.add_argument("file")
    render.add_argument("-o", "--out", help="write to a file instead of stdout")

    push = add("push", "create or update a DRAFT from a markdown file")
    push.add_argument("file")
    push.add_argument("--template", metavar="NAME", help="wrap in a saved post template")
    push.add_argument("--no-template", action="store_true",
                      help="ignore the template configured in your config file")
    push.add_argument("--no-images", action="store_true",
                      help="skip uploading local images, tables, and the cover")
    push.add_argument("--drop-block", action="append", default=[], metavar="KIND",
                        help="take one editor-only block out of the post, or skip a marker line "
                             "that no block answers, such as video or video:2. Repeatable.")
    push.add_argument("--no-preserve", action="store_true",
                      help="drop every editor-only block except the paywall")
    push.add_argument("--accept-losses", action="store_true",
                      help="replace what Substack holds and the file lacks")
    push.add_argument("--make-free", action="append", default=[], metavar="TEXT",
                      help="show this paid text to everyone. Name it by its first words. "
                           "Repeatable.")
    push.add_argument("--allow-block", action="append", default=[], metavar="KIND",
                      help="carry over a kind of block that this tool does not know")

    update = add("update", "rewrite an already LIVE post, without an email")
    update.add_argument("file")
    update.add_argument("--yes", action="store_true", help="confirm rewriting the live page")
    update.add_argument("--template", metavar="NAME")
    update.add_argument("--no-template", action="store_true")
    update.add_argument("--no-images", action="store_true")
    update.add_argument("--drop-block", action="append", default=[], metavar="KIND",
                        help="take one editor-only block out of the post, or skip a marker line "
                             "that no block answers, such as video or video:2. Repeatable.")
    update.add_argument("--no-preserve", action="store_true",
                        help="drop every editor-only block except the paywall")
    update.add_argument("--accept-losses", action="store_true",
                      help="replace what Substack holds and the file lacks")
    update.add_argument("--make-free", action="append", default=[], metavar="TEXT",
                      help="show this paid text to everyone. Name it by its first words. "
                           "Repeatable.")
    update.add_argument("--allow-block", action="append", default=[], metavar="KIND",
                      help="carry over a kind of block that this tool does not know")

    audit = add("audit", "report what `update` would undo on Substack")
    audit.add_argument("file")
    audit.add_argument("--json", action="store_true",
                       help="machine-readable result, with a `clean` field to gate on")
    audit.add_argument("--template", metavar="NAME")
    audit.add_argument("--no-template", action="store_true")
    audit.add_argument("--allow-block", action="append", default=[], metavar="KIND",
                       help="carry over a kind of block that this tool does not know")

    cover = add("cover", "replace a post's hero image without touching its text")
    cover.add_argument("id", help="post id or slug")
    cover.add_argument("--image", required=True, metavar="PATH_OR_URL")
    cover.add_argument("--yes", action="store_true", help="confirm the write")
    cover.add_argument("--accept-losses", action="store_true",
                       help="drop staging edits that nobody published")
    cover.add_argument("--dry-run", action="store_true",
                       help="say which node would change, then stop")
    cover.add_argument("--insert-hero", action="store_true",
                       help="add the cover as a new first node when the post has none")
    cover.add_argument("--banner", metavar="SUBSTRING",
                       help="src fragment identifying a template banner to skip")

    agent_cmd = add("agent", "teach your coding agent to drive this tool")
    agent_cmd.add_argument("action", nargs="?", default="install",
                           choices=["install", "print"])
    agent_cmd.add_argument("--target", choices=sorted(agent.TARGETS),
                           help="claude, cursor, agents, or codex. Detected by default.")
    agent_cmd.add_argument("--dir", metavar="PATH", help="project root (default: current)")
    agent_cmd.add_argument("--global", dest="user_wide", action="store_true",
                           help="install for every project, into your home directory "
                                "(claude and cursor only)")
    agent_cmd.add_argument("--force", action="store_true",
                           help="overwrite an existing skill file")

    pull = add("pull", "download live posts as markdown plus their images")
    pull.add_argument("id", nargs="*", help="post ids or slugs")
    pull.add_argument("--published", action="store_true", help="every published post")
    pull.add_argument("--all", action="store_true", help="alias for --published")
    pull.add_argument("--limit", type=int, default=500)
    pull.add_argument("-o", "--out", help="output directory (default: current)")
    pull.add_argument("--force", action="store_true", help="overwrite existing files")
    pull.add_argument("--no-images", action="store_true",
                      help="keep CDN urls instead of downloading the images")
    pull.add_argument("--skip-leading-images", type=int, default=0, metavar="N",
                      help="drop N images at the top (template banners, hero cover)")

    setter = add("set", "change a post's title, subtitle, or slug")
    setter.add_argument("id")
    setter.add_argument("--title")
    setter.add_argument("--subtitle")
    setter.add_argument("--slug")
    setter.add_argument("--yes", action="store_true",
                        help="confirm a new slug on a live or emailed post, which moves its address")

    delete = add("delete", "delete a draft (refuses published posts)")
    delete.add_argument("id")

    publish = add("publish", "publish a draft NOW (irreversible, may email subscribers)")
    publish.add_argument("id")
    publish.add_argument("--yes", action="store_true")
    publish.add_argument("--no-email", action="store_true",
                         help="put it on the web without emailing subscribers")
    publish.add_argument("--resend-email", action="store_true",
                         help="email subscribers again when they already got this post")

    unpublish = add("unpublish", "take a live post back to draft state")
    unpublish.add_argument("id")
    unpublish.add_argument("--yes", action="store_true")
    unpublish.add_argument("--accept-losses", action="store_true",
                           help="go on when the staging copy lacks words from the live page")

    schedule = add("schedule", "schedule a draft to publish itself later")
    schedule.add_argument("id")
    schedule.add_argument("--at", required=True, metavar="WHEN",
                          help="'2027-01-09 09:00' (local), '2027-01-09' (9am local), "
                               "or '2027-01-09T09:00:00Z'")
    schedule.add_argument("--no-email", action="store_true",
                          help="put it on the web without emailing subscribers")
    schedule.add_argument("--resend-email", action="store_true",
                          help="email subscribers again when they already got this post")
    schedule.add_argument("--audience", choices=list(posts.AUDIENCES) + ["only_founding"],
                          help="stop unless the draft is for these readers. The release always "
                               "follows the draft")

    unschedule = add("unschedule", "cancel a scheduled release")
    unschedule.add_argument("id")

    note = add("note", "post a Substack Note (publishes immediately)")
    note.add_argument("text", nargs="?")
    note.add_argument("--file", help="read the note body from a markdown file")
    note.add_argument("--image", action="append", default=[], metavar="PATH_OR_URL",
                      help="attach an image. Repeatable. Images only, no video.")
    note.add_argument("--dry-run", action="store_true",
                      help="print exactly what would be posted, then stop")

    note_delete = add("note-delete", "delete one of your Notes")
    note_delete.add_argument("id")

    site = add("sitemap", "list the live posts in your feed and sitemap.xml")
    site.add_argument("-o", "--out", help="write to a file instead of stdout")
    site.add_argument("--json", action="store_true")

    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    handler = globals()["cmd_" + args.command.replace("-", "_")]
    try:
        client = None
        if args.command not in NO_CLIENT:
            client = Client(config_module.load(args.config), verbose=args.verbose)
        return handler(client, args) or 0
    except CLIError as exc:
        print(f"\n{ui.red('error')}  {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\ninterrupted", file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())
