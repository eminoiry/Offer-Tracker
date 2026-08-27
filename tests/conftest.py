"""Shared fixtures: dispose SQLite engine after each test to avoid ResourceWarning."""

import pytest

from core.db import dispose_db


@pytest.fixture(autouse=True)
def _cleanup_db():
    yield
    dispose_db()

