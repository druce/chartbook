import pytest

from chartbook_deck import commentary


@pytest.fixture(autouse=True)
def no_claude(monkeypatch):
    """No test starts Claude. Tests that need an answer replace this."""
    def refuse(*a, **k):
        raise AssertionError("a test tried to start Claude")
    monkeypatch.setattr(commentary, "ask", refuse)
