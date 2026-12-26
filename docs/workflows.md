# Workflows

Start with a draft, because every other recipe builds on that one.

## Send a File as a Draft

```bash
substack render post.md > /dev/null
substack push post.md
substack publish 209491778 --yes
```

1. **Render** shows warnings and sends nothing. It needs no login, so you see a missing image first.
2. **Push** makes the draft, prints its link and writes an `id` into the file. Run it again after each
   edit to update the same draft.
3. **Publish** puts the draft on the web and emails your subscribers. Read the draft in the Substack
   editor before you run it.

Add `--no-email` to `publish` when the post should reach the web and no inbox.

A post that already went out by email sends no second one, even after `unpublish`. `publish` puts it on the
web only, and `schedule` stops. Add `--resend-email` to either when you want to email everybody again.

## Edit a Live Post

Get the live copy first. You may have added a photo or fixed a word in the browser since you last
saved the file.

```bash
substack pull 209491778 -o ./posts --force
substack audit ./posts/<slug>.md
substack update ./posts/<slug>.md --yes
```

1. **Pull** replaces the local file. Commit or copy your own edits before you use `--force`.
2. **Edit** the text, and keep each `<!-- substack node ... -->` line. It marks where a video or an
   embed goes back. Move the line to move the block.
3. **Audit** is a preview. It lists each change made on Substack that your file would undo. Your own edits
   are never on the list.
4. **Update** compares again and stops when something on that list is left. Otherwise it changes the live page, sends no email
   and keeps the address and date.

## Keep Paid Text Behind the Paywall

`pull` marks the paywall with this line:

```markdown
<!-- substack node not representable in markdown: paywall -->
```

**The line works only when the post on Substack already has a paywall.** Typing it into a file makes none, so
`push` and `update` stop. To add a paywall, open the post in Substack's editor and put the cursor where the free part ends, open
**More** in the toolbar and choose **Paywall**. Then pull the post.

Everything under the line is for paying readers. Keep it, and move it only when you mean to. Paid text in
new words can pass the check, so read the free part yourself. `push` and
`update` stop when paid text or a paid link would move in front of it. To free one piece on purpose, copy its
name from the message:

```bash
substack update post.md --yes --make-free "The three numbers"
```

## Save Your Live Posts to Your Computer

```bash
substack pull --published -o ./archive
```

Each live post becomes a Markdown file with its images in a folder beside it. The command saves 500 posts
and says so when you have more, so add `--limit 2000` for a larger archive. The next run skips
the files you have. Add `--force` to replace them with the live version.

Save each backup in git, and you can see what changed since the last one. Use a **private repo**, because the
files hold your paid text.

```bash
substack pull --published -o ./archive --force
git add archive && git commit -m "Substack archive"
```

## Keep Your Newsletter in Git

Your files stay the original, and Substack gets a copy. Use a **private repo** when any post has paid text. Review a post in a pull request, then push
the merged file.

```
newsletter/
  .gitignore
  .substack.json
  posts/
    how-i-publish.md
    how-i-publish/
      cover.png
      diagram.png
```

Run `substack init --local` in the folder to make `.substack.json`. It holds your login cookie, so add it to
`.gitignore` and never commit it.

## Move an Old Blog to Substack

`push` takes any Markdown file, from Hugo, Jekyll, Astro, Obsidian or a Notion export.

1. Add a `slug` to each file. The tool never guesses one.
2. Test one file and read its warnings.

```bash
substack render content/posts/one-post.md > /dev/null
```

3. Send them all as drafts.

```bash
for file in content/posts/*.md; do
  substack push "$file"
done
```

Nothing goes live, so you can read each draft first. Publish old posts with `--no-email`, so
subscribers do not get your whole archive.

## Schedule Several Posts

Add the second cookie once with `substack init --hub-token`. Then push and schedule each post.

```bash
substack push week-1.md
substack schedule week-1-slug --at "2027-01-09 09:00"
substack push week-2.md
substack schedule week-2-slug --at "2027-01-16 09:00"
```

Substack holds the schedule, so your computer can be off. Each post emails your subscribers unless
you add `--no-email`. The command does not ask first, so check the date before you press Enter. It prints who
can read the post and which group it asks Substack to email.
It stops for a post that already went out by email, or that already has a release.

## Push Drafts From GitHub Actions

Put your address and cookie in the repository secrets. After a merge, this job
updates the draft of each changed post.

```yaml
name: drafts
on:
  push:
    branches: [main]
    paths: ["posts/**.md"]

jobs:
  push:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v5
        with: { fetch-depth: 2 }
      - uses: actions/setup-python@v6
        with: { python-version: "3.12" }
      - run: pipx install "substack-cli[tables] @ git+https://github.com/HighnessAtharva/substack-cli"
      - name: Push changed posts
        env:
          SUBSTACK_PUBLICATION_URL: ${{ secrets.SUBSTACK_PUBLICATION_URL }}
          SUBSTACK_SESSION_TOKEN: ${{ secrets.SUBSTACK_SESSION_TOKEN }}
        run: |
          git diff --name-only --diff-filter=d HEAD^ HEAD -- 'posts/*.md' | while read -r file; do
            if grep -q '^id:' "$file"; then substack push "$file"; fi
          done
```

- Push each new post once from your own computer and commit the `id`. The job skips a file without
  one, because it would make a new draft on every run.
- The job has no saved copy of your earlier pushes, so it stops on every difference between the draft and
  the file. Add `--accept-losses` to the push if nobody edits those drafts on Substack.
- `--accept-losses` never frees paid text. The job still stops there.
- Publish by hand. A bad merge would otherwise email your whole list.
- Replace the cookie secret when the job stops with 401 or 403, because the cookie expired.

## Stop a Bad File in a Script

`render` prints its warnings to stderr and still exits with `0`. Save the warnings to a file, and
stop when that file has text in it.

```bash
substack render post.md -o /tmp/post.json 2> /tmp/warnings
test -s /tmp/warnings && { cat /tmp/warnings; exit 1; }
```

Add a spell checker or a link checker to the same script.

## Post a Note From a File

```bash
substack note --file notes/tuesday.md --dry-run
substack note --file notes/tuesday.md
```

The first command shows the text and posts nothing. The second one posts at once.

For a Note at a set time, use the
[scheduler in Substack's own apps](https://on.substack.com/p/new-on-substack-post-templates-notes).
You can also run the second command from `cron` or Task Scheduler, and then your computer must be on.

## Hand the Work to a Coding Agent

```bash
substack agent install
```

This writes a rules file for Claude Code, Cursor or any agent that reads `AGENTS.md`. The rules tell
the agent to make drafts, to show you what an update would undo, and to ask before it publishes. An agent can
ignore a rule, so also set yours to ask you before it runs a command that acts at once. The
[table of effects](commands.md#the-effects-of-all-21-commands) lists those commands.
