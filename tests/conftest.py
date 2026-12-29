import pytest


@pytest.fixture(autouse=True)
def test_users(monkeypatch):
    monkeypatch.setenv(
        "AUTH_TOKENS",
        "t-ravi:ravi:responder,t-meera:meera:approver,t-arun:arun:approver",
    )