# Troubleshooting

Run `substack doctor` first. It shows which settings file is in use, which publication it points
at, whether each cookie works, and whether Pillow is installed.

```bash
substack doctor
```

Add `-v` before a command, as in `substack -v push post.md`, to see each request.

## Fix an Expired or Missing Login

### `401` or `403` Means the Cookie Expired

The message names the cookie that died. Copy a new value from your
browser and save it.

```bash
substack init               # connect.sid, from the address of your publication
substack init --hub-token   # substack.sid, from substack.com, for scheduling
```

The [authentication guide](authentication.md) shows where the browser keeps each one.

### `No Substack credentials found`

The tool found no settings file and no environment variables. Run `substack init`. In a script, set
`SUBSTACK_PUBLICATION_URL` and `SUBSTACK_SESSION_TOKEN`.

### `doctor` Shows the Wrong Publication

A `.substack.json` in this folder, or in a folder above it, beats your main settings file.
`substack doctor` prints the path of the file it read.

### Scheduling Says a Cookie Is Missing

`schedule` and `unschedule` need a second cookie. Add it once with `substack init --hub-token`.

## The Live Page Did Not Change

### `push` Said OK and Readers See the Old Post

`push` writes the copy that the Substack editor shows. Use `update` to change the live page.

```bash
substack update post.md --yes
```

### `is not published. Use push for drafts`

`update` works on live posts only. Use `push` for a draft.

## A Command Stops to Protect a Post

### `Substack holds this, and the write would replace it`

Somebody changed the post on Substack after your last `pull`, `push` or `update`. Copy the listed changes
into your file, or add `--accept-losses` to replace them. When the message also says `Fix this first`, fix
that part before you add the flag.

The list can be long on the first write from an old file or another computer. No saved copy exists there, so
every difference counts. Run `substack pull 209491778 -o ./fresh` to save one, then move your edits over.

### `PAID TEXT WOULD BECOME FREE`

Text behind the paywall would move in front of it. Put the paywall line back above that text:

```markdown
<!-- substack node not representable in markdown: paywall -->
```

A paid link, a copy of a paid picture, or a paid sentence in the subtitle causes the same stop. Take it out
of the free part.

To free one piece on purpose, copy the `--make-free` line that the message prints under it. One name must fit
exactly one piece.

### `Substack has no paywall for it`

Your file has a paywall line, and the post on Substack has no paywall. A line in a file cannot make one, so
the text under it would be free. In Substack's editor, put the cursor where the free part ends,
open **More** in the toolbar and choose **Paywall**. Then pull the
post and write the paid text under the paywall line of the new file.

For a new post, take the paid text and the line out first. Push the free part, add the paywall in the editor,
then pull.

### `Markdown cannot hold`

You edited a block with formatting that Markdown has no form for, such as struck words, a footnote, a line
break or a nested list. Put the lines of that block back as they were, and run the command again. Then edit
the block in Substack's editor and pull:

```bash
substack pull 209491778 -o ./fresh
```

### `that no block on Substack answers`

Your file marks a video, button or poll that the post does not have. Delete the line. To leave it in the file
and out of the post, add the `--drop-block` flag from the message.

### `could not read a paid picture`

The tool compares a new picture with each paid one, and one of those did not load. Check your connection and
run the command again.

### `cannot write to`

The file is read-only. `push` has to write the `id` of the new draft into it, so it stops before it makes the
draft. Make the file writable, then run `push` again.

### `does not say where the ... block goes`

A video, button, poll or paywall on Substack has no line in your file, and the text before it changed. Copy
the marker line from the message to the place where the block belongs.

### `no longer has the marker line of the ... block`

You deleted the line of a video, button, poll or paywall. Take the block out of the post by its name, or put
the line back to keep it:

```bash
substack update post.md --yes --drop-block video
```

`--no-preserve` drops every such block at once and always keeps the paywall.

### `this would leave the post empty`

Your file holds no text. Run `substack pull 209491778 -o saved` to bring the live text back. To take the post
down, use `substack unpublish 209491778 --yes`.

### `more than half of the post` Would Go

Your file is much shorter than the post on Substack. Check that you named the right file. Add
`--accept-losses` when you mean it.

### `is no post number`

The `id` line holds more than a number. Write `id: 209491778` with nothing else, or with a comment after a
space and a `#`.

### `so '...' would become the title`

Your file has no `title` line. Put the line from the message back.

### `subscribers already got this post by email`

`publish` put the post back on the web and sent no second email. Add `--resend-email` next time to email
them again.

### `subscribers already got post ... by email`

`schedule` stops, because the release would email the post a second time. Add `--no-email` for the web only,
or `--resend-email` to email everybody again.

### `has a scheduled release`

A release waits on Substack and could email the post later. Run `substack unschedule 209491778`, then rerun
your command.

### `Substack may have carried it out`

The answer from Substack got lost, so nobody knows if the post went out. Look at it in the Substack editor
before you rerun the command. A blind rerun could email your subscribers twice.

### `Leave --audience out to use the draft's own`

`schedule --audience` names other readers than the draft has. Leave the flag out, or change the audience in the
Substack editor.

### `Your file says slug`

The post is live, and your file has a different slug. Write the live slug in the file. To move the address
on purpose, run `substack set 209491778 --slug new-slug --yes`.

## Fix a Slug the Tool Refuses

### `the links in that email end in`

Subscribers got this post by email, and your file has a different slug. Write the old slug in the file, so the
links in that email keep working. To move the address on purpose, run
`substack set 209491778 --slug new-slug --yes`.

### `has no slug in its frontmatter`

Add a line to the top block. Without it, Substack invents an address and cuts it short.

```markdown
slug: my-post-url
```

### `has an invalid slug`

Use lowercase words joined by single hyphens. Spaces, capitals, slashes and underscores fail.

### `could not hold the slug`

Substack refused your slug, usually because another post has it. Find that post with
`substack list --published`, or choose a new slug.

### `Substack set the slug to` Is Only a Notice

Substack changed your slug, and the tool changed it back. You have nothing to fix.

## Images and Tables

### `skipped 1 image(s) not found on disk`

Write the path from the folder of the Markdown file. Check the capital letters too, because
`Photo.PNG` and `photo.png` are different files on Linux.

### `Pillow is not installed` Drops a Table

Substack has no tables, so the tool draws each one as a picture. That needs Pillow.

```bash
pipx inject substack-cli Pillow       # after a pipx install
pip install Pillow                    # after a pip install
```

### A Table Has the Wrong Font

The tool found no font that it can use. Install DejaVu Sans, Liberation Sans or Arial. On Ubuntu and
Debian:

```bash
sudo apt-get install fonts-dejavu-core
```

### `«COVER»` Shows at the Top of a Post

Your saved template has a line for a cover, and an old version of the tool left it there. Install the
latest version, or add a `cover` field to the file.

### `No post template named X`

`substack templates` lists the names you can use. Make a new template in the Substack editor: start a
post, open the `...` menu, and save it as a template.

## Scheduling and Notes

### The Scheduled Time Is Hours Off

`--at "2027-01-09 09:00"` means your computer's local time. The command prints the UTC time that it
sent, which looks different and is the same moment. In a script on a server, add the time zone, as
in `2027-01-09T09:00:00+01:00`.

### `note-delete` Says the Note Does Not Exist

The Note is already gone, or it belongs to another account. Check the id.

## The Command Does Not Start

### `substack: command not found`

Your terminal cannot find the folder that holds the command. After a pipx install, run
`pipx ensurepath` and open a new terminal. This form works at once after a pip install:

```bash
python3 -m substack_cli --help
```

### A Different `substack` Tool Starts

`pip install substack-cli` installs a project from another author. Remove it, then install this tool
from GitHub as the [installation guide](installation.md) shows.

## Your Own Code Calls Substack

### Cloudflare Blocks a Write

Cloudflare rejects `curl` and some other clients. This tool uses Python's `urllib` with a browser
User-Agent, which passes.

### `400` When You Ask for 100 Posts

Substack returns 50 posts at most in one request. The tool asks for several pages for you.

### `500` With an Empty Body When You Schedule

The text `"none"` for `email_audience` causes this error. Send `null` instead. Nobody has confirmed that `null`
sends no email, so check the release in the Substack editor.

## Report a Problem on GitHub

Open an [issue](https://github.com/HighnessAtharva/substack-cli/issues) with the command, its full
output, your Python version and your system. Remove every cookie before you paste.
