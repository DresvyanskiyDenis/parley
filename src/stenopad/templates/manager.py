from __future__ import annotations

from pathlib import Path

from typing import List
from stenopad.models.messages import Template
from stenopad.storage.db import Database


class TemplateProtected(Exception):
    pass


class TemplateManager:
    def __init__(self, db: Database) -> None:
        self.db = db

    async def list(self) -> list[Template]:
        assert self.db.conn is not None
        cursor = await self.db.conn.execute(
            "SELECT template_id, name, description, language, system_prompt, model_id, backend, is_builtin "
            "FROM templates ORDER BY is_builtin DESC, name ASC"
        )
        rows = await cursor.fetchall()
        templates = []
        for row in rows:
            templates.append(
                Template(
                    id=row[0],
                    name=row[1],
                    description=row[2] or "",
                    language=row[3] or "en",
                    system_prompt=row[4],
                    model_id=row[5],
                    backend=row[6],
                    is_builtin=bool(row[7]),
                )
            )
        return templates

    async def get(self, id: str) -> Template | None:
        assert self.db.conn is not None
        cursor = await self.db.conn.execute(
            "SELECT template_id, name, description, language, system_prompt, model_id, backend, is_builtin "
            "FROM templates WHERE template_id = ?",
            (id,),
        )
        row = await cursor.fetchone()
        if not row:
            return None
        return Template(
            id=row[0],
            name=row[1],
            description=row[2] or "",
            language=row[3] or "en",
            system_prompt=row[4],
            model_id=row[5],
            backend=row[6],
            is_builtin=bool(row[7]),
        )

    async def save(self, t: Template) -> None:
        assert self.db.conn is not None
        existing = await self.get(t.id)
        is_builtin = existing.is_builtin if existing else t.is_builtin

        from datetime import UTC, datetime

        now = datetime.now(UTC).isoformat()

        await self.db.conn.execute(
            """
            INSERT INTO templates (template_id, name, description, language, system_prompt, model_id, backend, is_builtin, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(template_id) DO UPDATE SET
                name = excluded.name,
                description = excluded.description,
                language = excluded.language,
                system_prompt = excluded.system_prompt,
                model_id = excluded.model_id,
                backend = excluded.backend,
                is_builtin = excluded.is_builtin,
                updated_at = excluded.updated_at
            """,
            (
                t.id,
                t.name,
                t.description,
                t.language,
                t.system_prompt,
                t.model_id,
                t.backend,
                1 if is_builtin else 0,
                now,
                now,
            ),
        )
        await self.db.conn.commit()

    async def delete(self, id: str) -> None:
        assert self.db.conn is not None
        await self.db.conn.execute("DELETE FROM templates WHERE template_id = ?", (id,))
        await self.db.conn.commit()

    async def reset_builtins(self) -> int:
        defaults_dir = Path(__file__).parent / "defaults"
        count = 0
        for md_file in defaults_dir.glob("*.md"):
            template = _parse_template_file(md_file)
            await self.save(template)
            count += 1
        return count

    async def reconcile_builtins(self) -> int:
        """Drop any built-in template whose id is no longer in defaults/, then
        re-seed the current set. Custom (user-saved) templates are untouched.

        Why: when the app updates and the built-in template list shrinks
        (e.g. 5 → 2), the previous built-ins persist in the user's DB. This
        keeps the built-in set in sync with the bundled defaults on every
        bootstrap.
        """
        assert self.db.conn is not None
        defaults_dir = Path(__file__).parent / "defaults"
        current_ids = {_parse_template_file(p).id for p in defaults_dir.glob("*.md")}
        if not current_ids:
            return 0
        placeholders = ",".join("?" for _ in current_ids)
        await self.db.conn.execute(
            f"DELETE FROM templates WHERE is_builtin = 1 AND template_id NOT IN ({placeholders})",
            tuple(current_ids),
        )
        await self.db.conn.commit()
        return await self.reset_builtins()

    async def seed_builtins_if_empty(self) -> int:
        assert self.db.conn is not None
        cursor = await self.db.conn.execute("SELECT COUNT(*) FROM templates")
        row = await cursor.fetchone()
        if row and row[0] > 0:
            return 0
        return await self.reset_builtins()

    # Aliases used by sidecar handlers.
    async def list_templates(self) -> List[Template]:
        return await self.list()

    async def get_template(self, id: str) -> Template | None:
        return await self.get(id)

    async def save_template(self, t: Template) -> None:
        await self.save(t)

    async def delete_template(self, id: str) -> None:
        await self.delete(id)

    async def reset_templates(self) -> int:
        return await self.reset_builtins()


def _parse_frontmatter(text: str) -> dict[str, str | bool | None]:
    lines = text.split("\n")
    if not lines or lines[0].strip() != "---":
        return {}

    frontmatter: dict[str, str | bool | None] = {}
    in_frontmatter = False

    for _i, line in enumerate(lines[1:], start=1):
        if line.strip() == "---":
            break
        if not in_frontmatter:
            in_frontmatter = True

        if ":" not in line:
            continue

        key, _, value = line.partition(":")
        key = key.strip()
        value = value.strip()

        if value == "null":
            frontmatter[key] = None
        elif value == "true":
            frontmatter[key] = True
        elif value == "false":
            frontmatter[key] = False
        elif value.startswith('"') and value.endswith('"'):
            frontmatter[key] = value[1:-1]
        elif value.startswith("'") and value.endswith("'"):
            frontmatter[key] = value[1:-1]
        else:
            frontmatter[key] = value

    return frontmatter


def _parse_template_file(path: Path) -> Template:
    text = path.read_text(encoding="utf-8")
    lines = text.split("\n")

    if lines[0].strip() == "---":
        end_idx = -1
        for i, line in enumerate(lines[1:], start=1):
            if line.strip() == "---":
                end_idx = i
                break

        if end_idx > 0:
            fm_text = "\n".join(lines[1:end_idx])
            body = "\n".join(lines[end_idx + 1 :]).strip()
            fm = _parse_frontmatter("---\n" + fm_text + "\n---")
        else:
            fm = {}
            body = text
    else:
        fm = {}
        body = text

    model_id_val = fm.get("model_id")
    model_id: str | None = model_id_val if isinstance(model_id_val, str) else None

    return Template(
        id=str(fm.get("id", path.stem)),
        name=str(fm.get("name", path.stem)),
        description=str(fm.get("description", "")),
        language=str(fm.get("language", "en")),
        system_prompt=body,
        model_id=model_id,
        is_builtin=bool(fm.get("is_builtin", False)),
    )


async def bootstrap_templates(db: Database) -> None:
    manager = TemplateManager(db)
    # reconcile_builtins both seeds an empty DB and prunes outdated built-ins
    # left behind by previous app versions. Cheap to run on every startup.
    await manager.reconcile_builtins()
