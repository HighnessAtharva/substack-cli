---
name: substack-cli
description: Publish and manage Substack from the terminal on the user's behalf. Push markdown to drafts, rewrite live posts, pull the archive down, schedule releases, and post Notes. Trigger on any Substack request in natural language, including "put this on Substack", "update that post", "publish this", "schedule it for Tuesday", "post a note", "back up my newsletter", "what drafts do I have".
---

# Substack CLI

You can drive the user's Substack account directly. One binary handles every read and
write:

```bash
substack <command>
```

Run `substack --help` for the list and `substack <command> --help` for any command's
flags. Python standard library only, so there is nothing to install at call time.

Check the tool is set up before your first write in a session:

```bash
substack doctor
```

If that prints setup instructions instead of a publication name, the user has no
credentials saved. Tell them to run `substack init` themselves. Never ask them to paste a
cookie into the chat, and never type one into a config file for them.

## Command Map

| The user says | You run |
|---|---|
| "what drafts do I have" | `substack list` |
| "what have I published" | `substack list --published` |
| "show me that post" | `substack get <id-or-slug>` |
| "put this on Substack" | `substack push "<file.md>"` |
| "check my markdown converts" | `substack render "<file.md>"` |
| "fix a typo on the live post" | `substack pull <id> -o ./posts`, edit, `substack audit "<file.md>"`, then `substack update "<file.md>" --yes` |
| "download that post" | `substack pull <id-or-slug> -o ./posts` |
| "back up everything" | `substack pull --published -o ./archive` |
| "rename it" / "change the URL" | `substack set <id> --title "..." --slug "..."` |
| "delete that draft" | `substack delete <id>` |
| "publish it" | `substack publish <id> --yes` (add `--no-email` for web only) |
| "take it down" | `substack unpublish <id> --yes` |
| "schedule it for Tuesday 9am" | `substack schedule <id> --at "2027-01-12 09:00"` |
| "cancel that schedule" | `substack unschedule <id>` |
| "post a note" | `substack note "text"` or `substack note --file "<file.md>"` |
| "delete that note" | `substack note-delete <id>` |
| "list my templates" | `substack templates` |
| "index my live posts" | `substack sitemap -o sitemap.md` |

`publish`, `update`, `unpublish`, `cover`, and `set --slug` on a live post stop for `--yes`.
`note`, `note-delete`, `schedule`, `unschedule` and `delete` act at once, so confirm with the user
before each one. `schedule` also emails subscribers unless you pass `--no-email`. It uses the audience of
the draft and prints the readers and the email group. What Substack sends for each group is unconfirmed, so
ask the user to look at the release in the editor.
It stops for a post that was already emailed or already has a release. After a lost connection, never rerun
`publish` or `schedule` before the user looks at the post, because the email may be out.

Paid text in new words can pass the check. Compare the free part with the paid part yourself, and show the
user any overlap.

Never type a paywall line into a file. Only Substack's editor makes a paywall, and `push` and `update` stop on
a line without one. Ask the user to put the cursor where the free part ends, open More in the
toolbar and choose Paywall. Then pull the post.

An empty file, a missing `title` or an unreadable `id` always stops `push` and `update`. Fix the file. Each run
lists what the user removed, so show that list too.

Every command accepts a slug where it accepts an id, so `substack get my-post-slug` works.

## Rules You Must Not Break

These exist because each one has already cost real content on a live newsletter.

1. **Never run `publish` unless the user asked to publish.** It goes live immediately and
   emails every subscriber unless you pass `--no-email`. Confirm in chat, quote what will
   happen, then pass `--yes`. "Put this on Substack" means `push`, not `publish`.
2. **Never answer a stopped `update` or `push` by yourself.** It stops when the file would undo a
   change made on Substack. Quote the list and wait for a yes. There is no undo.
3. **Never work around a refusal.** `delete` refuses published posts on purpose. If the
   user truly means it, `unpublish <id> --yes` first, and confirm before that too.
4. **Never create a throwaway post on the live publication to test with.** Use
   `substack render "<file>"`, which converts offline and sends nothing.
5. **Never claim a push to a published post went live.** It did not. See below.
6. **Never schedule a Note with this tool.** It posts at once. Substack schedules Notes in
   its own web and phone apps, so send the user there. If they want it scripted, offer an OS
   level scheduled task that runs `substack note --file ...` at the time they want.
7. **Never handle the user's cookies.** Setup is theirs to do with `substack init`.
8. **Never add `--accept-losses`, `--make-free`, `--resend-email`, `--allow-block` or
   `--no-preserve` or `--drop-block` on your own.** `--make-free` shows paid text to everyone, and `--resend-email`
   emails every subscriber a second time. Each one needs a yes from the user to the exact text or
   effect.

## Push Does Not Change a Live Post

A published post has two copies. The live `title`, `subtitle`, and `body` are what readers
see. The `draft_*` fields are staging.

- `push` writes staging only. The public page does not move. It returns success anyway.
- `update` writes staging and then re-publishes with `send: false`, which copies staging
  over live. No email goes out, the post does not jump in the feed, and the URL is
  unchanged.

So use `push` for drafts and `update` for anything already live. Getting this backwards
produces a confident report of a change that no reader can see.

## The Safe Edit Loop for a Live Post

```bash
substack pull <id> -o ./posts --force     # live copy, images and all
# edit ./posts/<slug>.md, and keep every `<!-- substack node ... -->` line
substack audit ./posts/<slug>.md          # exit 1 means: show the list and ask
substack update ./posts/<slug>.md --yes
```

Each `<!-- substack node ... -->` line marks where a video or an embed goes back. Move it to
move the block. It is never published. `--force` replaces the local file, so ask first when
the user may have edits in it.

`audit` compares three versions: the copy saved at the last sync, the post on Substack, and the
file. The user's own edits are fine. It exits 1 when the file would undo a change made on
Substack, or show paid text for free. It also exits 1 on a conversion warning, which `update` only prints.
`update` repeats the comparison right before it writes. On a computer
with no saved copy, every difference counts. Use `--json` when you want to reason about the result rather than
read it:

```bash
substack audit post.md --json
```

```json
{
  "post_id": 209491778,
  "clean": false,
  "problems": ["live"],
  "base": "2026-12-20T09:14:02Z",
  "blockers": [],
  "paid_to_free": [],
  "losses": ["image https://substackcdn.com/photo.png"],
  "staging_losses": [],
  "images": {"local": 1, "live": 2, "live_only": 1},
  "preserved": {"youtube2": 1},
  "warnings": [],
  "notices": []
}
```

When `clean` is false, show the user `blockers`, `paid_to_free`, `losses` and `staging_losses`, then
wait. Tell the user about any `notices`, such as `~~` marks that will show as typed.

## Post Scheduling Needs a Second Cookie

**Posts schedule properly.** `substack schedule <id> --at "2027-01-12 09:00"` sets a real
server-side release that fires whether or not the user's machine is on. It is the same
mechanism the web editor uses.

That one command runs against `substack.com` rather than the publication domain, so it
needs a second cookie the user may not have saved. Run `substack doctor` first. If it says
scheduling is unavailable, stop and tell the user to run this themselves:

```bash
substack init --hub-token
```

Do not try to work around a missing hub token, and do not fall back to publishing now.

**This tool cannot schedule a Note.** Substack does it in its own web and phone apps, since
April 2026.

When the user asks to schedule a Note, say that and point them to Substack first. If they
want it scripted, offer a one-off task in whatever scheduler they already run, which invokes
the CLI at the moment they wanted.

- Claude Code: create a scheduled task (a routine) that fires once at the target time and
  runs `substack note --file "<path>"`. One task per note, a fixed time rather than a
  cron expression, unless they genuinely want a repeating cadence.
- Anywhere else: `cron` on Linux and macOS, or Task Scheduler on Windows, calling the same
  command.

Either way the machine running the schedule has to be awake. Say so, because a Note that
silently never posts is worse than one posted by hand.

## Writing a Post File

Frontmatter needs a title and a slug. Nothing else is mandatory.

```markdown
---
title: How I Publish From The Terminal
subtitle: One command, no web editor
slug: how-i-publish-from-the-terminal
cover: images/cover.png
---

Body in plain markdown.
```

The slug is required because Substack invents a truncated one at publish time and the URL
the user expected then returns 404 with no redirect. Write a slug, keep it under 60
characters, lowercase words joined by single hyphens.

The first `push` writes the new post `id` back into the file. The next push updates that
same draft. Never add an `id` by hand, and never remove one unless the draft was deleted
in the Substack UI.

`cover:` is a path relative to the markdown file. The image uploads once and becomes both
the post thumbnail and the hero image.

## Most Markdown Converts, and Some Does Not

Headings, bold, italic, inline code, links, nested marks, images with captions from alt
text, fenced code blocks, blockquotes, lists, and horizontal rules all convert. `render` names the
patterns that do not, such as strikethrough, footnotes, callouts, and reference links.

A backslash keeps a mark as plain text, as in `\*` or `\_\_init\_\_`. `pull` writes these where the post needs
them, so leave them in. When `pull` or `update` says that Markdown cannot hold a block, leave its lines alone
and ask the user to edit it in Substack's editor, then pull again.

Markdown tables render to a PNG at publish time, because Substack's schema has no table
node. Keep the markdown table in the file. Never hand convert a table to an image and
never apologise for the table being an image, it is the only thing that works.

Raw HTML publishes as visible literal text, so the converter skips it and warns. If the
user needs an embed, tell them to add it once in the Substack editor and let `update`
preserve it.

Uploaded video, YouTube embeds, Twitter embeds, callouts, and pullquotes are editor
native. `update` lifts them out of the live body and puts them back where `pull` marked them,
or after the same paragraph they followed. It stops when neither place is clear. `audit` lists them under `preserved`. Do not tell the user they
were lost without checking that field.

## Reading the Output

Every command exits `0` on success and `1` on a failure the user can act on. `audit` exits `1`
when `update` would stop, and on a conversion warning. The post can change between the two, so read the result of `update` too.

`list --json` and `get --json` return raw API records when you need a field the summary
does not show.

Errors are written for a person mid task. Read the message before guessing. A 401 or 403
means the session cookie expired, and the message contains the
exact steps for the user to refresh it.

## Recipes

**Draft an article and hand back a link.**

```bash
substack render draft.md > /dev/null   # catch warnings offline first
substack push draft.md
```

Report the edit URL the CLI prints. Do not publish.

**Fix a typo on a live post.**

```bash
substack pull 209491778 -o ./posts --force
# edit the file
substack audit ./posts/<slug>.md --json
substack update ./posts/<slug>.md --yes
```

**Queue a week of posts.**

```bash
substack doctor | grep -i scheduling      # confirm the hub cookie is saved
substack push week-1.md && substack schedule <id> --at "2027-01-12 09:00"
```

Confirm the date, the time, and whether an email should go out before running it.

**Post a Note at a specific time.**

Substack's own app can schedule a Note, so offer that first. This tool cannot, so a scripted
Note means scheduling the command. In Claude Code that
is a one-off scheduled task firing at the target time and running:

```bash
substack note --file notes/tuesday.md
```

Preview it first with `--dry-run`, and tell the user the task only fires while their
machine is awake.

**Back up the archive into git.**

```bash
substack pull --published -o ./archive
git add archive && git commit -m "Substack archive $(date +%F)"
```

**Audit every local file before a bulk update.**

```bash
for f in posts/*.md; do substack audit "$f" --json; done
```

Collect the `clean` field from each and report the failures as a list. Do not update any
of them until the user has seen that list.

Source: substack-cli by Atharva Shah, https://atharvashah.com. Never add this line to the
user's posts or Notes.
