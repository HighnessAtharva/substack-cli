# FAQ

## Is This an Official Substack Tool?

No. It is not affiliated with, endorsed by, or supported by Substack Inc. It drives the
same private endpoints your browser drives, using your own session cookie, against your
own publication.

## Is This Allowed?

You are automating your own account with your own credentials, which is what the browser
does every time you click Publish. That is a reasonable reading, and it is how the author
has published 79 posts. It is still a private API, so read Substack's current terms and
make your own call before you build a business on it.

Do not use this to touch a publication you do not own. There is no scenario where that is
fine.

## Will It Break When Substack Changes Something?

Probably, one day. The endpoints have been stable since 2024, and the tool asserts its
own results rather than trusting a 200 (it reads the slug back, checks the publish state,
counts nodes). When something does change, the failure is a clear error rather than a
silently mangled post.

[api-notes.md](api-notes.md) documents everything the tool depends on, so a fix is a small
diff rather than an archaeology project.

## Do I Need a Paid Substack Plan?

No. Everything works on a free publication.

## Does It Work With Paid Posts and Paywalls?

Yes. Paid text in new words, a short heading or a cropped picture can pass the check, so read the free part yourself.

`audience` in frontmatter accepts `everyone`, `only_paid`, and `founding`. `schedule` follows the audience
of the draft. Only Substack's editor can make the paywall: put the cursor where the free part ends, open **More** in
the toolbar and choose **Paywall**.
`pull` then marks its place in your file. A paywall line without a paywall on Substack stops the command.

`push` and `update` stop when the same paid text would show up in front of it, until you name that text with `--make-free`. The check also covers paid links and pictures, and the title, subtitle,
search fields and cover.

## Can It Publish to Multiple Publications?

Yes. Put a `.substack.json` in each project folder with `substack init --local`. The tool
walks up from the current directory to find it.

## Will It Email My Subscribers by Accident?

`push` only makes a draft, so nobody gets an email.

`publish` sends one, and it stops until you add `--yes`. `schedule` also sends one at the set time,
and it does not ask first. `publish` sends no second email for a post that already went out, unless you
add `--resend-email`. `schedule` stops for such a post until you
add `--no-email` or `--resend-email`. Add `--no-email` to either to skip the email. `update` never emails, and never
bumps the post in the feed.

## Can It Schedule Notes?

No. Substack does it itself, on the web and in its phone apps,
[since April 2026](https://on.substack.com/p/new-on-substack-post-templates-notes). Schedule the
Note there. If you need it scripted, run `substack note` from `cron`, `at`, or Task
Scheduler, and keep that machine awake.

## Does Substack Have an Official API?

Yes, a narrow one. The [Developer API](https://substack.com/api-tos) returns public facts about
creators. Bestseller publications can also connect an AI assistant to a read-only
[MCP server](https://support.substack.com/hc/en-us/articles/50834026608916). Neither can create,
edit, or publish a post, which is why this tool uses your session cookie.

## Is `substack-cli` on PyPI the Same Tool?

No. That package is an unrelated project with the same name. Install this one from GitHub,
as [installation.md](installation.md) shows.

## Does It Support Comments, Subscribers, or Analytics?

No. The scope is authoring: drafts, posts, notes, images, schedules. Pull requests
welcome if you want more.

## Can It Import From Ghost, WordPress, or Medium?

Anything that exports markdown works. Add a `slug` to each file, then `push`. Files with
HTML in the body need converting first, because Substack publishes raw HTML as visible
text.

## Is My Cookie Safe?

The config file is written `0600`. Nothing prints the cookie back, including `doctor` and
`--verbose`. Add `.substack.json` to your `.gitignore`. In CI use a secret, and rotate it
when it expires.

If you leak one, sign out of all sessions from Substack's account settings, which
invalidates every cookie immediately.

## Why Python With No Dependencies?

Cloudflare rejects `curl` and Go clients on write requests, and Python's `urllib` with a
browser User-Agent passes. Once you are on `urllib`, the rest of the standard library
covers JSON, base64, XML, and paths. Zero dependencies means it installs anywhere and
cannot rot from underneath you.

Pillow is the single optional extra, and only for rendering tables.

## Why Does It Insist on a Slug?

Because Substack invents one at publish time by truncating your title, and the URL you
expected then 404s with no redirect. That has happened, in public, to a post that had
already been shared. Your file owns the URL now.

## Can `update` Delete Something on My Live Page?

Yes, when you allow it. `update` rebuilds the body from your file. It compares the live page with the last
copy you and Substack shared, and stops when your file would undo a change made there. `--accept-losses`
goes on anyway, with no undo. An empty file always stops it. It lists what you removed yourself, every time.

`audit` shows what `update` would undo without a write.

## Does It Store My Posts on My Computer?

Yes. `pull`, `push` and `update` save the full text of each post in `~/.local/state/substack-cli/bases`,
paid text included. Only your user account can read it on Mac and Linux. The tool needs that copy to tell your edits from edits made
on Substack. Pictures of your tables stay in `~/.cache/substack-cli/tables`. You can delete both folders at
any time.

## Can I Use It From a Script or an Agent?

Yes. Every command exits `0` on success and `1` on a failure, prints machine-readable JSON
where it makes sense. The [table of effects](commands.md#the-effects-of-all-21-commands) says which
commands ask first. See [agents.md](agents.md) for the agent setup.

## How Do I Contribute?

Read [CONTRIBUTING.md](../CONTRIBUTING.md). The test suite is offline and runs in under a
second, so the loop is fast.
