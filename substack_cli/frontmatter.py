"""YAML frontmatter, read and patched without a YAML dependency.

Only scalar `key: value` pairs are read, which is all a post needs. Anything
nested is ignored rather than guessed at. A folded value (`title: >` with the text on the
indented lines under it) is read as one line. Writing is deliberately a surgical
line patch, so comments, ordering, and every field this tool does not care
about survive untouched.

A comment ends a value the way YAML ends it: a # with a space in front of it. Put the value
in quotes to keep the #.
"""
import re

FIELD = re.compile(r"^([A-Za-z_][\w-]*)\s*:\s*(.*)$")
ANY_ID = re.compile(r"""^\s*["']?id["']?\s*:\s*\S""", re.I)
DELIM = re.compile(r"^---\s*$")
FOLDED = re.compile(r"^[>|][+-]?$")
BOM = "\ufeff"                         # some Windows editors put this before the first ---
COMMENT = re.compile(r"(?:^|\s)#.*$")
QUOTED = re.compile(r"""(?:"((?:[^"\\]|\\.)*)"|'((?:[^']|'')*)')\s*(?:\s#.*)?$""")


class Fields(dict):
    """The values, plus `cut`: the whole line of each value that a comment ended."""

    def __init__(self):
        super().__init__()
        self.cut = {}


def split(text):
    """(fields, body). No frontmatter means an empty dict and the whole text."""
    text = text[1:] if text.startswith(BOM) else text
    lines = text.splitlines()
    if not lines or not DELIM.match(lines[0]):
        return Fields(), text
    for index in range(1, len(lines)):
        if DELIM.match(lines[index]):
            fields = Fields()
            for number in range(1, index):
                match = FIELD.match(lines[number])
                if not match:
                    continue
                value = _clean(match.group(2))
                if FOLDED.match(match.group(2).strip()):
                    folded = []
                    for line in lines[number + 1:index]:
                        if line.strip() and not line.startswith((" ", "\t")):
                            break
                        folded.append(line.strip())
                    value = " ".join(line for line in folded if line)
                    fields.cut.pop(match.group(1), None)
                elif COMMENT.search(match.group(2).strip()) and not QUOTED.match(match.group(2)):
                    fields.cut[match.group(1)] = match.group(2).strip()
                fields[match.group(1)] = value
            body = "\n".join(lines[index + 1:])
            return fields, body.lstrip("\n")
    return Fields(), text


def _clean(value):
    value = value.strip()
    quoted = QUOTED.match(value)
    if quoted:
        double, single = quoted.groups()
        value = re.sub(r'\\(["\\])', r"\1", double) if double is not None \
            else single.replace("''", "'")
        return value.strip()
    value = COMMENT.sub("", value).strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        value = value[1:-1]
    return value.strip()


def get(fields, *names, default=""):
    """First non-empty value among `names`, case-insensitively."""
    lowered = {key.lower(): value for key, value in fields.items()}
    for name in names:
        value = lowered.get(name.lower())
        if value not in (None, ""):
            return value
    return default


def unreadable_id(text):
    """Why the `id` of a file cannot be trusted, or None.

    A file whose id gets lost would make a second post, so every doubt stops the command.
    """
    lines = text.lstrip(BOM).splitlines()
    if not lines or not DELIM.match(lines[0]):
        return None
    end = next((at for at in range(1, len(lines)) if DELIM.match(lines[at])), None)
    if end is None:
        return "the front matter has no closing --- line, so its `id` cannot be read" \
            if any(ANY_ID.match(line) for line in lines[1:]) else None
    value = str(get(split(text)[0], "id"))
    if value:
        return None if value.isascii() and value.isdigit() and int(value) > 0 \
            else f"`id: {value}` is no post number. Write the number alone"
    parent = ""
    for line in lines[1:end]:
        if FIELD.match(line):
            parent = "" if FIELD.match(line).group(2).strip() else line
        elif ANY_ID.match(line) and not (parent and line[0] in " \t"):
            return f"the line `{line.strip()}` cannot be read. Write it as `id: 12345`, with " \
                   f"no space in front"
    return None


def set_field(text, key, value):
    """Return `text` with `key: value` set inside the frontmatter block.

    Creates the block if the file has none. Replaces the key in place if it is
    already there, so nothing else in the file moves.
    """
    if text.startswith(BOM):
        return BOM + set_field(text[1:], key, value)
    lines = text.splitlines()
    line = f"{key}: {value}"
    if not lines or not DELIM.match(lines[0]):
        return "---\n" + line + "\n---\n\n" + text.lstrip("\n")
    for index in range(1, len(lines)):
        if DELIM.match(lines[index]):
            for inner in range(1, index):
                match = FIELD.match(lines[inner])
                if match and match.group(1).lower() == key.lower():
                    lines[inner] = line
                    break
            else:
                lines.insert(index, line)
            return "\n".join(lines) + ("\n" if text.endswith("\n") else "")
    return text


def remove_field(text, key):
    """Drop `key` from the frontmatter block. Returns the text unchanged if absent."""
    if text.startswith(BOM):
        return BOM + remove_field(text[1:], key)
    lines = text.splitlines()
    if not lines or not DELIM.match(lines[0]):
        return text
    for index in range(1, len(lines)):
        if DELIM.match(lines[index]):
            kept = []
            for inner, line in enumerate(lines):
                match = FIELD.match(line) if 0 < inner < index else None
                if match and match.group(1).lower() == key.lower():
                    continue
                kept.append(line)
            return "\n".join(kept) + ("\n" if text.endswith("\n") else "")
    return text


def dump(fields):
    """Serialise a dict back to a frontmatter block, quoting where it matters."""
    out = ["---"]
    for key, value in fields.items():
        text = "" if value is None else str(value)
        needs_quotes = text and (text[0] in "#&*!%@>|\"'[{]},`" or text[:2] in ("- ", "? ", "-", "?")
                                 or ": " in text or text.endswith(":") or text.strip() != text
                                 or COMMENT.search(text))
        if needs_quotes:
            text = '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'
        out.append(f"{key}: {text}")
    out.append("---")
    return "\n".join(out) + "\n"
