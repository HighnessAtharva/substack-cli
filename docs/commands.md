# Command Reference

`push` makes a draft, `audit` checks a file against the live post, and `update` changes the
live post. Add `--help` to any command to see its flags.

A command exits with `0` when it works and with `1` when it fails, so you can chain commands
in a script.

## The Effects of All 21 Commands

`publish`, `update`, `unpublish` and `cover` stop until you add `--yes`. So does `set --slug` on a
live or emailed post. `push`, `update`, `cover` and `unpublish` also stop when they would undo work done on
Substack, until you add `--accept-losses`.

`note`, `note-delete`, `schedule`, `unschedule` and `delete` act the moment you press Enter. `push`, and `set`
without a new live address, also run without a question. Those two stop only when they find a problem.

| Command | Writes | Changes a live page | Can lose content | Reaches readers | Asks for |
|---|---|---|---|---|---|
| `init` | The config file on this computer, with your login cookie | No | No | No | Nothing |
| `doctor` | Nothing on Substack. It can save two account numbers in the config file | No | No | No | Nothing |
| `list` | Nothing | No | No | No | Nothing |
| `get` | Nothing | No | No | No | Nothing |
| `templates` | Nothing | No | No | No | Nothing |
| `render` | Nothing, or the file you name with --out | No | It replaces the --out file. It refuses to replace its own source | No | Nothing |
| `push` | A draft, or the staging copy of a live post. It adds `id` to your file | No | The staging copy. It stops when that would undo a change made on Substack | No. A scheduled draft goes out with the new text | --accept-losses to undo work on Substack, --make-free to unlock paid text |
| `update` | The staging copy and the live page | Yes. It replaces the title, the subtitle, the body, and a cover or search field that your file sets | What you removed from your file, and it lists that. It stops when it would undo a change made on Substack, or remove more than half of the post | No email. Readers of the page see the new text | --yes, --accept-losses to undo work on Substack, --make-free to unlock paid text |
| `audit` | Nothing | No | No | No | Nothing |
| `cover` | The cover, and the first image in the body | Yes. It changes the image and sends the live text back as it was | Staging edits that nobody published. It stops and lists them | No email. Readers of the page see the new image | --yes, and --accept-losses for staging edits |
| `agent` | A rules file for your coding agent | No | Only with --force, which replaces a rules file you edited | No | --force to replace a rules file you edited |
| `pull` | Markdown files, images and a private copy of each post on this computer | No | Only with --force, which replaces a Markdown file. It names what Markdown cannot hold | No | --force to replace a file |
| `set` | The draft title, the draft subtitle or the slug | Only --slug, which moves the live address at once | The old title or subtitle of the draft copy | No | --yes for a new slug on a live or emailed post |
| `delete` | Deletes a draft | No. It refuses a live post | The whole draft, at once, with no undo | No | Nothing |
| `publish` | The live page | Yes. It makes a draft public | No | Yes. It emails subscribers unless you add --no-email. It never emails the same post twice by itself | --yes, and --resend-email for a second email |
| `unpublish` | The status of the post | Yes. The address returns 404 | Live words that the staging copy lacks. It stops and lists them | No | --yes, and --accept-losses for live words |
| `schedule` | A release time on Substack | Yes, at the time you set. It refuses a live post and a past time | No | Yes, at the time you set. It asks Substack to email the audience of the draft, unless you add --no-email. It refuses to email the same post twice | --resend-email for a second email. Otherwise it acts at once |
| `unschedule` | Removes the release time | No | The release time | No | Nothing |
| `note` | A public Note | Yes. The Note is public at once | No | Yes. The Note goes to the feed at once | Nothing |
| `note-delete` | Deletes a Note | Yes. The Note disappears | The Note, at once, with no undo | No | Nothing |
| `sitemap` | Nothing, or the file you name with --out | No | It replaces the --out file | No | Nothing |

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

Warnings go to stderr, so the JSON stays valid. They name missing images, a missing cover, HTML,
tables that failed, and [Markdown that shows as typed](markdown.md#not-supported). A warning does
not change the exit code.

## `push` Makes or Updates a Draft

```bash
substack push <file> [--template NAME] [--no-template] [--no-images] [--no-preserve]
              [--drop-block KIND] [--accept-losses] [--make-free TEXT] [--allow-block KIND]
```

Makes a draft from a file. When the file already has an `id`, it updates that draft.

1. It stops if the file has no valid `slug`, or if a live or emailed post has a different one. For a new
   draft, it also stops when it cannot write to your file.
2. It converts the text, uploads each new image and draws each table as a picture.
3. It puts back the videos and buttons that your file marks.
4. It reads the post on Substack again, and stops when the write would undo a change made there.
5. It saves the draft, writes its `id` into your file and corrects a slug that Substack changed.

**Readers see no change after a `push` to a live post.** Substack keeps two copies of a published post, one
for readers and one for the editor. `push` writes the editor's copy. It leaves out the cover and the search
fields, because Substack keeps no second copy of those. Use `update` to change what readers see.

A scheduled draft goes out with the text you pushed last. `push` prints the planned time, or says that it
cannot check without the `substack.sid` cookie.

### `push` and `update` Compare Three Versions

| Version | Where it comes from |
|---|---|
| The last text you and Substack shared | A private copy on this computer, saved by `pull`, `push` and `update` |
| The post now | Substack, read again right before the write |
| The new text | Your file, converted exactly as the command would send it |

Your own changes raise no alarm, and the command lists what you took out. A change that somebody made on Substack does, when your file would undo
it. The command then names the words, image, link, video or setting, and stops. Copy the change into your
file, or add `--accept-losses` to replace it.

The first write from an old file, or from a second computer, has no saved copy. The command then stops on
every difference. Run `substack pull` into a new folder to save a copy, or read the list and accept it.

### An Empty File Never Blanks a Post

Both commands stop when your file holds no text, no `title`, or an `id` that they cannot read. Fix the file,
because `--accept-losses` does not pass these stops. They also stop when less than half of the post would
stay. `--accept-losses` passes that one.

### The Private Copy Holds Your Full Text

Each copy is one JSON file in `~/.local/state/substack-cli/bases`, or in `%LOCALAPPDATA%` on Windows. It
holds the whole post, paid text and drafts included. Only your user account can read it on Mac and Linux.
Set `SUBSTACK_STATE_DIR` to move the folder. The tool saves nothing inside a git repository and warns you.
You can delete the folder at any time, and the next write then compares more strictly.

The picture of each table stays in `~/.cache/substack-cli/tables`, because the next push reuses it. A table
from behind the paywall is there too, so only your user account can read that folder.

### Paid Text Stays Paid Until You Name It

**Paid text in new words can pass this check.** Read the free part before you push.

Both commands stop when the same text would move in front of the paywall. `--accept-losses` does not
change that. The message gives a `--make-free` name for each piece, and one name frees one piece:

```bash
substack update post.md --yes --make-free "The three numbers"
```

The check covers text, links, pictures and videos. It also reads the title, the subtitle, the search fields
and the cover, because everybody sees those. It looks for a complete paid sentence, however short, for five
paid words in a row, and for a paragraph that reads almost the same. A sentence that was free before passes.
A short paid heading can pass too, and so can a phrase of one or two everyday words.

A local picture is compared by its content with each paid picture, so a renamed copy stops too. The tool
reads those pictures from Substack first, and stops when it cannot read one. A cropped or redrawn copy can
pass.

### A Paywall Line Needs a Paywall on Substack

A line in your file cannot make a paywall. `push` and `update` stop when the file has a paywall line and
Substack has no paywall for it, because everyone could read the text under it. No flag passes this stop.

In Substack's editor, put the cursor where the free part ends, open **More** in the toolbar and choose **Paywall**. Then run `substack pull` and write
the paid text under the paywall line of that file. Keep the line alone between two empty lines.

### A Video Needs Its Line in the File

A pulled file holds a `<!-- substack node ... -->` line for each video, button, poll or paywall. Both
commands put the block back where that line stands. When you delete the line, they stop and ask what you
want. Name the block to take it out of the post:

```bash
substack update post.md --yes --drop-block video
```

A post with several videos needs a number, such as `--drop-block video:2`, and the message lists them.
`--no-preserve` drops every such block except the paywall. The paywall leaves only with
`--drop-block paywall`, and then `--make-free` has to name each piece of paid text.

A line for any other block that Substack does not have stops both commands too. Delete the line, or add the
`--drop-block` flag that the message prints.

An unknown kind of block also stops the command. `--allow-block KIND` accepts it.

## `update` Rewrites a Live Post

```bash
substack update <file> --yes [--template NAME] [--no-template] [--no-images] [--no-preserve]
                [--drop-block KIND] [--accept-losses] [--make-free TEXT] [--allow-block KIND]
```

Rebuilds a live post from your file. No email goes out, and the address and date stay the same.

Without `--yes`, the command lists what it would keep and what it would undo, then stops. With `--yes`, it
writes only when nothing on Substack would be undone. `--accept-losses` goes on anyway, and Substack has
no undo.

It reads the post again right before it writes. It stops when somebody edited the post or took it down
meanwhile. A few milliseconds stay open between that read and the write, because Substack's API offers no
way to lock a post. Avoid an update while somebody types in the editor.

A different slug stops the command, because it would move the live address. Use
[`set`](#set-changes-a-title-or-address) to move it on purpose. A different `audience` also stops it, so
change who can read a post in the Substack editor.

## `audit` Finds Losses Before an Update

```bash
substack audit <file> [--json] [--template NAME] [--no-template] [--allow-block KIND]
```

Compares your file with the live post and writes nothing. It exits with `1` when `update` would stop on the
comparison. It also exits with `1` on a conversion warning, such as an HTML line that is left out. `update`
prints that warning and goes on. Your own edits do not fail an audit.

`update` runs the same comparison again before it writes, so an audit is a preview and never a requirement.

| It checks | It fails when |
|---|---|
| The address | Your slug differs from the live one. |
| The paywall | Paid text, a paid link or a paid picture would become free. |
| The size | Your file is empty, or less than half of the post would stay. |
| The live page and the staging copy | An update would undo a change made on Substack. |
| Cover, search fields and audience | Your file would replace a value that somebody changed. |
| Videos, buttons and other editor blocks | Your file does not say where one goes, or marks one that Substack lacks. |
| Formatting | You edited a block that Markdown cannot hold in full. |
| The conversion | An image is missing, or a line of HTML would be dropped. |

`--json` gives a script the same answer. Read the `clean` field, which matches the exit code.

```json
{
  "file": "post.md",
  "post_id": 209491778,
  "clean": false,
  "problems": ["live"],
  "base": "2026-12-20T09:14:02Z",
  "blockers": [],
  "paid_to_free": [],
  "losses": ["image https://substackcdn.com/photo.png"],
  "staging_losses": [],
  "images": {"local": 1, "live": 2, "live_only": 1},
  "removed": [],
  "preserved": {"youtube2": 1},
  "destroyed": {},
  "unmatched_markers": {},
  "warnings": [],
  "notices": []
}
```

`removed` lists what you took out yourself. It never fails the audit. `base` is the time of the saved copy, or `null` when this computer has none. `notices` lists text that will
read wrong, such as `~~` marks. A notice does not fail the audit.

## `cover` Swaps the Main Picture

```bash
substack cover <id|slug> --image PATH_OR_URL --yes [--dry-run] [--insert-hero] [--banner SUBSTRING] [--accept-losses]
```

Swaps the main picture of a post. It sends the live text back exactly as it was, so the words on the
page stay the same. It works on posts that have no Markdown file.

The staging copy may hold edits that nobody published. The command then lists them and stops, because
it would replace them. Add `--accept-losses` to go on.

It changes the thumbnail, and the main picture at the top of the post when it finds one. A
picture that sits after text belongs to the article, so the command leaves it alone and changes
only the thumbnail.

- `--dry-run` names the picture it would replace, then stops. It also stops when the new file is missing.
- `--insert-hero` adds the new picture at the top when the post has none there.
- `--banner` skips a template banner that looks like the main picture.

## `pull` Saves Live Posts as Markdown

```bash
substack pull <id|slug>... [-o DIR] [--force] [--no-images] [--skip-leading-images N]
substack pull --published [-o DIR] [--limit N]
```

Saves live posts as Markdown. Each post becomes `<slug>.md`, with its images in a `<slug>/`
folder beside it. You can edit the file and send it back.

A video, an embed, a button or a subscribe box becomes a `<!-- substack node ... -->` line. Keep that
line, because `update` and `push` use it to put the block back. Readers never see it.

The command writes a backslash in front of a mark that Markdown would read, so `__init__` stays `__init__`.
It then converts each block back and compares it with the post. It names each block that does not come back
whole, such as a paragraph with a struck word. Leave those lines alone and Substack keeps the block. Edit
one and the next write stops, so change that block in Substack's editor and pull again.

A picture keeps its size and alt text when you edit its caption, and a pull quote stays a pull quote.

- `--limit` sets how many posts to save. The default is 500, and the command says so when it stops
  before your last post.
- `--force` replaces Markdown files you already have. Without it, they stay as they are. A picture you have
  is never replaced, so a different one with the same name is saved with `-v2`.
- `--skip-leading-images N` leaves out the first N pictures, such as a template banner that a push
  would add again.

## `publish` Sends a Draft to Readers Now

```bash
substack publish <id|slug> --yes [--no-email] [--resend-email]
```

Puts a draft on the web now and emails your subscribers. `--no-email` puts it on the web only.
For a later time, use `schedule`.

A post that already went out by email sends no second one, even after `unpublish`. Add `--resend-email` to
email your subscribers again on purpose. It refuses a post that is already live.

It also stops when a scheduled release waits, because that release could send its own email. Run
`unschedule` first. The check needs the `substack.sid` cookie, and `publish` warns you without it.

When the connection fails during a publish, the tool does not try again. Substack may have sent the email,
so look at the post in the editor before you rerun the command.

## `unpublish` Takes a Live Post Down

```bash
substack unpublish <id|slug> --yes [--accept-losses]
```

Turns a live post back into a draft. The address stops working at once, and the post leaves your
archive.

It stops when a scheduled release waits, because that release would put the post back.

You keep the staging copy. When the live page holds words that this copy lacks, the command lists them
and stops. Save the live text with `pull`, then add `--accept-losses`.

## `schedule` Publishes at a Set Time

```bash
substack schedule <id|slug> --at "2027-01-09 09:00" [--no-email] [--resend-email] [--audience everyone|only_paid|founding]
```

Publishes a draft at a set time. Substack holds the schedule, so your computer can be off. It
emails subscribers unless you add `--no-email`, and it does not ask first.

**The release follows the audience of the draft.** A draft for paid readers opens for paid readers, and the
command asks Substack to email that same group. It prints both groups before it sends. `--audience` changes
nothing. It stops the command when the draft is for other readers than you think. Change the audience in the
Substack editor.

| Audience of the draft | The post opens for | The email group it asks for | With `--no-email` |
|---|---|---|---|
| `everyone` | `everyone` | `everyone` | `null`, which should mean nobody |
| `only_paid` | `only_paid` | `only_paid` | `null` |
| `founding` | `founding` | `founding` | `null` |

Nobody has confirmed what Substack sends for each pair. Look at the release in the Substack editor before
its time comes.

It stops when subscribers already got the post by email, even after `unpublish`. Add `--no-email` to put it
on the web only, or `--resend-email` to email everybody again. It also stops when the post already has a
release. Run `unschedule` first to move the time.

`--at` takes your local time, such as `2027-01-09 09:00`. A date alone means 9:00 in the morning. The
command prints the UTC time that it sent, and refuses a time in the past. It needs the
[second cookie](authentication.md), `substack.sid`.

## `unschedule` Cancels a Release

```bash
substack unschedule <id|slug>
```

Cancels a planned release at once and prints the time it was set for.

## `set` Changes a Title or Address

```bash
substack set <id|slug> [--title T] [--subtitle S] [--slug new-slug] [--yes]
```

Changes a title, subtitle or slug and leaves the text alone. It takes only a slug of lowercase words joined
by single hyphens. It stops when the new title or subtitle repeats paid text.

A new slug moves a live post at once. The old address then fails, and Substack adds no redirect. So the
command stops until you add `--yes`. It also asks for a post that subscribers got by email, because the links
in that email would break. It needs no `--yes` on any other draft.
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

## `sitemap` Lists Your Live Posts

```bash
substack sitemap [-o sitemap.md] [--json]
```

Writes a table of the live posts in your feed and `sitemap.xml`, with their titles and addresses. Use it as a link list, or to check
that a post went live.
