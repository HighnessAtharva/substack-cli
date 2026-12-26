"""What each command writes, and what it can do to a live page, to content and to readers.

This table is the one source for every safety statement in the docs and on the website.
A test checks that each command has a row, that `asks` matches the parser, and that each
named test exists.

`effect`   one word from EFFECTS
`live`     what the command can do to a page the public can see
`loses`    content it can remove, on Substack or on this computer
`readers`  whether it can put something in front of subscribers
`asks`     what stands between the command and the effect
`tests`    the tests that prove the row
"""

NEVER = "No"

# The strongest thing a command can do, for a script that sorts commands by risk.
EFFECTS = {
    "read_only": "Reads from Substack or from your files. Substack stays unchanged.",
    "local_setup": "Writes a settings or rules file on your computer. Substack stays unchanged.",
    "changes_draft": "Changes a draft or the staging copy of a post. Readers see no difference.",
    "changes_live_page": "Can change or remove something the public can see. It sends no email.",
    "reaches_subscribers": "Puts content in front of subscribers, by email, in the feed or both.",
}

COMMANDS = {
    "init": {
        "effect": "local_setup",
        "writes": "The config file on this computer, with your login cookie",
        "live": NEVER, "loses": NEVER, "readers": NEVER, "asks": "",
        "caution": "The user runs this alone, because it asks for a login cookie.",
        "tests": ["test_init_and_doctor_write_nothing_to_substack"]},
    "doctor": {
        "effect": "read_only",
        "writes": "Nothing on Substack. It can save two account numbers in the config file",
        "live": NEVER, "loses": NEVER, "readers": NEVER, "asks": "",
        "tests": ["test_init_and_doctor_write_nothing_to_substack"]},
    "list": {
        "effect": "read_only",
        "writes": "Nothing", "live": NEVER, "loses": NEVER, "readers": NEVER, "asks": "",
        "tests": ["test_reading_commands_write_nothing"]},
    "get": {
        "effect": "read_only",
        "writes": "Nothing", "live": NEVER, "loses": NEVER, "readers": NEVER, "asks": "",
        "tests": ["test_reading_commands_write_nothing"]},
    "templates": {
        "effect": "read_only",
        "writes": "Nothing", "live": NEVER, "loses": NEVER, "readers": NEVER, "asks": "",
        "tests": ["test_reading_commands_write_nothing"]},
    "render": {
        "effect": "read_only",
        "writes": "Nothing, or the file you name with --out",
        "live": NEVER, "readers": NEVER, "asks": "",
        "loses": "It replaces the --out file. It refuses to replace its own source",
        "tests": ["test_render_never_writes_over_its_own_source"]},
    "push": {
        "effect": "changes_draft",
        "writes": "A draft, or the staging copy of a live post. It adds `id` to your file",
        "live": NEVER, "readers": "No. A scheduled draft goes out with the new text",
        "loses": "The staging copy. It stops when that would undo a change made on Substack",
        "asks": "--accept-losses to undo work on Substack, --make-free to unlock paid text",
        "caution": "It refuses a changed slug on a live or emailed post. It stops when it would undo "
                   "an edit made on Substack, show paid text for free, or empty the post. It "
                   "stops on a paywall line when Substack has no paywall.",
        "tests": ["test_a_changed_slug_never_moves_a_live_address",
                  "test_push_to_a_live_post_leaves_every_public_field_alone",
                  "test_push_stops_when_staging_holds_what_the_file_lacks",
                  "test_push_stops_after_an_edit_in_the_editor",
                  "test_a_second_file_never_erases_the_first",
                  "test_a_typed_paywall_line_stops_a_new_file_before_the_draft_exists",
                  "test_an_emailed_draft_keeps_its_address",
                  "test_a_read_only_file_stops_before_the_draft_is_created",
                  "test_random_edits_lose_nothing_and_raise_no_false_alarm"]},
    "update": {
        "effect": "changes_live_page",
        "writes": "The staging copy and the live page",
        "live": "Yes. It replaces the title, the subtitle, the body, and a cover or search "
                "field that your file sets",
        "loses": "What you removed from your file, and it lists that. It stops when it would "
                 "undo a change made on Substack, or remove more than half of the post",
        "readers": "No email. Readers of the page see the new text",
        "asks": "--yes, --accept-losses to undo work on Substack, --make-free to unlock paid text",
        "caution": "It compares again right before it writes, and it stops when it would undo an "
                   "edit made on Substack, show paid text for free, or empty the post. It "
                   "stops on a paywall line when Substack has no paywall.",
        "tests": ["test_audit_and_update_name_the_same_loss",
                  "test_update_always_lists_what_it_removes",
                  "test_an_emptied_file_never_blanks_a_post",
                  "test_update_names_staging_edits_it_would_replace",
                  "test_a_changed_slug_never_moves_a_live_address",
                  "test_update_writes_staging_then_republishes_without_sending_email",
                  "test_paid_text_goes_free_only_when_the_flag_names_it",
                  "test_a_typed_paywall_line_never_publishes_paid_text",
                  "test_a_short_paid_sentence_never_goes_free",
                  "test_a_paid_picture_moved_above_the_paywall_stops",
                  "test_update_and_cover_stop_when_the_post_changes_first",
                  "test_random_edits_lose_nothing_and_raise_no_false_alarm"]},
    "audit": {
        "effect": "read_only",
        "writes": "Nothing", "live": NEVER, "loses": NEVER, "readers": NEVER, "asks": "",
        "tests": ["test_reading_commands_write_nothing",
                  "test_audit_and_update_name_the_same_loss"]},
    "cover": {
        "effect": "changes_live_page",
        "writes": "The cover, and the first image in the body",
        "live": "Yes. It changes the image and sends the live text back as it was",
        "loses": "Staging edits that nobody published. It stops and lists them",
        "readers": "No email. Readers of the page see the new image",
        "asks": "--yes, and --accept-losses for staging edits",
        "caution": "Try --dry-run first.",
        "tests": ["test_cover_without_a_hero_never_publishes_staging_edits",
                  "test_cover_sends_the_live_text_every_time",
                  "test_cover_on_a_draft_keeps_the_draft"]},
    "agent": {
        "effect": "local_setup",
        "writes": "A rules file for your coding agent",
        "live": NEVER, "readers": NEVER, "asks": "--force to replace a rules file you edited",
        "loses": "Only with --force, which replaces a rules file you edited",
        "tests": ["test_a_different_existing_skill_is_not_clobbered",
                  "test_agents_md_keeps_the_rules_already_there"]},
    "pull": {
        "effect": "read_only",
        "writes": "Markdown files, images and a private copy of each post on this computer",
        "live": NEVER, "readers": NEVER, "asks": "--force to replace a file",
        "loses": "Only with --force, which replaces a Markdown file. It names what Markdown "
                 "cannot hold",
        "tests": ["test_pull_leaves_a_marker_for_each_widget_and_button",
                  "test_pull_says_when_it_stops_before_the_last_post",
                  "test_pull_names_what_markdown_cannot_hold",
                  "test_every_mark_in_every_place_reads_back",
                  "test_random_posts_survive_a_pull_and_a_typo_fix",
                  "test_pull_keeps_a_file_that_exists",
                  "test_pull_never_writes_over_an_image"]},
    "set": {
        "effect": "changes_live_page",
        "writes": "The draft title, the draft subtitle or the slug",
        "live": "Only --slug, which moves the live address at once",
        "loses": "The old title or subtitle of the draft copy", "readers": NEVER,
        "asks": "--yes for a new slug on a live or emailed post",
        "caution": "A new slug moves a live post, and the old address returns 404.",
        "tests": ["test_set_moves_a_live_address_only_with_yes",
                  "test_set_moves_an_emailed_address_only_with_yes",
                  "test_set_takes_only_a_slug_that_works", "test_set_never_shows_paid_text",
                  "test_set_changes_a_draft_and_a_staging_title_without_asking"]},
    "delete": {
        "effect": "changes_draft",
        "writes": "Deletes a draft", "live": "No. It refuses a live post",
        "loses": "The whole draft, at once, with no undo", "readers": NEVER, "asks": "",
        "caution": "It acts at once, with no undo. It refuses a live post.",
        "tests": ["test_delete_refuses_a_live_post",
                  "test_delete_publish_and_unpublish_read_again"]},
    "publish": {
        "effect": "reaches_subscribers",
        "writes": "The live page", "live": "Yes. It makes a draft public",
        "loses": NEVER, "readers": "Yes. It emails subscribers unless you add --no-email. It never emails "
                   "the same post twice by itself",
        "asks": "--yes, and --resend-email for a second email",
        "caution": "It emails subscribers unless --no-email is set or they already got the post. "
                   "It refuses a live post. Ask first, every time.",
        "tests": ["test_publish_refuses_a_live_post", "test_publish_needs_yes",
                  "test_publishing_again_after_an_email_sends_none",
                  "test_a_second_email_needs_its_own_flag",
                  "test_publish_stops_while_a_release_waits"]},
    "unpublish": {
        "effect": "changes_live_page",
        "writes": "The status of the post", "live": "Yes. The address returns 404",
        "loses": "Live words that the staging copy lacks. It stops and lists them",
        "readers": NEVER, "asks": "--yes, and --accept-losses for live words",
        "caution": "The public address starts to return 404.",
        "tests": ["test_unpublish_stops_when_the_draft_copy_lacks_live_words"]},
    "schedule": {
        "effect": "reaches_subscribers",
        "writes": "A release time on Substack",
        "live": "Yes, at the time you set. It refuses a live post and a past time",
        "loses": NEVER,
        "readers": "Yes, at the time you set. It asks Substack to email the audience of the draft, "
                   "unless you add --no-email. It refuses to email the same post twice",
        "asks": "--resend-email for a second email. Otherwise it acts at once",
        "caution": "It acts at once. The post goes out at the set time and emails subscribers "
                   "unless --no-email is set. It refuses a second email for the same post.",
        "tests": ["test_schedule_follows_the_audience_of_the_draft",
                  "test_schedule_stops_when_the_flag_and_the_draft_differ",
                  "test_schedule_refuses_a_past_time", "test_schedule_accepts_a_future_time",
                  "test_schedule_refuses_a_live_post",
                  "test_schedule_after_unpublish_sends_no_second_email",
                  "test_a_second_release_never_joins_the_first"]},
    "unschedule": {
        "effect": "changes_draft",
        "writes": "Removes the release time", "live": NEVER,
        "loses": "The release time", "readers": NEVER, "asks": "",
        "caution": "It cancels the release at once.",
        "tests": ["test_unschedule_touches_only_the_release"]},
    "note": {
        "effect": "reaches_subscribers",
        "writes": "A public Note", "live": "Yes. The Note is public at once",
        "loses": NEVER, "readers": "Yes. The Note goes to the feed at once", "asks": "",
        "caution": "It posts at once. Preview it with --dry-run.",
        "tests": ["test_note_dry_run_posts_nothing"]},
    "note-delete": {
        "effect": "changes_live_page",
        "writes": "Deletes a Note", "live": "Yes. The Note disappears",
        "loses": "The Note, at once, with no undo", "readers": NEVER, "asks": "",
        "caution": "It deletes the Note at once, with no undo.",
        "tests": ["test_note_delete_removes_one_note"]},
    "sitemap": {
        "effect": "read_only",
        "writes": "Nothing, or the file you name with --out",
        "live": NEVER, "loses": "It replaces the --out file", "readers": NEVER, "asks": "",
        "tests": ["test_sitemap_writes_only_its_own_file"]},
}


def markdown_table():
    """The table for docs/commands.md."""
    rows = ["| Command | Writes | Changes a live page | Can lose content | Reaches readers "
            "| Asks for |", "|---|---|---|---|---|---|"]
    for name, row in COMMANDS.items():
        cells = [f"`{name}`", row["writes"], row["live"], row["loses"], row["readers"],
                 row["asks"] or "Nothing"]
        rows.append("| " + " | ".join(cells) + " |")
    return "\n".join(rows)
