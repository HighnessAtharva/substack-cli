"""The safety table has to match the parser, the docs and the tests that prove it."""
import argparse
import re
from pathlib import Path

from substack_cli import cli
from substack_cli.effects import COMMANDS, EFFECTS, markdown_table

ROOT = Path(__file__).resolve().parent.parent


def parsers():
    actions = cli.build_parser()._actions
    return next(a for a in actions if isinstance(a, argparse._SubParsersAction)).choices


def test_every_command_has_a_row():
    assert set(COMMANDS) == set(parsers()) and len(COMMANDS) == 21


def test_the_asks_column_names_every_confirmation_flag():
    for name, parser in parsers().items():
        flags = {flag for action in parser._actions for flag in action.option_strings}
        for flag in ("--yes", "--accept-losses", "--force", "--make-free", "--resend-email"):
            assert (flag in flags) == (flag in COMMANDS[name]["asks"]), (name, flag)


def test_every_row_names_tests_that_exist():
    source = "\n".join(p.read_text(encoding="utf-8") for p in ROOT.glob("tests/test_*.py"))
    written = set(re.findall(r"^def (test_\w+)", source, re.M))
    for name, row in COMMANDS.items():
        assert row["tests"] and set(row["tests"]) <= written, name


def test_the_docs_carry_the_same_table():
    assert markdown_table() in (ROOT / "docs" / "commands.md").read_text(encoding="utf-8")


def test_the_effect_agrees_with_the_columns():
    for name, row in COMMANDS.items():
        public = row["live"].startswith(("Yes", "Only"))
        reaches = row["readers"].startswith("Yes")
        assert row["effect"] in EFFECTS, name
        assert reaches == (row["effect"] == "reaches_subscribers"), name
        if not reaches:
            assert public == (row["effect"] == "changes_live_page"), name
