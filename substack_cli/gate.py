"""The one gate in front of every write.

A command hands over the exact requests it wants to send, the post it built them from, and
what the user allowed. The gate works out the post that those requests would leave behind,
from the requests themselves. Then `check` compares that result with the post on Substack
now: text, paid text, audience, address, email and title. A request goes out only when the
comparison finds nothing, or when the user allowed what it found.

`Client` refuses every write that holds no permit, and only this module hands out permits.
So a new command cannot skip the comparison by accident.
"""
import json
import re

from . import compare, posts, ui
from .errors import CLIError, die

ACCEPT = "--accept-losses"
FIELDS = ("cover_image", "search_engine_title", "search_engine_description")
POST = re.compile(r"^/drafts/(\d+)(?:/(publish|unpublish|scheduled_release))?(?:\?.*)?$")
# These requests reach no post: a picture upload and a Note.
APART = re.compile(r"^/(?:image|comment/attachment|comment/feed|comment/\d+)$")


class Ungated(RuntimeError):
    """A write reached the client without a permit. This is a fault in the tool."""


class Step:
    """One exact request."""

    def __init__(self, method, path, payload=None, hub=False):
        self.method, self.path, self.payload, self.hub = method, path, payload, hub
        found = POST.match(path)
        self.post_id = int(found.group(1)) if found else None
        self.action = (found.group(2) or {"PUT": "write", "DELETE": "delete"}.get(method)) \
            if found else "create" if (method, path) == ("POST", "/drafts") \
            else "apart" if APART.match(path) else None
        if self.action == "scheduled_release" and method == "DELETE":
            self.action = "unschedule"

    def form(self):
        return json.dumps([self.method, self.path, self.payload, bool(self.hub)], sort_keys=True)


class Intent:
    """What the user asked for and allowed. The defaults allow nothing.

    `ancestors` holds the texts that the new text was built from, for each copy of the post.
    None in a list means that nobody knows, and then every difference counts. `known` holds
    the values of single fields in the same way. `can` lists the flags that the command
    has, so a message never offers a flag that is missing.
    """

    def __init__(self, ancestors=None, known=None, accept_losses=False, make_free=(), can=(),
                 email=None, resend=False, address=None, blockers=(), losses=(), dropped=()):
        self.ancestors = ancestors or {"live": [None], "staging": [None]}
        self.known, self.accept_losses = known or {}, accept_losses
        self.make_free, self.can = list(make_free or ()), can
        self.email, self.resend, self.address = email, resend, address
        self.blockers, self.losses, self.dropped = list(blockers), list(losses), list(dropped)

    @classmethod
    def from_now(cls, post, **options):
        """For a command that changes the post it just read, without a file in between."""
        return cls(ancestors={"live": [post.copy("live")], "staging": [post.copy("staging")]},
                   known={name: [post.get(name)] for name in FIELDS + ("slug",)}, **options)


# ---------------------------------------------------------------- the result

def outcome(post, steps):
    """(the post after these requests, the groups that would get an email, the releases)."""
    record = dict(post.record) if post else {}
    emails, releases, gone = [], [], False
    for step in steps:
        if step.action is None:
            die(f"the gate does not know the request {step.method} {step.path}. Nothing was sent.")
        if step.action == "apart":
            continue
        if step.action != "create" and (post is None or step.post_id != post.id):
            die(f"{step.method} {step.path} came without the post it was built from. Nothing was "
                f"sent.")
        if step.action == "create":
            record = {"is_published": False, "slug": None, "draft_subtitle": None,
                      **step.payload}
        elif step.action == "write":
            record.update(step.payload)
        elif step.action == "publish":
            for name in ("title", "subtitle", "body"):
                record[name] = record.get("draft_" + name)
            record["body"] = record["body"] or '{"type": "doc", "content": []}'
            record["is_published"] = True
            if step.payload.get("send") is not False:
                emails.append(posts.audience_name(record.get("audience")))
        elif step.action == "unpublish":
            record["is_published"] = False
        elif step.action == "scheduled_release":
            releases.append(step.payload)
            if step.payload.get("email_audience") is not None:
                emails.append(step.payload["email_audience"])
        elif step.action == "delete":
            gone = True
    after = posts.Post(None, post.id if post else None, record) if record else None
    return after, emails, releases, gone


# ---------------------------------------------------------------- the comparison

class Findings:
    """What stands between the requests and Substack.

    `blockers`  the user has to fix these
    `paid`      paid text that would become free, minus each piece the user named
    `losses`    what the copy that is written first holds and the result lacks
    `staging`   the same for the staging copy, when the live page is written
    `removed`   what the writer took out. It stops nothing, and the user always sees it
    """

    def __init__(self):
        self.blockers, self.every_paid, self.paid = [], [], []
        self.losses, self.staging, self.removed = [], [], []

    def clean(self):
        return not (self.blockers or self.paid or self.losses or self.staging)


def same(one, two):
    """Substack stores an empty field as null or as an empty string."""
    return (one or None) == (two or None)


def check(post, steps, intent):
    """Compare the post on Substack now with the post that `steps` would leave behind."""
    found = Findings()
    found.blockers += intent.blockers
    after, emails, releases, gone = outcome(post, steps)
    if after is None:                   # a Note or a picture, which has no post to compare
        return found
    if gone:
        if post.published:
            found.blockers.append(f"post {post.id} is live, and this would delete it")
        return found

    _email(found, post, after, emails, releases, intent)
    _fields(found, post, after, intent)
    if post is None:
        return found
    rewrites = after.published and post.published and any(s.action == "publish" for s in steps)
    if post.published and not after.published:
        found.losses += [f"the {name}: {compare.clip(post.get(name))}"
                         for name in ("title", "subtitle")
                         if post.get(name) and not same(post.get(name), post.get("draft_" + name))]
        found.losses += compare.missing(post.live, post.staging)
        return found
    _text(found, post, after, rewrites, intent)
    _paid(found, post, after, rewrites, intent)
    return found


def _email(found, post, after, emails, releases, intent):
    audience = posts.audience_name(after.get("audience"))
    for release in releases:
        if audience not in posts.AUDIENCES:
            found.blockers.append(
                f"the audience of the draft reads '{audience}'. A release needs one of "
                f"{', '.join(posts.AUDIENCES)}. Set it in Substack's editor")
        elif release.get("post_audience") != audience:
            found.blockers.append(
                f"the release is for '{release.get('post_audience')}', and the audience of the "
                f"draft is '{audience}'. Leave --audience out to use the draft's own, or change "
                f"the draft in Substack's editor")
        elif release.get("email_audience") not in (None, audience):
            found.blockers.append(f"the email would go to '{release.get('email_audience')}', and "
                                  f"the audience of the draft is '{audience}'")
    if not emails:
        return
    if intent.email is None:
        found.blockers.append("this would email subscribers, and the command never asked for an "
                              "email")
        return
    if post is not None and "email_sent_at" not in post.record:
        found.blockers.append(
            f"Substack's answer for post {post.id} lacks email_sent_at, so nothing can say whether "
            f"subscribers already got it. Rerun with --no-email, or use Substack's editor")
    elif post is not None and post.get("email_sent_at") and not intent.resend:
        found.blockers.append(
            f"subscribers already got post {post.id} by email on {post.get('email_sent_at')}. "
            f"Rerun with --no-email to put it on the web only, or with --resend-email to email "
            f"them again")


def _fields(found, post, after, intent):
    """Audience, address and title."""
    slug, title = after.slug, after.get("draft_title")
    if post is None:
        if posts.audience_name(after.get("audience")) not in posts.AUDIENCES:
            found.blockers.append(f"a new draft needs an audience: {', '.join(posts.AUDIENCES)}")
        if not title:
            found.blockers.append("a new draft needs a title")
        return
    if after.get("audience") != post.get("audience"):
        found.blockers.append(f"this would change the audience from '{post.get('audience')}' to "
                              f"'{after.get('audience')}'. Do that in Substack's editor")
    if not title and post.get("draft_title"):
        found.blockers.append(f"this would leave the post without its title, "
                              f"'{compare.clip(post.get('draft_title'))}'")
    if slug == post.slug:
        return
    if not posts.SLUG_OK.match(str(slug or "")):
        found.blockers.append(f"{slug!r} is no valid slug. Use lowercase words joined by single "
                              f"hyphens: my-post-url")
    elif post.published and intent.address != slug:
        found.blockers.append(f"this would move the address of a live post from '{post.slug}' to "
                              f"'{slug}'. The old address then returns 404 with no redirect. To "
                              f"move it on purpose: substack set {post.id} --slug {slug} --yes")
    elif post.get("email_sent_at") and post.slug and intent.address != slug:
        found.blockers.append(f"subscribers got this post by email on {post.get('email_sent_at')}, "
                              f"and the links in that email end in '{post.slug}'. This would move "
                              f"the post to '{slug}', and those links would return 404. Write "
                              f"`slug: {post.slug}` in the file. To move it on purpose: substack "
                              f"set {post.id} --slug {slug} --yes")
    elif not post.published and post.slug:
        found.losses += _field("slug", post.slug, slug, intent.known.get("slug"))


def _field(name, theirs, mine, known):
    """A changed field is a loss unless the writer last saw the value that is there."""
    if same(theirs, mine) or any(same(theirs, value) for value in known or ()):
        return []
    return [f"the {name}: Substack has '{compare.clip(theirs or '')}', and your file has "
            f"'{compare.clip(mine or '')}'"]


def _text(found, post, after, rewrites, intent):
    """What the new text undoes, what the writer removed, and what is left of the post."""
    dropped = [compare.key(node) for node in intent.dropped]

    def without(doc):                   # a block that the user named is no loss
        left, out = list(dropped), []
        for node in doc["content"]:
            if compare.key(node) in left:
                left.remove(compare.key(node))
            else:
                out.append(node)
        return {"type": "doc", "content": out}

    def lines(copy):
        theirs, mine = post.copy(copy), after.copy(copy)
        body = without(theirs["body"])

        def against(was):
            out = []
            for name in ("title", "subtitle"):
                out += _field(name if copy == "live" else f"staging {name}", theirs[name],
                              mine[name], was and [was[name]])
            return out + compare.conflicts(was and was["body"], body, mine["body"])
        return min((against(was) for was in intent.ancestors.get(copy) or [None]), key=len)

    first = "live" if rewrites else "staging"
    found.losses = lines(first) + found.losses
    for name in FIELDS:
        if same(after.get(name), post.get(name)) and name in post.record:
            continue
        if name not in post.record:
            if name in after.record:
                found.losses.append(f"{name}: Substack's answer does not hold it, so nothing can "
                                    f"say what this would replace")
        else:
            found.losses += _field(name, post.get(name), after.get(name),
                                   intent.known.get(name))
    found.losses += intent.losses
    if rewrites:
        told = [line.replace("staging ", "") for line in found.losses]
        found.staging = [line for line in lines("staging")
                         if line.replace("staging ", "") not in told]

    theirs, mine = post.copy(first), after.copy(first)
    before, now = compare.weight(theirs["body"]), compare.weight(mine["body"])
    if before and not now:
        found.blockers.append(
            f"this would leave the post empty. Substack holds about {before} words there. "
            + (f"To take the post down, run `substack unpublish {post.id} --yes`"
               if post.published else f"To delete the draft, run `substack delete {post.id}`"))
    elif before - now >= 40 and now * 2 < before:
        found.losses.append(f"more than half of the post: about {before} words now, and about "
                            f"{now} after this")
    for name in ("title", "subtitle"):
        if theirs[name] and not same(theirs[name], mine[name]):
            found.removed.append(f"the {name} '{compare.clip(theirs[name])}'"
                                 + (f", and '{compare.clip(mine[name])}' comes in its place"
                                    if mine[name] else ""))
    found.removed += compare.removed(theirs["body"], mine["body"])


def _paid(found, post, after, rewrites, intent):
    """Paid text, a paid link or a paid picture that anyone could see after the write."""
    public = ("title", "subtitle", "draft_title", "draft_subtitle", "slug") + FIELDS
    said = [str(post.get(name)) for name in public if post.get(name)]
    says = [str(after.get(name)) for name in public if after.get(name)]
    paid_post = posts.audience_name(post.get("audience") or "everyone") != "everyone"
    changed = rewrites or [compare.key(node) for node in compare.blocks(after.staging)] \
        != [compare.key(node) for node in compare.blocks(post.staging)]
    mine = after.staging if changed else None
    found.every_paid = compare.paid_to_free(post.staging, mine, post.live, said, says, paid_post)
    if post.published:
        found.every_paid += compare.paid_to_free(
            post.live, mine, None if rewrites else post.staging, said, says, paid_post)
    found.every_paid = list(dict.fromkeys(found.every_paid))
    found.paid, lines = compare.name_pieces(found.every_paid, intent.make_free)
    found.blockers += lines


# ---------------------------------------------------------------- what the user reads

def report(found, intent):
    """(lines, flags). The lines name what stops the write and only commands that work."""
    out, flags = [], []
    if found.blockers:
        out += ["", "Fix this first:"] + compare.listing(found.blockers, 1000)
    if found.paid:
        out += ["", "PAID TEXT WOULD BECOME FREE. It sits behind the paywall now, and this write "
                    "would show it to everyone:"]
        for piece in found.paid:
            out.append("  " + compare.clip(piece, 160))
            if "--make-free" in intent.can:
                out.append(f'    --make-free "{compare.shortest_name(piece, found.every_paid)}"')
        out.append("  Take it out of the free part"
                   + (", or add the line under each piece that you want to be free"
                      if "--make-free" in intent.can else ""))
    if (found.losses or found.staging) and not intent.accept_losses:
        if found.losses:
            out += ["", "Substack holds this, and the write would replace it:"]
            out += compare.listing(found.losses, 1000)
        if found.staging:
            out += ["", "Only the staging copy holds this, where nobody published it:"]
            out += compare.listing(found.staging, 1000)
        if ACCEPT in intent.can:
            if found.blockers or found.paid:
                out += ["", f"{ACCEPT} does not pass the first part. It passes only the last one."]
            else:
                flags.append(ACCEPT)
    return out, flags


def stop(found, intent, opening=None):
    """Stop when something in `found` is not allowed."""
    out, flags = report(found, intent)
    if not out:
        return
    if opening is None and out[1:2] == ["Fix this first:"] and len(found.blockers) == 1 \
            and len(out) == 3:
        die(f"{found.blockers[0]}. Nothing was sent.")
    die("\n".join(([opening] if opening else []) + ["Nothing was sent."] + out
                  + (["", f"To replace it anyway, add {' '.join(flags)}."] if flags else [])))


# ---------------------------------------------------------------- the way out

def allow(client, step):
    client._permit = step.form()


def redeem(client, method, path, payload=None, hub=False):
    """The client calls this before every write. A permit covers one exact request."""
    permit, client._permit = getattr(client, "_permit", None), None
    if permit != Step(method, path, payload, hub).form():
        raise Ungated(f"{method} {path} skipped the gate, so nothing was sent. This is a fault in "
                      f"substack-cli. Please report it.")


def fire(client, step):
    allow(client, step)
    if step.method == "PUT":
        return client.put(step.path, step.payload)
    if step.method == "DELETE":
        return client.delete(step.path, hub=step.hub)
    return client.post(step.path, step.payload, hub=step.hub)


def releases(client, post, steps):
    """Stop when a release waits that could email subscribers a second time."""
    going_live = any(step.action == "publish" for step in steps) and not post.published
    schedules = any(step.action == "scheduled_release" for step in steps)
    if not (going_live or schedules or any(step.action == "unpublish" for step in steps)):
        return
    waiting, asked = None, bool(client.config.hub_session_token)
    if asked or schedules:              # `schedule` cannot work without the second cookie
        try:
            waiting = client.get(client.schedule_path(post.id), hub=True)
        except CLIError:
            if schedules:
                raise
            asked = False
    if waiting:
        die(f"post {post.id} has a scheduled release for {waiting[0].get('trigger_at')}, and that "
            f"release can still email your subscribers. Run `substack unschedule {post.id}` "
            f"first. Nothing was sent.")
    if not asked:
        ui.warn("could not check for a scheduled release, which could email subscribers later. "
                "That needs the substack.sid cookie: substack init --hub-token")


def send(client, steps, post=None, intent=None, opening=None):
    """Read the post again, compare, and only then send. Returns the last answer."""
    intent = intent or Intent()
    now = post
    if post is not None:
        releases(client, post, steps)
        now = posts.still_the_same(client, post)
    stop(check(now, steps, intent), intent, opening)
    answer = None
    for at, step in enumerate(steps):
        if at:
            _confirm(client, outcome(now, steps[:at])[0])
        answer = fire(client, step)
    return answer


def _confirm(client, wanted):
    """Between two requests: the post has to look the way the first one left it."""
    now = posts.Post(client, wanted.id)

    def form(value, name):
        if name.endswith("body"):
            return [compare.key(node) for node in compare.blocks(value)]
        return value or None
    moved = [name for name in ("is_published", "slug", "title", "subtitle", "draft_title",
                               "draft_subtitle", "audience")
             if form(now.get(name), name) != form(wanted.get(name), name)]
    for name, one, two in (("body", now.live, wanted.live),
                           ("draft_body", now.staging, wanted.staging)):
        if form(one or [], "body") != form(two or [], "body"):
            moved.append(name)
    if moved:
        die(f"post {wanted.id} changed on Substack while this command ran ({', '.join(moved)}). "
            f"The staging copy holds the new text. The live page was not touched. Look at the "
            f"post in Substack's editor before you run this again.")
