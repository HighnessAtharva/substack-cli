"""The tool names its author where a person reads, and nowhere a program reads."""
import json

import pytest
from test_markers import FakeClient, doc, paragraph, run, write

from substack_cli import __version__, agent, cli


def test_version_keeps_its_first_line_and_adds_the_credit(capsys):
    with pytest.raises(SystemExit):
        cli.main(["--version"])
    assert capsys.readouterr().out.splitlines() == [f"substack-cli {__version__}", cli.CREDIT]


def test_help_ends_with_the_credit():
    assert cli.build_parser().format_help().rstrip().splitlines()[-1] == cli.CREDIT


@pytest.mark.parametrize("target", sorted(agent.TARGETS))
def test_every_installed_instruction_file_names_the_author(target):
    assert agent.render(target).count("https://atharvashah.com") == 1


def test_json_and_posts_carry_no_credit(tmp_path, capsys):
    client = FakeClient(doc(paragraph("One.")))
    path = write(tmp_path, "One.")
    run(client, "audit", path, "--json")
    cli.cmd_get(client, cli.build_parser().parse_args(["get", "555", "--json"]))
    run(None, "render", path)
    run(client, "update", path, "--yes")
    run(client, "push", path)
    assert "atharvashah" not in capsys.readouterr().out
    assert "atharvashah" not in json.dumps(client.sent)


def test_doctor_ends_with_the_credit(capsys):
    client = FakeClient(None)
    client.config.hub_session_token = None
    client.whoami = lambda: (1, 2)
    client.publication = lambda: {"name": "X"}
    client.posts = lambda published=False, limit=50: []
    cli.cmd_doctor(client, None)
    assert capsys.readouterr().out.splitlines()[-1] == cli.CREDIT
