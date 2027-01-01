# Command Reference

`push` makes a draft, `audit` checks a file against the live post, and `update` changes the
live post. Those three do most of the work. Add `--help` to any command to see its flags.

A command exits with `0` when it works and with `1` when it fails, so you can chain commands
in a script.

## Only Four Commands Ask for `--yes`

`publish`, `update`, `unpublish` and `cover` stop until you add `--yes`. Six others act the moment
you press Enter.

| Command | Changes at once |
|---|---|
| `note` | Posts a Note that everyone can see. |
| `note-delete` | Deletes a Note for good. |
| `schedule` | Sets a release that also emails subscribers, unless you add `--no-email`. |
| `unschedule` | Cancels a release. |
| `set --slug` | Moves the address of a live post. The old address stops working. |
| `delete` | Deletes a draft for good. It refuses a published post. |

`push` also runs at once, and it only writes a draft. Try `note` and `cover` with `--dry-run`
first.

## Three Flags Work With Every Command

Put these before the command name, as in `substack -v push post.md`.

| Flag | Meaning |
|---|---|
| `--version` | Prints the version, then the author. |
| `--config PATH` | Uses this settings file. |
| `-v`, `--verbose` | Prints every request to Substack as it happens. |

## `init` Saves Your Login

```bash
substack init [--url URL] [--token COOKIE] [--hub-token [COOKIE]] [--local]
```

Saves your login. It asks for the address of your publication and the `connect.sid` cookie,
then checks both with Substack. On Mac and Linux, only your user account can read the file.

- `--url` and `--token` skip the questions, for a setup with nobody at the keyboard.
- `--hub-token` also asks for the `substack.sid` cookie, which scheduling needs.
- `--local` saves to `./.substack.json`, for one project only.

## `agent` Writes the Rules for Your AI Agent

```bash
substack agent [install|print] [--target claude|cursor|agents|codex] [--dir PATH] [--global] [--force]
```

Writes the rules file that your coding agent reads. Without `--target`, the tool picks the
agent that your project already uses.

| Target | File |
|---|---|
| `claude` | `.claude/skills/substack-cli/SKILL.md` |
| `cursor` | `.cursor/rules/substack-cli.mdc` |
| `agents`, `codex` | `AGENTS.md` |

Your own rules in `AGENTS.md` stay, because the tool adds a marked block and replaces only
that block next time. An edited skill file also stays until you pass `--force`.

`--global` installs for every project, with `claude` and `cursor` only. `print` shows the rules
and writes nothing. The [agent guide](agents.md) has the details.

## `doctor` Checks Your Setup

```bash
substack doctor
```

Shows which settings file is in use, which publication it points at, and whether each cookie
works. It also counts your posts and checks for Pillow, which draws tables. Run it first when
something goes wrong.

## `list` Shows Drafts or Live Posts

```bash
substack list [--published] [--limit N] [--json]
```

Lists drafts, newest first. `--published` lists live posts. You get 25 unless you set
`--limit`, which can go past Substack's own limit of 50 a page.

## `get` Shows One Post

```bash
substack get <id|slug> [--json]
```

Shows the title, slug, state, date, audience and word count of one post, plus any planned
release. `--json` prints everything Substack stores about the post.

## `templates` Lists Your Saved Templates

```bash
substack templates
```

Lists your saved post templates with their ids. Make a template in the Substack editor: start a
new post, open the `...` menu, and save it as a template.

## `render` Tests a File Offline

```bash
substack render <file> [-o out.json]
```

Converts a file on your computer. It needs neither a login nor a network, so it is the safe way
to test. The result is JSON, the format that Substack stores.

Warnings go to stderr, so the JSON stays valid. They name missing images, HTML, tables that
failed, and [Markdown that shows as typed](markdown.md#not-supported). A warning does not
change the exit code.

## `push` Makes or Updates a Draft

```bash
substack push <file> [--template NAME] [--no-template] [--no-images]
```

Makes a draft from a file. When the file already has an `id`, it updates that draft.

1. It stops if the file has no valid `slug`.
2. It converts the text, uploads each local image and draws each table as a picture.
3. It uploads the cover and adds your saved template, if you use one.
4. It saves the draft and writes the draft's `id` into your file.
5. It reads the slug back and corrects it if Substack changed it.

**`push` never changes a live post.** Substack keeps two copies of a published post, one for
readers and one for the editor. `push` writes the editor's copy, so readers see the old page. Use
`update` to change what they see.

A pulled file can hold `<!-- substack node ... -->` lines. `push` finds those blocks on Substack
and puts them back. It warns about each block it cannot find.

## `update` Rewrites a Live Post

```bash
substack update <file> --yes [--template NAME] [--no-template] [--no-images] [--no-preserve]
```

Rebuilds a live post from your file. No email goes out, and the address and date stay the same.
Run [`audit`](#audit-finds-losses-before-an-update) first, because Substack has no undo.

Without `--yes`, the command lists what it would keep and what it would destroy, then stops.

Videos, embeds, callouts and pull quotes have no Markdown form, so `update` copies them from the
live post. Each block goes where its `<!-- substack node ... -->` line stands in your file. With no
such line, it follows the same paragraph as before. `--no-preserve` drops these blocks.

An image that is only on the live page gets no such help. `update` deletes it, and `audit` tells
you before that happens.

## `audit` Finds Losses Before an Update

```bash
substack audit <file> [--json] [--template NAME] [--no-template]
```

Compares your file with the live post, and exits with `1` when an update would lose something.
Use it as a gate:

```bash
substack audit post.md && substack update post.md --yes
```

| It checks | It fails when |
|---|---|
| Videos, embeds and other editor blocks | The update cannot keep one. |
| The number of images | The live post has more than your file. Template pictures and the cover do not count. |
| `<!-- substack node ... -->` lines | A line has no matching block on the live page. |
| The conversion | An image is missing, or a line of HTML would be dropped. |

It also compares the number of headings, quotes, lists and captions. A difference there is only
a warning, because you may have edited the text on purpose. The audit does not compare words.

`--json` gives a script the same answer. Read the `clean` field, which matches the exit code.

```json
{
  "post_id": 209491778,
  "clean": false,
  "problems": ["images"],
  "images": {"local": 5, "live": 13, "live_only": 8},
  "preserved": {"twitter2": 3, "youtube2": 1},
  "destroyed": {},
  "structure_shortfall": {},
  "unmatched_markers": {},
  "warnings": [],
  "notices": []
}
```

`notices` lists text that will read wrong, such as `~~` marks. A notice does not fail the audit.

## `cover` Swaps the Main Picture

```bash
substack cover <id|slug> --image PATH_OR_URL --yes [--dry-run] [--insert-hero] [--banner SUBSTRING]
```

Swaps the main picture of a post and leaves the words alone. It works on posts that have no
Markdown file.

It changes the thumbnail, and the main picture at the top of the post when it finds one. A
picture that sits after text belongs to the article, so the command leaves it alone and changes
only the thumbnail.

- `--dry-run` names the picture it would replace, then stops.
- `--insert-hero` adds the new picture at the top when the post has none there.
- `--banner` skips a template banner that looks like the main picture.

## `pull` Saves Live Posts as Markdown

```bash
substack pull <id|slug>... [-o DIR] [--force] [--no-images] [--skip-leading-images N]
substack pull --published [-o DIR] [--limit N]
```

Saves live posts as Markdown. Each post becomes `<slug>.md`, with its images in a `<slug>/`
folder beside it. You can edit the file and send it back.

A video or an embed becomes a `<!-- substack node ... -->` line. Keep that line, because `update`
and `push` use it to put the block back. Readers never see it.

- `--force` replaces files you already have. Without it, they stay as they are.
- `--skip-leading-images N` leaves out the first N pictures, such as a template banner that a push
  would add again.

## `publish` Sends a Draft to Readers Now

```bash
substack publish <id|slug> --yes [--no-email]
```

Puts a draft on the web now and emails your subscribers. `--no-email` puts it on the web only.
For a later time, use `schedule`.

## `unpublish` Takes a Live Post Down

```bash
substack unpublish <id|slug> --yes
```

Turns a live post back into a draft. The text stays safe. The address stops working at once, and
the post leaves your archive.

## `schedule` Publishes at a Set Time

```bash
substack schedule <id|slug> --at "2027-01-09 09:00" [--no-email] [--audience everyone|only_paid|only_founding]
```

Publishes a draft at a set time. Substack holds the schedule, so your computer can be off. It
emails subscribers unless you add `--no-email`, and it does not ask first.

`--at` takes your local time, such as `2027-01-09 09:00`. A date alone means 9:00 in the morning. The
command prints the UTC time that it sent. It needs the
[second cookie](authentication.md), `substack.sid`.

## `unschedule` Cancels a Release

```bash
substack unschedule <id|slug>
```

Cancels a planned release at once and prints the time it was set for.

## `set` Changes a Title or Address

```bash
substack set <id|slug> [--title T] [--subtitle S] [--slug new-slug]
```

Changes a title, subtitle or slug and leaves the text alone.

A new slug moves a live post at once. The old address then fails, and Substack adds no redirect.
A new title or subtitle on a live post waits in the editor's copy until the next `update`.

## `delete` Removes a Draft for Good

```bash
substack delete <id|slug>
```

Deletes a draft at once, with no undo. It refuses a published post, so run `unpublish` first when
you mean it.

## `note` Posts a Note at Once

```bash
substack note "text"
substack note --file note.md [--image path-or-url] [--dry-run]
```

Posts a Note at once. `--dry-run` prints the text and stops.

Repeat `--image` to add several pictures. Notes from this tool cannot hold a video, and the
command stops if you try.

The tool cannot schedule a Note. Substack's own web and phone apps
[can](https://on.substack.com/p/new-on-substack-post-templates-notes), so use those.

## `note-delete` Removes a Note

```bash
substack note-delete <id>
```

Deletes one of your Notes at once. It first checks that the Note exists, so you get a clear
message when it is already gone.

## `sitemap` Lists Every Live Post

```bash
substack sitemap [-o sitemap.md] [--json]
```

Writes a table of every live post with its title and address. Use it as a link list, or to check
that a post went live.
