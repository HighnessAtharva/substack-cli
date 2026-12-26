# Changelog

All notable changes are recorded here. This project follows
[semantic versioning](https://semver.org).

## [2.0.0] - 2026-12-26

### Safety

- `push` and `update` refuse to move the address of a live post when the slug in the file changed.
  `substack set <id> --slug <new> --yes` moves it on purpose, and now asks first.
- `push` and `update` compare three versions: the last text you and Substack shared, the post now, and your
  file. They stop when the file would undo a change made on Substack. `--accept-losses` goes on. Your own
  edits raise no alarm. The check covers words, order, links, images, videos, buttons, the cover, the search
  fields and the audience.
- Every write goes through one gate. It compares the exact request with the post on Substack: text, paid text,
  audience, address, email and title. The client refuses a request that skipped it.
- The same paid text stops the command when it would show up in front of the paywall, until `--make-free`
  names it. Paid text in new words can pass. The check also covers links,
  pictures, the title, the subtitle, the search fields and the cover. One name frees one piece.
- A paywall line without a paywall on Substack stops `push` and `update`, and no flag passes it. It used to
  print a warning and publish the text under the line for free. Any other marker line without a block stops
  too, until `--drop-block` names it.
- A complete paid sentence stops the write however short it is, unless it was free before.
- A picture is compared by its content with each paid picture, so a copy of a paid one stops.
- `pull` writes a backslash in front of a mark that Markdown would read. `__init__` and `5*3*2` used to come
  back bold and italic. It converts each block back, and names each one that does not come back whole.
- A new slug in the file stops `push` when subscribers already got the post by email.
- `push` checks that it can write to a new file before it makes the draft.
- `schedule` follows the audience of the draft, for the readers and for the email group, and prints both. It
  used to open a post for paid readers to everyone.
- `id: 555 # my post` reads as 555. It used to make a new draft and replace the id. An `id` that is no number
  stops the command.
- An empty file, or a file without its `title`, stops `push` and `update` on an existing post.
- `push` and `update` stop when less than half of the post would stay, and always list what the file removes.
- `set --slug` takes only a slug that works.
- `--drop-block video` takes one block out of a post. No other flag can remove the paywall.
- Pictures of tables are readable by your account only.
- `publish` sends no second email for a post that already went out, and `schedule` stops for one.
  `--resend-email` sends it.
- `publish`, `unpublish` and `schedule` stop while a scheduled release waits.
- A failed request that publishes, schedules or creates something is not repeated. A repeat could email every
  subscriber again.
- `push`, `update`, `cover`, `publish`, `unpublish`, `set` and `delete` read the post again right before they write.
- Two files with the same `id` no longer erase each other in silence.
- A post that the tool cannot read, or an unknown kind of block, stops the command.
- `push` to a live post no longer sends the cover or the search fields, which have no staging copy.
- `cover` sends the live title, subtitle, and body. It used to publish unfinished staging edits when
  a post had no main image. It stops when it would drop such edits. On a draft it keeps the text.
- `unpublish` stops when the live page holds words that the staging copy lacks.
- `publish` refuses a live post, and `schedule` refuses a time in the past.
- `audit` and `update` share one comparison. `audit` used to pass when text was missing. It also fails on a
  conversion warning, which `update` only prints.
- `update` keeps buttons and subscribe boxes when no template supplies them. It used to delete them.
- `pull` leaves a line for each button and subscribe box, names what Markdown cannot hold, and says
  when it stops at the limit. It saves the text of a draft, which used to come out empty.
- `render --out` refuses to write over its own source file.

### Changed for Existing Users

- `schedule --audience` no longer sets the readers. It stops when the draft is for somebody else. Set the
  audience in the file of a new draft, or in the Substack editor.
- The value for founding members is `founding`. The tool still reads `only_founding`.
- ` #` in a front matter value starts a comment. Put a title such as `"Weekly #12"` in quotes.
- `--no-preserve` keeps the paywall. Deleting the marker line of a video now stops the command, until
  `--drop-block` names the block.
- `pull` writes an inner list right under its item, so an untouched list raises no alarm.
- `update --yes` now stops when it would undo a change made on Substack. Add `--accept-losses` in a script
  that must go on.
- The first `push` or `update` from an old file has no saved copy, so it stops on every difference. Run
  `pull` into a new folder first, or accept the list.
- The tool saves the full text of each synced post in `~/.local/state/substack-cli/bases`, readable by your
  account only. `SUBSTACK_STATE_DIR` moves it. It never saves inside a git repository.
- A different `audience` in the file stops `push` and `update`. It used to be ignored.
- Pictures that did not change are not uploaded again.
- `pull` never replaces a picture you have. A different one with the same name gets `-v2`.
- `audit` refuses a post that is not published.
- `audit --json` drops `structure_shortfall`, and adds `base`, `blockers`, `paid_to_free`, `losses`,
  `staging_losses`, `removed`, `live_slug`, and `local_slug`.
- A backslash in front of a punctuation mark now makes it plain text, as standard Markdown says. It used to
  show on the page.
- An edited caption keeps the size and alt text of its picture, and an edited pull quote stays one.
- `1)`, `+`, `* * *`, `***both***`, nested bold and italic, four-backtick fences, double backticks,
  titles underlined with `===`, `## closed ##` headings, list start numbers, brackets in addresses,
  link titles, folded `title: >` values, and files with a byte order mark now convert as standard
  Markdown says. `3 * 4 * 5` stays as typed.

### Fixed

- A new picture in place of an old one no longer stops on its height or file size.
- A nested list or a list item with two paragraphs no longer stops an update that leaves it alone.
- A sentence that opens with `<https://...>` is no longer dropped.
- `cover --dry-run` stops when the picture is missing.
- A stop message names only flags that can pass it.
- The comment `pull` writes for a video or an embed is never published. `update` used to send
  it to the live page as visible text, and `audit` did not flag it. The comment now marks the
  place where the real block goes back. Files pulled with older versions work too.
- `push` puts marked blocks back from the copy on Substack, and stops on each one it cannot
  find. It used to drop them from the draft in silence.
- `update` and `audit` report a block inside a quote or a list that an update would destroy,
  even when another block of the same kind is safe.
- Two editor-only blocks in a row keep their order after an update.
- An unchanged pullquote no longer publishes a second time as a plain quote.
- An image that `pull` could not download goes back by its address, with a warning.
- The hint for missing Pillow no longer points at an unrelated PyPI package.

### Added

- `render`, `push`, `update`, and `audit` warn about Markdown that shows as typed: strikethrough,
  footnotes, list items on two lines, `~~~` code fences, tables with no outer `|`, HTML tags and
  comments inside text, `[[wiki links]]`, and `==highlights==`. They also name images that stay
  on another site, and 23 more patterns from Obsidian, Notion, Google Docs, and Word.
- `audit --json` has two new fields, `unmatched_markers` and `notices`.
- `--version`, `--help`, `doctor`, and the installed agent instructions name the author. The
  first line of `--version` is unchanged, and JSON output carries no credit.

### Changed

- The guides for commands, frontmatter, workflows, and troubleshooting are rewritten. One table in
  the command reference says what all 21 commands write, and which ones ask first.
- The docs cover Substack's own scheduled Notes, its profile-only Developer API, its read-only
  MCP server, and the unrelated `substack-cli` package on PyPI.

## [1.2.0] - 2026-08-02

### Added

- `substack cover <id> --image X`, which replaces a post's hero image without touching a
  word of its body. It finds the hero node by matching `cover_image` or by position above
  all text, refuses to overwrite a picture that sits below body text because that is
  article content, and fingerprints the document to assert exactly one node changed before
  anything is written. `--insert-hero` covers posts that never had one.

## [1.1.0] - 2026-08-02

Agent support, which is what the tool was built for.

### Added

- `substack agent install`, which writes this tool's operating instructions into whatever
  file your coding agent reads: a Claude Code skill, a Cursor rule, or an `AGENTS.md`
  block. It detects the target, never clobbers rules you already keep, and replaces its
  own managed block rather than stacking copies on a reinstall.
- `substack agent print`, which dumps the instructions without writing anything.
- `--global` on `agent install`, for Claude Code and Cursor, so every project picks it up.
- `substack audit --json`, a machine-readable result with a `clean` field an agent or a
  script can gate on. The exit code matches it.
- `docs/agents.md`, replacing `docs/agent-skill.md`, with the full agent setup.

### Changed

- The README leads with the agent path.
- `doctor` prints the setup instructions before anything else when no credentials exist.
- A local image skipped because uploads are off is reported separately from one that is
  actually missing from disk.

## [1.0.0] - 2026-08-02

First public release. Extracted and generalised from a private publishing harness that has
run a real newsletter since July 2024.

### Added

- `push`, which turns a markdown file into a Substack draft and writes the id back.
- `update`, which rewrites an already published post with no email and no feed bump.
- `audit`, which reports what an update would destroy before it destroys it.
- `pull`, which downloads live posts as markdown with their images.
- `publish`, `unpublish`, `schedule`, and `unschedule`.
- `note` and `note-delete` for Substack Notes, with image attachments.
- `render`, an offline markdown to ProseMirror conversion that sends nothing.
- `init` and `doctor` for setup and diagnosis, with id discovery from one API call.
- `list`, `get`, `set`, `delete`, `templates`, and `sitemap`.
- Markdown tables rendered to PNG, because Substack's schema has no table node.
- Automatic cover upload, used as both the post thumbnail and the template cover slot.
- Slug enforcement, so Substack never invents a truncated public URL.
- Preservation of editor-only blocks across an update, re-anchored by surrounding text.
- 94 offline tests, each pinning a bug that reached a live newsletter.
