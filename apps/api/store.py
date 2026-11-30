"""SQLite snapshots. Read, check and replace under one write transaction."""
import os
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import contextmanager, closing
from pathlib import Path

from fastapi import HTTPException

from contracts.models import Exploration
from research.conditions import ConditionImpact


@contextmanager
def connection() -> Iterator[sqlite3.Connection]:
    path = Path(os.getenv("PRISM_DB_PATH") or ".local/prism.sqlite3")
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=5)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS explorations (id TEXT PRIMARY KEY, snapshot TEXT NOT NULL)")
        db.execute(
            "CREATE TABLE IF NOT EXISTS condition_impacts "
            "(exploration_id TEXT PRIMARY KEY, condition_version INTEGER NOT NULL, impact TEXT NOT NULL)"
        )
        yield db


def save_new(snapshot: Exploration) -> None:
    with connection() as db:
        db.execute("INSERT INTO explorations VALUES (?, ?)", (snapshot.id, snapshot.model_dump_json()))


def read(db: sqlite3.Connection, exploration_id: str) -> Exploration:
    row = db.execute("SELECT snapshot FROM explorations WHERE id=?", (exploration_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "未找到这次探索")
    return Exploration.model_validate_json(row[0])


def load(exploration_id: str) -> Exploration:
    with connection() as db:
        return read(db, exploration_id)


def load_condition_impact(exploration_id: str, condition_version: int) -> ConditionImpact | None:
    with connection() as db:
        row = db.execute(
            "SELECT impact FROM condition_impacts WHERE exploration_id=? AND condition_version=?",
            (exploration_id, condition_version),
        ).fetchone()
        return ConditionImpact.model_validate_json(row[0]) if row else None


def update(
    exploration_id: str, change: Callable[[Exploration], None], *, condition_impact: ConditionImpact | None = None,
) -> Exploration:
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        snapshot = read(db, exploration_id)
        change(snapshot)
        db.execute("UPDATE explorations SET snapshot=? WHERE id=?", (snapshot.model_dump_json(), exploration_id))
        if condition_impact is not None:
            db.execute(
                "INSERT INTO condition_impacts VALUES (?, ?, ?) ON CONFLICT(exploration_id) DO UPDATE SET "
                "condition_version=excluded.condition_version, impact=excluded.impact",
                (exploration_id, snapshot.condition_version, condition_impact.model_dump_json()),
            )
        return snapshot


def recover_interrupted_tasks() -> None:
    """The local single-worker server owns all background jobs in this database."""
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        rows = db.execute(
            "SELECT snapshot FROM explorations WHERE json_extract(snapshot, '$.task.status') IN ('queued', 'running')"
        ).fetchall()
        for (raw,) in rows:
            snapshot = Exploration.model_validate_json(raw)
            if snapshot.task:
                snapshot.task.status = "failed"
                snapshot.task.detail = "服务重启中断了补查，可以重新开始。"
                db.execute("UPDATE explorations SET snapshot=? WHERE id=?", (snapshot.model_dump_json(), snapshot.id))
