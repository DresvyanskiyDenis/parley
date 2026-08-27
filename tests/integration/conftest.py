"""Integration test fixtures for sidecar IPC tests."""

from __future__ import annotations

import pytest

from stenopad.storage.db import Database


@pytest.fixture
async def tmp_db() -> Database:
    """Create an in-memory database for testing."""
    db = Database(":memory:")
    await db.connect()
    await db.apply_schema()
    yield db
    await db.close()
