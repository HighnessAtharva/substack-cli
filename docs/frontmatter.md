# Frontmatter

Every post file needs a `title` and a `slug` at the top. The slug is the end of the web address,
and the tool refuses a file without one.

```markdown
---
title: How I Publish From The Terminal
slug: how-i-publish-from-the-terminal
---

The post starts here.
```

Add any of these six optional fields: `subtitle`, `cover`, `audience`, the two search fields and `id`.

```markdown
---
title: How I Publish From The Terminal
subtitle: One command, no web editor, no copy and paste
slug: how-i-publish-from-the-terminal
cover: images/cover.png
audience: everyone
search_engine_title: Publish to Substack from the command line
search_engine_description: A command that turns Markdown into a Substack post.
id: 209491778
---
```

## Eight Fields Reach Substack

Files from another blog often work as they are, because the tool also reads the common names that
other systems use.

| Field | Other names it reads | What it does |
|---|---|---|
| `title` | `seo_title` | The headline. A new draft without one takes the file name. An existing post stops the command, so it never gets renamed by accident. |
| `subtitle` | `seo_description`, `description` | The line under the headline. |
| `slug` | `url_slug` | **Required.** The end of the web address. |
| `cover` | `cover_image`, `image` | The main picture, as a path or a web address. |
| `id` | | The number of the post. The first push writes it for you. |
| `audience` | | `everyone`, `only_paid` or `founding`. A new draft uses it. On an existing post, a different value stops the command. |
| `search_engine_title` | `seo_title` | The title that Google shows. |
| `search_engine_description` | `seo_description` | The text under the title in Google. |

The tool ignores every other field and leaves it in the file. Keep your own tags, dates and
categories there, because they never reach Substack.

Write each field as `name: value`. A long title may also follow `title: >` on indented lines. The tool
skips nested values and lists.

## Quote a Value That Holds a `#`

A `#` with a space in front of it starts a comment, as in all YAML. So `id: 209491778 # my post` reads as
`209491778`. A title needs quotes to keep its number:

```markdown
title: "Weekly Notes #12"
```

Without the quotes, that title reads as `Weekly Notes`. The tool stops when Substack holds the full title,
and tells you when it cuts any other value.

## Substack Invents a Slug When You Skip It

Substack builds a slug from your title and cuts it short. One post called "You Are Giving Your
Agent Feedback Wrong" went live at `you-are-giving-your-agent-feedback`. The address its author
had shared returned a 404 error, and Substack adds no redirect.

So `push` compares your slug with the one on a draft, and writes yours again when they differ. On a live
post, `push` and `update` stop instead, because a new slug moves the address. The same stop
protects a post that subscribers already got by email.

Use lowercase words joined by single hyphens, such as `my-post-url`. Keep it under 60 characters.

## The First Push Writes the `id`

The `id` ties your file to one post. With it, the next push updates the same draft. Without it,
every push makes a new draft.

An `id` must be a plain number, with no space in front of the line. The tool stops on anything else, such as
`id: post 209491778`. It also stops when the closing `---` is missing. A guess could make a second post and
email your readers twice.

- Keep the line when you copy or move the file.
- Delete the line when you delete the draft on Substack. Otherwise the next push looks for a draft
  that is gone.
- Delete the line when you copy a file to start a new post. Otherwise the push overwrites the draft
  of the old one.

## One Cover Fills Two Places

Give the path from the folder of the Markdown file, so the folder can move.

```markdown
cover: images/hero.png
```

The picture uploads once. It becomes the thumbnail in your archive and in shared links. It also
fills the `«COVER»` line of a saved template, if you use one. A web address works too, and the
tool sends it as it is.

A missing cover file stops the command, so a post never goes out without its picture.

## Google Can Show a Different Title

Google cuts a long title at about 60 characters. Set `search_engine_title` when your headline runs
longer, and readers still see the full headline on the post.

Leave the search fields out, and the tool sends nothing for them. A value you typed in the Substack
editor then stays.
