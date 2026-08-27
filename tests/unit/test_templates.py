from __future__ import annotations

import tempfile
from pathlib import Path

import pytest

from stenopad.models.messages import Template
from stenopad.storage.db import Database
from stenopad.templates import TemplateManager
from stenopad.templates.manager import _parse_frontmatter


@pytest.fixture
async def db():
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = Path(f.name)

    database = Database(db_path)
    await database.connect()
    await database.apply_schema()
    yield database
    await database.close()
    db_path.unlink()


BUILTIN_COUNT = 2
BUILTIN_IDS = {"standard-minutes", "action-items-only"}


@pytest.mark.asyncio
async def test_seed_builtins_if_empty(db):
    manager = TemplateManager(db)
    count = await manager.seed_builtins_if_empty()

    assert count == BUILTIN_COUNT

    templates = await manager.list()
    assert len(templates) == BUILTIN_COUNT
    assert all(t.is_builtin for t in templates)


@pytest.mark.asyncio
async def test_seed_builtins_only_once(db):
    manager = TemplateManager(db)
    count1 = await manager.seed_builtins_if_empty()
    assert count1 == BUILTIN_COUNT

    count2 = await manager.seed_builtins_if_empty()
    assert count2 == 0

    templates = await manager.list()
    assert len(templates) == BUILTIN_COUNT


@pytest.mark.asyncio
async def test_list_templates(db):
    manager = TemplateManager(db)
    await manager.seed_builtins_if_empty()

    templates = await manager.list()
    assert len(templates) == BUILTIN_COUNT
    assert all(t.is_builtin for t in templates)

    ids = {t.id for t in templates}
    assert ids == BUILTIN_IDS


@pytest.mark.asyncio
async def test_save_user_template(db):
    manager = TemplateManager(db)
    await manager.seed_builtins_if_empty()

    user_template = Template(
        id="my-custom",
        name="My Custom Template",
        description="A user-created template",
        language="en",
        system_prompt="Custom prompt: {{transcript}}",
        model_id="qwen2.5:7b",
        is_builtin=False,
    )

    await manager.save(user_template)

    templates = await manager.list()
    assert len(templates) == BUILTIN_COUNT + 1

    retrieved = await manager.get("my-custom")
    assert retrieved is not None
    assert retrieved.name == "My Custom Template"
    assert retrieved.is_builtin is False


@pytest.mark.asyncio
async def test_delete_builtin_allowed(db):
    """Built-ins are user-editable per UX decision (2026-05-18) — delete must succeed."""
    manager = TemplateManager(db)
    await manager.seed_builtins_if_empty()

    await manager.delete("standard-minutes")

    assert await manager.get("standard-minutes") is None
    assert len(await manager.list()) == BUILTIN_COUNT - 1


@pytest.mark.asyncio
async def test_delete_user_template(db):
    manager = TemplateManager(db)
    await manager.seed_builtins_if_empty()

    user_template = Template(
        id="my-custom",
        name="My Custom Template",
        description="A user-created template",
        language="en",
        system_prompt="Custom prompt: {{transcript}}",
        is_builtin=False,
    )
    await manager.save(user_template)
    assert len(await manager.list()) == BUILTIN_COUNT + 1

    await manager.delete("my-custom")
    assert len(await manager.list()) == BUILTIN_COUNT

    retrieved = await manager.get("my-custom")
    assert retrieved is None


@pytest.mark.asyncio
async def test_reset_builtins(db):
    manager = TemplateManager(db)
    await manager.seed_builtins_if_empty()

    templates = await manager.list()
    original_builtin = next(t for t in templates if t.id == "standard-minutes")

    modified = Template(
        id="standard-minutes",
        name="Modified Name",
        description=original_builtin.description,
        language=original_builtin.language,
        system_prompt="Modified body",
        is_builtin=True,
    )
    await manager.save(modified)

    retrieved = await manager.get("standard-minutes")
    assert retrieved is not None
    assert retrieved.name == "Modified Name"
    assert retrieved.system_prompt == "Modified body"

    count = await manager.reset_builtins()
    assert count == BUILTIN_COUNT

    reset_template = await manager.get("standard-minutes")
    assert reset_template is not None
    assert reset_template.name == "Standard minutes"


def test_parse_frontmatter_null():
    text = """---
id: test
model_id: null
---"""
    fm = _parse_frontmatter(text)
    assert fm["id"] == "test"
    assert fm["model_id"] is None


def test_parse_frontmatter_bool():
    text = """---
is_builtin: true
is_draft: false
---"""
    fm = _parse_frontmatter(text)
    assert fm["is_builtin"] is True
    assert fm["is_draft"] is False


def test_parse_frontmatter_quoted_string():
    text = """---
name: "My Template"
description: 'Another one'
---"""
    fm = _parse_frontmatter(text)
    assert fm["name"] == "My Template"
    assert fm["description"] == "Another one"


def test_parse_frontmatter_plain_string():
    text = """---
language: en
model_id: qwen2.5:7b
---"""
    fm = _parse_frontmatter(text)
    assert fm["language"] == "en"
    assert fm["model_id"] == "qwen2.5:7b"
