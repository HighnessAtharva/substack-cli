# Markdown support

Substack stores a post as a [ProseMirror](https://prosemirror.net) document, not as HTML
and not as markdown. This tool converts between the two. What follows is exactly what
survives the trip.

Run `substack render post.md` to see the JSON your file produces, without sending
anything.

## Supported

| Markdown | Becomes |
|---|---|
| `# H1` through `### H3`, or a title with `===` under it | Headings. Deeper levels clamp to H3, which is all Substack has. |
| `**bold**`, `__bold__` | Bold. `***both***` is bold and italic. |
| `*italic*`, `_italic_` | Italic. |
| `` `code` `` | Inline code. Use two backticks around code that holds one. |
| `[label](url)` | A link that opens in a new tab. The address may hold one pair of round brackets. |
| `![alt](path)` | An image, with the alt text published as a real caption. |
| ` ```lang ` | A code block with syntax highlighting. Four backticks can hold a block of three. |
| `> quote` | A blockquote. |
| `- item`, `* item`, `+ item`, `1. item`, `1) item` | Bullet and ordered lists. A list keeps its first number. |
| `---`, `* * *`, `- - -` | A horizontal rule. |
| `\*`, `\_`, `\#` and a backslash before any other punctuation mark | The mark as plain text. |
| A markdown table | A rendered PNG. See below. |

Marks nest. `**[label](url)**` publishes as a bold link, and a caption can carry bold and
code of its own.

Underscore emphasis follows markdown's own intraword rule, so `snake_case_names`,
`md_table.py`, and a URL like `https://x.com/a_b_c` are left alone. Only underscores at a
word boundary become emphasis.

## Images

A local path is uploaded to Substack's CDN and embedded. The path is relative to the
markdown file, and URL-encoded characters are decoded, so `![](my%20shot.png)` finds
`my shot.png`.

An `http` or `https` source is embedded as-is with no upload, so the picture can vanish when that
site removes it. Save it to your folder if you want Substack to keep a copy.

A path that does not resolve is skipped with a warning that names it. The post still
publishes, with a hole where the image was.

### Captions

Alt text becomes a real Substack caption, which is what keeps captions alive across an
`update` that regenerates the body from scratch.

```markdown
![The audit output, showing three preserved blocks](audit.png)
```

Alt text in `{"", "alt text", "image", "img", "screenshot", "diagram"}` is treated as a
placeholder and publishes no caption.

## Tables

**Substack's schema has no table node.** A markdown table sent as text collapses into one
paragraph of pipes and dashes on the live page. There is no flag for this and no
workaround anywhere in the API.

So the tool renders your table to a PNG at publish time and embeds the image. Your
markdown keeps the real table, which stays editable, searchable, and diffable. Only the
reader sees a picture.

The render is content-addressed by a hash of the table markdown, so identical input
always produces the same file and re-publishing reuses the cache. Output is 2x scale
(2912px wide) so Substack's downscale to its 1456px column stays sharp. The header row
gets a grey fill, rows zebra-stripe, inline code gets a monospace face and a tint, and
column widths are shared in proportion to content so a label column stays narrow while a
prose column gets the room.

This is the one feature that needs Pillow. Without it the table is skipped with a warning
and the rest of the post publishes normally.

## Not Supported

**Raw HTML.** Substack renders it as literal visible text. A `<video controls src="...">`
line published the tag itself onto the page, right under Substack's own player. Any line
starting with an HTML tag is now skipped with a warning. HTML inside a fenced code block
is still a code block, which is correct.

`render`, `push`, `update`, and `audit` name each of these, with the first few examples from your file.

| Publishes as typed | Write this instead |
|---|---|
| `~~struck~~`, `==marked==`, footnotes | Add them in Substack's editor. |
| `[[wiki links]]`, `[text][ref]`, `![][image1]`, a plain `https://` address | `[words](address)` |
| `%%comments%%`, `<!-- comments -->`, `<kbd>`, `<aside>` | Delete them. |
| `> [!note]` labels, `^block-ids`, `{#heading-ids}`, `#tags` | Delete them. |
| `$formulas$` | Use a picture, or the formula block in the editor. |
| A backslash at the end of a line | Delete it. |
| `- [ ]` task boxes | Use a plain list. |

| Changes shape | Write this instead |
|---|---|
| Lines that open with a bullet symbol, or with `:` | Open each line with a hyphen. |
| Code between `~~~` lines, or code that is only indented | Use three backticks. |
| Table rows with no `\|` at the start | Open and close each row with `\|`. |
| List items on more than one line | Keep each item on one line. |
| Nested lists | The items move up to the main level, so split the list. |
| An image inside a sentence | Put it on a line of its own. |
| `---` directly under text | It makes a line. Use `##` for a heading. |
| `1.` again after an empty line | The count starts again, so remove the empty line. |

**Buttons, subscribe widgets, and embeds.** These are editor-native blocks. Put them in a saved
post template and the tool will wrap every push in it, or create them once in the editor and let
`update` preserve them.

**The paywall.** Only Substack's editor can make one. A paywall line in a file stops `push` and `update`
until the post on Substack has the paywall. In the editor, put the cursor where the free part ends, open **More** in the
toolbar and choose **Paywall**.

## Blocks Only Substack's Editor Can Make

Uploaded video, YouTube embeds, Twitter embeds, callouts, pullquotes, and post embeds
have no markdown form. They are not lost.

`pull` writes each one as an HTML comment, which marks its place in the file:

```markdown
<!-- substack node not representable in markdown: youtube2 -->
```

`update` takes the real blocks from the live body and puts each one back where its comment
stands. Move the comment to move the block. The comment is never published.

When you delete the comment, `update` stops and asks what you want. Add `--drop-block video` to take that
block out of the post, or put the comment back to keep it. `--no-preserve` drops every such block except the
paywall.

`audit` counts the blocks and tells you which will be preserved. It fails when a block sits
inside a quote or a list, and when a comment has no matching block on the live page. `push` and `update` stop
there too, until you delete the comment or add the `--drop-block` flag from the message.

A pullquote comes down as a plain quote, and it goes back as a pullquote after you edit its words.

## Round Trip

`pull` converts each block back right after it writes it, and compares the result with the post: words,
bold, italic, code and links. It puts a backslash in front of a mark that would read as Markdown. The test
suite puts each punctuation mark in 19 places of 14 kinds of text, and repeats the check on random posts.

A block that does not come back whole is named by `pull`. Examples are struck words, footnotes, line breaks
and nested lists. `update` keeps such a block while you leave its lines alone, and stops when you edit them.
Change that block in Substack's editor, then pull again.
