"""Every test keeps its saved copies of posts in a temporary folder."""
import pytest


@pytest.fixture(autouse=True)
def private_state(tmp_path_factory, monkeypatch):
    folder = tmp_path_factory.mktemp("state") / "bases"
    monkeypatch.setenv("SUBSTACK_STATE_DIR", str(folder))
    return folder
