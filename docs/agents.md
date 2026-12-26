# Let an agent run your Substack

This tool was built to be driven by a coding agent. The author writes an article, then
tells Claude Code to put it on Substack, and the agent does the rest: converts it, uploads
the images, checks the live page will not lose anything, and hands back a link.

You get the same setup in one command.

## Setup

```bash
pipx install git+https://github.com/HighnessAtharva/substack-cli
substack init            # you paste your publication URL and one cookie
substack agent install   # your agent learns the tool
```

`agent install` writes the instruction file your agent already reads. It detects which
one you use, and you can name it explicitly:

| Target | File it writes | For |
|---|---|---|
| `claude` | `.claude/skills/substack-cli/SKILL.md` | Claude Code, Claude Desktop |
| `cursor` | `.cursor/rules/substack-cli.mdc` | Cursor |
| `agents` | `AGENTS.md` | Codex, Gemini CLI, Aider, Cline, anything reading AGENTS.md |
| `codex` | `AGENTS.md` | Same file, named for convenience |

```bash
substack agent install --target agents    # pick one explicitly
substack agent install --dir ~/writing    # install into another project
substack agent install --global           # every project, claude and cursor only
substack agent print                      # see it without writing anything
```

An existing `AGENTS.md` is never overwritten. The instructions go in as a delimited block,
and running the command again replaces that block rather than stacking a second copy. An
existing skill file that differs is left alone until you pass `--force`.

## Then Just Ask

```
"what Substack drafts do I have?"
"push posts/how-i-publish.md to Substack as a draft"
"fix the typo in paragraph three of my last post and update it live"
"back up my whole Substack archive into ./archive and commit it"
"schedule the draft for Tuesday at 9am, no email"
"write a Substack Note about this repo and show it to me before posting"
```

The agent runs the commands. You approve the ones that matter.

## The Rules File Holds Eight Rules

The installed file is not a command list. It is the operating knowledge that stops an
agent doing damage, because every rule in it traces to something that went wrong on a live
newsletter.

**Eight hard rules.** Never publish unless asked, because publishing emails every
subscriber. Never answer a stopped update alone. Never add `--accept-losses`, `--make-free`, `--drop-block` or
`--resend-email` without your yes. Never work around a refusal. Never create
a test post on the live publication. Never claim a push to a published post went live.
Never schedule a Note with this tool, because Substack's own app does that. Never touch the user's
cookies.

**The two-bodies trap.** A published post has a live copy and a staging copy. `push`
writes staging and returns success while the public page does not move. An agent without
this knowledge reports a change nobody can see. The instructions make `update` the only
answer for a live post.

**The safe edit loop.** Pull the live copy, edit it, preview it with `audit`, then update.

**How to read the output.** Exit codes, the `--json` shape, and which field to gate on.

**Six worked recipes.** Draft and hand back a link, fix a typo on a live post, queue a
week of posts, back up into git, audit in bulk, and post a Note.

Read the whole thing:

```bash
substack agent print
```

## Scheduling, and What Your Agent Should Say About It

Posts schedule for real. `substack schedule <id> --at "2027-01-12 09:00"` writes a
server-side release that fires whether or not your machine is on, the same one the web
editor sets.

It runs against `substack.com` rather than your publication domain, so it needs a second
cookie. Save it once and your agent can schedule from then on:

```bash
substack init --hub-token
substack doctor            # says plainly whether scheduling is available
```

Notes are the exception. This tool posts a Note at once and cannot schedule one. Substack
schedules Notes itself, on the web and in its phone apps,
[since April 2026](https://on.substack.com/p/new-on-substack-post-templates-notes). The installed
instructions tell your agent to send you there first.

Your agent can also schedule the command instead of the Note. In Claude Code that is a one-off scheduled task (a routine) that fires at the target time
and runs `substack note --file notes/tuesday.md`. Elsewhere it is `cron`, `at`, or Windows
Task Scheduler calling the same line. The machine has to be awake either way, which your
agent should tell you rather than let a Note quietly never post.

## The Gate an Agent Can Reason About

`audit` compares the last synced copy, the post on Substack and your file. It exits 1 when the file would
undo a change made on Substack, or show paid text for free. It also exits 1 on a conversion warning, which
`update` only prints. Your own edits do not fail it.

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
  "removed": [],
  "preserved": {"youtube2": 1},
  "warnings": [],
  "notices": []
}
```

When `clean` is false, the agent should quote `blockers`, `paid_to_free`, `losses` and `staging_losses`
to you and ask. `update` compares again right before it writes, so it stops by itself when the post
changed after the audit. `removed` lists what the writer took out, and it never fails the audit. `preserved` lists the editor-only blocks that survive the rewrite.

## Agents Work Well With a Command Line

Every command exits `0` or `1`, so a chain stops on the first failure rather than plowing
on. The [table of effects](commands.md#the-effects-of-all-21-commands) names the commands that ask
first and the ones that act at once. Set your agent to ask you before it runs those. Errors are written as instructions rather than stack traces, so a model
reading one usually recovers without a second attempt.

There is also an offline mode. `substack render post.md` converts markdown to Substack's
document format and sends nothing, which lets an agent verify its own output before any
write reaches the network. It costs nothing and it catches missing images, raw HTML, and
unrenderable tables.

## Running Headless

For an agent in CI or a container, skip `init` and pass credentials as environment
variables:

```bash
export SUBSTACK_PUBLICATION_URL="https://yourname.substack.com"
export SUBSTACK_SESSION_TOKEN="..."
```

Give an unattended agent `push`, `pull`, `render`, and `audit`. Keep `publish`, `update`,
`unpublish`, and `delete` behind a human. A session cookie expires, so replace the secret when a
run stops with 401 or 403.

## MCP

There is no MCP server, on purpose. An agent that can run a shell already has everything
here, with real exit codes and no extra process to keep alive. If you want one anyway, the
package is importable and every command is a plain function in `substack_cli.cli`.
