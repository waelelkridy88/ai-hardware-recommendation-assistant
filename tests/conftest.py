"""Shared test settings."""

import pytest


@pytest.fixture(autouse=True)
def no_chat_log_in_the_project(monkeypatch):
    """Apps built in tests must never write chat logs into the project folder."""
    monkeypatch.setenv("CHAT_LOG_ENABLED", "0")
