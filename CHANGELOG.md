# Changelog

All notable changes are recorded here. This project follows
[semantic versioning](https://semver.org).

## [Unreleased]

### Fixed

- The comment `pull` writes for a video or an embed is never published. `update` used to send
  it to the live page as visible text, and `audit` did not flag it. The comment now marks the
  place where the real block goes back. Files pulled with older versions work too.
- `push` puts marked blocks back from the copy on Substack, and warns about each one it cannot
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
  on another site.
- `audit --json` has two new fields, `unmatched_markers` and `notices`.
- `--version`, `--help`, `doctor`, and the installed agent instructions name the author. The
  first line of `--version` is unchanged, and JSON output carries no credit.

### Changed

- The guides for commands, frontmatter, workflows, and troubleshooting are rewritten. They now say
  which commands act at once and which four ask for `--yes`.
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
