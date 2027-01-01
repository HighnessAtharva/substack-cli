# Workflows

Each recipe is a set of commands you can copy. Start with the first one, because the others build
on it.

| You want to | Go to |
|---|---|
| Write a post in your own editor | [Send a file as a draft](#send-a-file-as-a-draft) |
| Fix a post that is already live | [Edit a live post](#edit-a-live-post) |
| Own a copy of everything | [Save every post](#save-every-post-to-your-computer) |
| Move from another blog | [Move an old blog](#move-an-old-blog-to-substack) |
| Plan a month ahead | [Schedule several posts](#schedule-several-posts) |

## Send a File as a Draft

```bash
substack render post.md > /dev/null   # shows warnings, sends nothing
substack push post.md                 # makes the draft and prints its link
# read the draft in the Substack editor
substack publish 209491778 --yes      # goes live and emails subscribers
```

`render` needs no login, so a missing image shows up before anything leaves your computer. The push
writes an `id` into the file, so run it again after each edit to update the same draft.

Add `--no-email` to `publish` when the post should reach the web and no inbox.

## Edit a Live Post

Get the live copy first. You may have added a photo or fixed a word in the browser since you last
saved the file.

```bash
substack pull 209491778 -o ./posts --force   # replaces the file with the live copy
# make your edits in ./posts/<slug>.md
substack audit ./posts/<slug>.md && substack update ./posts/<slug>.md --yes
```

1. **Pull** replaces the local file. Commit or copy your own edits before you use `--force`.
2. **Edit** the text, and keep each `<!-- substack node ... -->` line. It marks where a video or an
   embed goes back. Move the line to move the block.
3. **Audit** compares the file with the live post. It fails when an image or a block would be lost,
   and then the update never runs.
4. **Update** changes the live page. It sends no email and keeps the address and date.

## Save Every Post to Your Computer

```bash
substack pull --published -o ./archive
```

Each live post becomes a Markdown file with its images in a folder beside it. The next run skips
the files you have. Add `--force` to replace them with the live version.

Save each backup in git, and you can see what changed since the last one.

```bash
substack pull --published -o ./archive --force
git add archive && git commit -m "Substack archive"
```

## Keep Your Newsletter in Git

Your files stay the original, and Substack gets a copy. Review a post in a pull request, then push
the merged file.

```
newsletter/
  .gitignore            # lists .substack.json
  .substack.json        # holds your login cookie, so never commit it
  posts/
    how-i-publish.md
    how-i-publish/
      cover.png
      diagram.png
```

Run `substack init --local` in the folder to make that settings file.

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
you add `--no-email`. The command does not ask first, so check the date before you press Enter.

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
- Publish by hand. A bad merge would otherwise email your whole list.
- Replace the cookie secret every two to four weeks, because the cookie expires.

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
substack note --file notes/tuesday.md --dry-run   # shows the text, posts nothing
substack note --file notes/tuesday.md             # posts at once
```

For a Note at a set time, use the
[scheduler in Substack's own apps](https://on.substack.com/p/new-on-substack-post-templates-notes).
You can also run the second command from `cron` or Task Scheduler, and then your computer must be on.

## Hand the Work to a Coding Agent

```bash
substack agent install
```

This writes a rules file for Claude Code, Cursor or any agent that reads `AGENTS.md`. The rules tell
the agent to make drafts, to audit before an update, and to ask before it publishes. An agent can
ignore a rule, so also set yours to ask you before it runs a command that acts at once. The
[command reference](commands.md) lists those commands.
