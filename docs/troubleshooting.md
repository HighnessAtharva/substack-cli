# Troubleshooting

Run `substack doctor` first. It shows which settings file is in use, which publication it points
at, whether each cookie works, and whether Pillow is installed.

```bash
substack doctor
```

Add `-v` before a command, as in `substack -v push post.md`, to see each request.

## Fix an Expired or Missing Login

### Error 401 or 403 Means the Cookie Expired

A cookie lasts two to four weeks. The message names the one that died. Copy a new value from your
browser and save it.

```bash
substack init               # connect.sid, from the address of your publication
substack init --hub-token   # substack.sid, from substack.com, for scheduling
```

The [authentication guide](authentication.md) shows where the browser keeps each one.

### `No Substack credentials found`

The tool found no settings file and no environment variables. Run `substack init`. In a script, set
`SUBSTACK_PUBLICATION_URL` and `SUBSTACK_SESSION_TOKEN`.

### The Tool Uses the Wrong Publication

A `.substack.json` in this folder, or in a folder above it, beats your main settings file.
`substack doctor` prints the path of the file it read.

### Scheduling Says a Cookie Is Missing

`schedule` and `unschedule` need a second cookie. Add it once with `substack init --hub-token`.

## The Live Page Did Not Change

### `push` Said OK and Readers See the Old Post

`push` never touches a live post. It writes the copy that the Substack editor shows. Use `update` to
change the live page.

```bash
substack audit post.md && substack update post.md --yes
```

### `is not published. Use push for drafts`

`update` works on live posts only. Use `push` for a draft.

### `update` Deleted My Images

Those images were only on the live page, so your file did not have them. Substack has no undo.

1. Look for the images on your computer, or in an earlier `substack pull`.
2. Add them to the file and run `update` again.
3. Run `audit` before each update from now on. It fails when this would happen.

## Fix a Slug the Tool Refuses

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

### A Table Is Missing From the Post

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

### `--limit 100` Returns 400

Substack returns 50 posts at most in one request. The tool asks for several pages for you.

### Scheduling Returns 500 With an Empty Body

Send `null` for `email_audience` when you want no email. The text `"none"` causes this error.

## Report a Problem on GitHub

Open an [issue](https://github.com/HighnessAtharva/substack-cli/issues) with the command, its full
output, your Python version and your system. Remove every cookie before you paste.
