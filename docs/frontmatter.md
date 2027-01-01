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

Six more fields are optional. This file uses all of them.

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
| `title` | `seo_title` | The headline. Without one, the tool uses the file name. |
| `subtitle` | `seo_description`, `description` | The line under the headline. |
| `slug` | `url_slug` | **Required.** The end of the web address. |
| `cover` | `cover_image`, `image` | The main picture, as a path or a web address. |
| `id` | | The number of the post. The first push writes it for you. |
| `audience` | | `everyone`, `only_paid` or `only_founding`. Only a new draft reads it. |
| `search_engine_title` | `seo_title` | The title that Google shows. |
| `search_engine_description` | `seo_description` | The text under the title in Google. |

The tool ignores every other field and leaves it in the file. Keep your own tags, dates and
categories there, because they never reach Substack.

Write each field on one line as `name: value`. The tool skips nested values and lists.

## Substack Invents a Slug When You Skip It

Substack builds a slug from your title and cuts it short. One post called "You Are Giving Your
Agent Feedback Wrong" went live at `you-are-giving-your-agent-feedback`. The address its author
had shared returned a 404 error, and Substack adds no redirect.

So `push` and `update` read your slug, compare it with the one on Substack, and write yours again
when they differ. A line such as `Substack set the slug to ...` means that check did its job.

Use lowercase words joined by single hyphens, such as `my-post-url`. Keep it under 60 characters.

## The First Push Writes the `id`

The `id` ties your file to one post. With it, the next push updates the same draft. Without it,
every push makes a new draft.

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
