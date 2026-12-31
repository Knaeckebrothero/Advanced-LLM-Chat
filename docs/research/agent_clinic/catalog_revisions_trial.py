#!/usr/bin/env python3
"""
The trial of the history of agents and skills (docs/agent_clinic.md, package 2): the trigger in
catalog_revisions_trial.sql under the app's real functions. Every change has to leave exactly one
revision that equals the row, whoever makes it, and a change of nothing none.

It creates the database <POSTGRES_DB>_revisions_trial and drops it at the end:

    .venv/bin/python docs/research/agent_clinic/catalog_revisions_trial.py

Exit code 0 if every check passed.
"""

import logging
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(PROJECT_ROOT))

from sqlalchemy import create_engine, text  # noqa: E402

from backend import config  # noqa: E402
from backend.database.db import Database  # noqa: E402
from backend.models.catalog import SkillCreate, SkillUpdate  # noqa: E402
from backend.services import skills  # noqa: E402
from backend.services.mcp import store  # noqa: E402

NAME = f"{config.POSTGRES_DB}_revisions_trial"
SQL = Path(__file__).with_suffix(".sql").read_text()


def admin(statement: str) -> None:
    """One statement outside a transaction, on the server's own database."""
    engine = create_engine(
        Database(database="postgres").engine.url, isolation_level="AUTOCOMMIT"
    )
    with engine.connect() as conn:
        conn.execute(text(statement))
    engine.dispose()


def main() -> int:
    logging.disable(logging.WARNING)
    admin(f'DROP DATABASE IF EXISTS "{NAME}"')
    admin(f'CREATE DATABASE "{NAME}"')
    db = Database(database=NAME)
    skills.db = store.db = db
    failed, seen = [], {}

    def run(statement: str, **values):
        with db.connection() as conn:
            result = conn.execute(text(statement), values)
            return [dict(row._mapping) for row in result] if result.returns_rows else []

    def install() -> None:
        with db.connection() as conn:
            for statement in db._split_sql_statements(SQL):
                conn.execute(text(statement))

    def check(label: str, kind: str, item: int, expected: int, **newest) -> None:
        """expected new revisions since the last check, the newest equal to the row as it is now."""
        rows = run(
            "SELECT * FROM catalog_revisions WHERE kind = :kind AND item_id = :item ORDER BY id",
            kind=kind,
            item=item,
        )
        table = {"persona": "personas", "skill": "skills"}[kind]
        now = run(f"SELECT catalog_state(to_jsonb(t)) AS state FROM {table} t WHERE id = :item", item=item)
        new, seen[(kind, item)] = len(rows) - seen.get((kind, item), 0), len(rows)
        same = rows[-1]["state"] == now[0]["state"] if now else rows[-1]["action"] == "delete"
        good = new == expected and same and all(rows[-1][k] == v for k, v in newest.items())
        print("ok  " if good else "FAIL", label)
        if not good:
            failed.append(label)

    try:
        db.init_tables()
        before = db.create_persona({"name": "Before", "system_prompt": "old"})["id"]
        install()
        check("an agent from before gets its first revision", "persona", before, 1, action="first")
        install()
        check("a second start adds nothing", "persona", before, 0)

        skill = skills.create_skill(SkillCreate(name="one", description="d", content="c"))["id"]
        check("create_skill()", "skill", skill, 1, action="create")
        server = store.create_server(
            {"slug": "srv", "name": "Srv", "transport": "http", "url": "https://example.com/mcp"}
        )["id"]
        agent = db.create_persona(
            {"name": "A", "system_prompt": "p", "skills": ["one"], "mcp_servers": ["srv"]}
        )["id"]
        check("create_persona()", "persona", agent, 1, action="create")
        db.update_persona(agent, {"system_prompt": "p2"})
        check("update_persona()", "persona", agent, 1, changed=["system_prompt"])
        db.update_persona(agent, {"system_prompt": "p2"})
        check("the same values again add nothing", "persona", agent, 0)
        db.update_persona(agent, {"sort_order": 5})
        check("another place in the list adds nothing", "persona", agent, 0)

        skills.update_skill(skill, SkillUpdate(name="two"))
        check("a renamed skill: the skill", "skill", skill, 1, changed=["name"])
        check("a renamed skill: the agent", "persona", agent, 1, changed=["skills"])
        skills.delete_skill(skill)
        check("a deleted skill: the skill", "skill", skill, 1, action="delete")
        check("a deleted skill: the agent", "persona", agent, 1, changed=["skills"])
        store.delete_server(server)
        check("a deleted MCP server: the agent", "persona", agent, 1, changed=["mcp_servers"])

        with db.connection() as conn:
            conn.execute(text("SELECT set_config('app.user_id', '7', true)"))
            conn.execute(text("UPDATE personas SET description = 'x' WHERE id = :id"), {"id": agent})
        check("plain SQL, with who did it", "persona", agent, 1, user_id=7)
        db.update_persona(agent, {"description": "y"})
        check("the next transaction doesn't have that user", "persona", agent, 1, user_id=None)

        run("ALTER TABLE personas ADD COLUMN extra BOOLEAN NOT NULL DEFAULT FALSE")
        install()
        added = len(run("SELECT 1 FROM catalog_revisions WHERE kind = 'persona' AND item_id = :id", id=agent))
        good = added == seen[("persona", agent)]
        print("ok  " if good else "FAIL", "a new column of the table adds nothing")
        if not good:
            failed.append("a new column")
        db.delete_persona(agent)
        check("delete_persona()", "persona", agent, 1, action="delete")
    finally:
        db.engine.dispose()
        admin(f'DROP DATABASE IF EXISTS "{NAME}"')
    print(f"{len(failed)} failed")
    return 1 if failed else 0


sys.exit(main())
