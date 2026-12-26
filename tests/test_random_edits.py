"""Random edits to both sides of one post, checked without the comparison code.

Each round pulls one random post, edits it on Substack and in the file, then runs `push`
or `update`. Every block carries its own id, and every edit leaves a word that appears
nowhere else. So a plain text search can tell what survived.

1. When the command writes, each edit made on Substack is still there.
2. When only the writer edited, the command asks nothing. The exceptions are the promises
   themselves: paid text that would become free, formatting that Markdown cannot hold in a
   block the writer edited, and an editor block that the file holds no marker line for.
3. When the command stops, it never blames a block that only the writer touched.

RANDOM_EDITS sets the number of rounds, and RANDOM_SEED sets the first seed.
"""
import contextlib
import io
import json
import os
import random
import re

from test_safety import call, doc, image, para, text
from test_threeway import Post

from substack_cli.errors import CLIError

ROUNDS = int(os.environ.get("RANDOM_EDITS", "1000"))
SEED = int(os.environ.get("RANDOM_SEED", "0"))
MARKER = "<!-- substack node not representable in markdown: "
FIELDS = ("draft_title", "cover_image", "search_engine_title")


class Round:
    def __init__(self, seed):
        self.dice, self.count = random.Random(seed), 0
        self.checks = []                # (what, test on the text of the final document)
        self.theirs, self.mine = set(), set()       # ids of the blocks each side touched
        self.lossy, self.unmarked, self.moved = set(), False, False

    def word(self):
        self.count += 1
        return f"w{self.count}x"

    def block(self):
        """(id, node). Text blocks start with their id, and other blocks hold it."""
        self.count += 1
        name, dice = f"id{self.count}x", self.dice
        kind = dice.choice(["plain"] * 5 + ["marks", "link", "list", "heading", "image", "video",
                                            "button", "struck", "quote", "pullquote", "same",
                                            "nested", "loose"])
        said = f"{name} {self.word()} {self.word()} {self.word()} {self.word()}."
        if kind == "same":              # the same words in every post, after the id
            return name, para(f"{name} thank you for reading this letter.")
        if kind == "marks":
            return name, para(f"{name} {self.word()} ", text(self.word(), "strong"),
                              f" {self.word()} ", text(self.word(), "em"), " end.")
        if kind == "link":
            return name, para(f"{name} {self.word()} ", {"type": "text", "text": self.word(),
                              "marks": [{"type": "link", "attrs": {
                                  "href": f"https://{self.word()}.dev"}}]}, " end here.")
        if kind == "struck":
            self.lossy.add(name)
            return name, para(f"{name} {self.word()} {self.word()} ",
                              text(self.word(), "strikethrough"), " end here.")
        if kind == "list":
            return name, {"type": dice.choice(["bullet_list", "ordered_list"]), "content": [
                {"type": "list_item", "content": [para(line)]}
                for line in (said, f"{self.word()} {self.word()}", self.word())]}
        if kind == "nested":
            self.lossy.add(name)
            return name, {"type": "bullet_list", "content": [
                {"type": "list_item", "content": [para(said)]},
                {"type": "list_item", "content": [para(self.word()), {
                    "type": dice.choice(["bullet_list", "ordered_list"]), "content": [
                        {"type": "list_item", "content": [para(self.word())]}]}]}]}
        if kind == "loose":             # one item with two paragraphs
            self.lossy.add(name)
            return name, {"type": "bullet_list", "content": [
                {"type": "list_item", "content": [para(said), para(f"{self.word()} more.")]}]}
        if kind == "heading":
            return name, {"type": "heading", "attrs": {"level": dice.choice([2, 3])},
                          "content": [text(said)]}
        if kind == "quote":
            return name, {"type": "blockquote", "content": [para(said)]}
        if kind == "pullquote":
            self.lossy.add(name)
            return name, {"type": "pullquote", "content": [para(said)]}
        if kind == "image":
            return name, image(f"https://cdn/{name}.png")
        if kind == "video":
            return name, {"type": "video", "attrs": {"id": name}}
        if kind == "button":
            return name, {"type": "button", "attrs": {"url": f"https://{name}", "text": "Go"}}
        return name, para(said)

    # ---------------- edits on Substack ----------------

    def edit_theirs(self, nodes, quiet):
        """`quiet` edits only blocks that the file marks, so the command can go on."""
        dice, at = self.dice, self.dice.randrange(len(nodes))
        spots = [i for i, (_, node) in enumerate(nodes) if node["type"] in ("video", "button")]
        if quiet and spots:
            at = dice.choice(spots)
        name, node = nodes[at]
        if name == "paywall" or name in self.theirs:
            return
        action = dice.choice(["insert", "delete", "word", "swap", "move", "mark"])
        if quiet and spots:
            action = dice.choice(["swap", "swap", "delete"])
        raw = json.dumps(node)
        # The markers cannot follow a change to an editor block in every case.
        self.unmarked |= node["type"] in ("video", "button")
        if action == "insert":
            new, made = self.block()
            nodes.insert(at, (new, made))
            self.unmarked |= made["type"] in ("video", "button")     # the file has no line for it
            self.theirs.add(new)
            self.checks.append((f"inserted {new}", lambda out: new in out))
            return
        if action == "delete" and len(nodes) > 3:
            nodes.pop(at)
            self.checks.append((f"deleted {name}", lambda out: name not in out))
        elif action == "word" and re.search(r"w\d+x", raw):
            old, new = dice.choice(re.findall(r"w\d+x", raw)), self.word()
            nodes[at] = (name, json.loads(raw.replace(old, new)))
            self.checks.append((f"{old} -> {new}", lambda out: new in out and old not in out))
        elif action == "swap" and node["type"] in ("video", "button", "captionedImage"):
            new = self.word()
            nodes[at] = (name, json.loads(raw.replace(name, f"{name}-{new}")))
            self.checks.append((f"swapped {name}", lambda out: f"{name}-{new}" in out))
        elif action == "mark" and '"marks"' not in raw and node["type"] == "paragraph":
            node = json.loads(raw)
            node["content"].append(text(" " + self.word(), "underline"))
            nodes[at] = (name, node)
            self.checks.append((f"underlined in {name}", lambda out: '"underline"' in out))
        elif action == "move" and not self.moved:
            to = dice.randrange(len(nodes))
            if abs(to - at) < 2 or any(n == "paywall" for n, _ in nodes):
                return
            nodes.insert(to, nodes.pop(at))
            self.moved = True
            before = [other for other, _ in nodes[:nodes.index((name, node))]]
            after = [other for other, _ in nodes[nodes.index((name, node)) + 1:]]

            def in_place(out):
                if name not in out:
                    return name in self.mine        # the writer deleted it
                return all(out.index(other) < out.index(name) for other in before
                           if other in out and other not in self.mine | self.theirs) \
                    and all(out.index(other) > out.index(name) for other in after
                            if other in out and other not in self.mine | self.theirs)
            self.checks.append((f"moved {name}", in_place))
        else:
            return
        self.theirs.add(name)

    # ---------------- edits in the file ----------------

    def edit_mine(self, parts, names):
        """`parts` are the paragraphs of the Markdown file."""
        dice, at = self.dice, self.dice.randrange(len(parts))
        part, name = parts[at], names(parts[at])
        action = dice.choice(["insert", "delete", "word", "move", "add"])
        if action == "insert":
            parts.insert(at, f"mine{self.count}x {self.word()}")
            return
        if part.startswith(MARKER):
            if action == "delete" and "paywall" not in part and dice.random() < 0.3:
                parts.pop(at)
                self.unmarked = True
            return
        if action == "delete" and len(parts) > 3:
            parts.pop(at)
        elif action == "word" and re.search(r"w\d+x", part):
            old = dice.choice(re.findall(r"w\d+x", part))
            parts[at] = part.replace(old, self.word())
        elif action == "move":
            parts.insert(dice.randrange(len(parts)), parts.pop(at))
        elif action == "add" and not part.startswith("!"):
            parts[at] = part + f" {self.word()}"
        else:
            return
        if name:
            self.mine.add(name)


def ids(value):
    return re.findall(r"(?:id|mine)\d+x", value)


def behind(body):
    kinds = [node["type"] for node in body["content"]]
    return ids(json.dumps(body["content"][kinds.index("paywall"):])) if "paywall" in kinds else []


def crosses(source, paid):
    """Whether a paid block stands above the paywall line of the file."""
    head = source.split(MARKER + "paywall", 1)[0]
    return any(name in head for name in paid)


def play(seed, folder):
    one = Round(seed)
    dice = one.dice
    nodes = [one.block() for _ in range(dice.randint(3, 9))]
    if dice.random() < 0.3:
        nodes.insert(dice.randrange(len(nodes)), ("paywall", {"type": "paywall"}))
    published = dice.random() < 0.7
    body = doc(*[node for _, node in nodes])
    fields = {"cover_image": "https://cdn/cover1.png", "search_engine_title": "Search one"}
    client = Post(body, **fields) if published \
        else Post(staging=body, published=False, **fields)
    call(client, "pull", 555, "-o", folder, "--no-images", "--force")
    path, later = folder / "live-post.md", []

    for turn in range(dice.randint(1, 3)):
        one.checks, one.theirs, one.mine = [], set(), set()
        one.moved = False
        command = "update" if published and dice.random() < 0.6 else "push"
        if command == "update":
            one.checks += later

        now = client.live if command == "update" else client.staging
        nodes = [("paywall" if node["type"] == "paywall" else (ids(json.dumps(node)) or ["new"])[0],
                  node) for node in now["content"]]
        touched = dice.random() < 0.6
        if touched and client.staging == now:
            quiet = dice.random() < 0.5
            for _ in range(dice.randint(1, 3)):
                one.edit_theirs(nodes, quiet)
            now = doc(*[node for _, node in nodes])
            client.edit(staging=now, **({"live": now} if published else {}))
            if dice.random() < 0.2:
                field, value = dice.choice(FIELDS), f"https://{one.word()}"
                client.edit(**{field: value})
                if field == "draft_title" and published:
                    client.edit(title=value)
                check = (field, lambda out, f=field, v=value: client.record[f] == v)
                if field == "draft_title" or command == "update" or not published:
                    one.checks.append(check)
                else:                   # `push` never sends it, so the next update meets it
                    later.append(check)

        head, rest = path.read_text(encoding="utf-8").split("\n---\n", 1)
        parts = rest.strip().split("\n\n")
        for _ in range(dice.randint(0, 3)):
            one.edit_mine(parts, lambda part: (ids(part) or [None])[0])
        source = "\n\n".join(parts)
        path.write_text(head + "\n---\n\n" + source + "\n", encoding="utf-8")

        at = next((i for i, (name, _) in enumerate(nodes) if name == "paywall"), len(nodes))
        paid = [name for name, _ in nodes[at + 1:] if name != "new"]
        # `update` also guards text that only the staging copy puts behind the paywall.
        either = paid + behind(client.staging)
        # What the live page shows to everyone today is no secret, whatever staging says.
        public = json.dumps(client.live["content"]).split('{"type": "paywall"}')[0] \
            if published else ""
        client.writes, story = [], f"seed {seed} turn {turn} {command}"
        try:
            call(client, command, path, *(["--yes"] if command == "update" else []))
        except CLIError as stop:
            said = str(stop)
            assert client.writes == [], story
            if not one.checks:
                assert ("PAID TEXT" in said and (crosses(source, either)
                                                 or re.search("^  (video|button) block", said, re.M))) \
                    or (re.search("does not say where|no longer has the marker", said)
                        and one.unmarked) \
                    or ("the post empty" in said and not re.sub("<!--.*?-->", "", source).strip()
                        and "video" not in source) \
                    or ("more than half" in said and len(one.mine) > 1) \
                    or ("Markdown cannot hold" in said and one.mine & one.lossy), \
                    f"{story}: a false alarm\n{said}\n\n{source}"
            for line in said.splitlines():
                if line.startswith("  ") and "Markdown cannot hold" not in line \
                        and "does not say where" not in line \
                        and "no longer has the marker" not in line and "the new place" not in line \
                        and "PAID TEXT" not in said:
                    blamed = set(ids(line.split("and your file has")[0])) & (one.mine - one.theirs)
                    assert not blamed, f"{story}: blames {blamed}\n{said}"
            return "stopped", bool(one.checks)
        final = client.live if command == "update" else client.staging
        out = json.dumps(final)
        for what, holds in one.checks:
            assert holds(out), f"{story}: lost '{what}' silently\n{source}\n\n{out}"
        if paid:
            kinds = [node["type"] for node in final["content"]]
            free = json.dumps(final["content"][:kinds.index("paywall")])
            assert not [name for name in paid if name in free and name not in public], f"{story}: paid text is free"
    return "wrote", bool(one.checks)


def test_random_edits_lose_nothing_and_raise_no_false_alarm(tmp_path):
    tally = {}
    with contextlib.redirect_stdout(io.StringIO()):
        for seed in range(SEED, SEED + ROUNDS):
            result = play(seed, tmp_path)
            tally[result] = tally.get(result, 0) + 1
    print(f"\n{ROUNDS} rounds: {tally}")
    # Each outcome has to happen often, or the rounds prove little.
    assert tally[("wrote", False)] > ROUNDS * 0.2, tally
    assert tally[("wrote", True)] > ROUNDS * 0.03, tally
    assert tally[("stopped", True)] > ROUNDS * 0.1, tally
