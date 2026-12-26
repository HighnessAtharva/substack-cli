"""Subscribers get a post once. Every path that could send a second email stops first."""
import http.client
import io
import urllib.error

import pytest
from test_safety import call, doc, para, refused
from test_threeway import Post

from substack_cli import api, gate
from substack_cli.errors import CLIError

AT = "2999-01-09T09:00:00Z"
SENT = "2026-01-01T00:00:00Z"
PENDING = [{"trigger_at": "2998-01-01T09:00:00Z"}]


def draft(**fields):
    return Post(staging=doc(para("One.")), published=False, **fields)


def pending(client):
    client.get = lambda path, hub=False: PENDING
    return client


def test_schedule_after_unpublish_sends_no_second_email():
    client = Post(doc(para("One.")), email_sent_at=SENT)
    call(client, "unpublish", 555, "--yes")
    client.writes = []
    message = refused(client, "schedule", 555, "--at", AT)
    assert SENT in message and "--resend-email" in message and "--no-email" in message


@pytest.mark.parametrize("flag, audience", [("--resend-email", "everyone"), ("--no-email", None)])
def test_schedule_of_an_emailed_post_goes_on_with_a_choice(flag, audience):
    client = draft(email_sent_at=SENT)
    call(client, "schedule", 555, "--at", AT, flag)
    assert client.writes[-1][2]["email_audience"] == audience


def test_a_first_email_needs_no_flag_to_schedule():
    client = draft()
    call(client, "schedule", 555, "--at", AT)
    assert client.writes[-1][2]["email_audience"] == "everyone"


def test_schedule_stops_when_substack_does_not_say_whether_an_email_went_out():
    client = draft()
    del client.record["email_sent_at"]
    assert "email_sent_at" in refused(client, "schedule", 555, "--at", AT)


def test_schedule_reads_the_post_again():
    client = draft()
    client.during = {1: lambda record: record.update(email_sent_at=SENT)}
    assert "changed" in refused(client, "schedule", 555, "--at", AT)


def test_a_second_release_never_joins_the_first():
    assert "unschedule" in refused(pending(draft()), "schedule", 555, "--at", AT)


@pytest.mark.parametrize("flags", [[], ["--no-email"], ["--resend-email"]])
def test_publish_stops_while_a_release_waits(flags):
    assert "unschedule" in refused(pending(draft()), "publish", 555, "--yes", *flags)


def test_unpublish_stops_while_a_release_waits():
    client = pending(Post(doc(para("One.")), email_sent_at=SENT))
    assert "unschedule" in refused(client, "unpublish", 555, "--yes")


@pytest.mark.parametrize("name, argv", [("publish", ["--yes"]), ("unpublish", ["--yes"])])
def test_an_unknown_release_is_said_out_loud(name, argv, capsys):
    client = draft() if name == "publish" else Post(doc(para("One.")), email_sent_at=SENT)
    client.config.hub_session_token = None
    call(client, name, 555, *argv)
    assert "could not check for a scheduled release" in capsys.readouterr().out


# ---------------- a lost answer ----------------

class Line:
    """The network. Each call takes the next answer."""

    def __init__(self, monkeypatch, *answers):
        self.answers, self.calls = list(answers), 0
        monkeypatch.setattr(api.urllib.request, "urlopen", self)
        monkeypatch.setattr(api.time, "sleep", lambda seconds: None)

    def __call__(self, request, timeout):
        self.calls += 1
        answer = self.answers.pop(0)
        if isinstance(answer, int):
            raise urllib.error.HTTPError(request.full_url, answer, "", {}, io.BytesIO(b""))
        if isinstance(answer, Exception):
            raise answer
        return io.BytesIO(answer)


@pytest.fixture()
def client():
    class Config:
        base = publication_url = "https://x.substack.com"
        session_token = hub_session_token = "t"
    return api.Client(Config())


LOST = [502, urllib.error.URLError("reset"), TimeoutError("timed out"),
        http.client.RemoteDisconnected("closed")]


@pytest.mark.parametrize("answer", LOST, ids=["502", "reset", "timeout", "closed"])
@pytest.mark.parametrize("path", ["/drafts/555/publish", "/drafts/555/scheduled_release"])
def test_a_lost_answer_never_sends_the_email_again(client, monkeypatch, path, answer):
    line = Line(monkeypatch, answer, b"{}")
    gate.allow(client, gate.Step("POST", path, {"send": True}, "release" in path))
    with pytest.raises(CLIError, match="may have carried it out"):
        client.post(path, {"send": True}, hub="release" in path)
    assert line.calls == 1


@pytest.mark.parametrize("method, path, answer", [
    ("GET", "/drafts/555", 502), ("PUT", "/drafts/555", 502), ("POST", "/image", 502),
    ("POST", "/drafts", 429), ("GET", "/drafts/555", TimeoutError("slow"))])
def test_a_harmless_request_is_tried_again(client, monkeypatch, method, path, answer):
    line = Line(monkeypatch, answer, b"{}")
    if method != "GET":
        gate.allow(client, gate.Step(method, path, {}))
    assert client.request(method, path, None if method == "GET" else {}) == {}
    assert line.calls == 2
