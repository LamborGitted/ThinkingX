"""SQLite snapshots. Read, check and replace under one write transaction."""
from errno import EACCES, EAGAIN, EWOULDBLOCK
import json
import os
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import contextmanager, closing
from pathlib import Path

from fastapi import HTTPException

from contracts.models import Exploration, WireModel
from research.conditions import ConditionImpact
from research.next_steps import build_next_step_cards


class StoredConditionAnalysis(WireModel):
    impact: ConditionImpact
    condition_review_ids: set[str]


def database_path() -> Path:
    return Path(os.getenv("PRISM_DB_PATH") or ".local/prism.sqlite3").resolve()


@contextmanager
def own_database() -> Iterator[None]:
    path = database_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = path.with_name(path.name + ".prism.lock")
    # Leave the lock file in place so every process opens the same lock.
    with lock_path.open("a+b") as lock:
        try:
            if os.name == "nt":
                import msvcrt

                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            if exc.errno not in {EACCES, EAGAIN, EWOULDBLOCK}:
                raise
            raise RuntimeError(f"数据库已有 Prism API 在使用：{path}") from exc
        yield


@contextmanager
def connection() -> Iterator[sqlite3.Connection]:
    path = database_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=5)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS explorations (id TEXT PRIMARY KEY, snapshot TEXT NOT NULL)")
        db.execute(
            "CREATE TABLE IF NOT EXISTS condition_impacts "
            "(exploration_id TEXT PRIMARY KEY, condition_version INTEGER NOT NULL, impact TEXT NOT NULL)"
        )
        db.execute(
            "CREATE TABLE IF NOT EXISTS proactive_requests ("
            "exploration_id TEXT NOT NULL, request_id TEXT NOT NULL, PRIMARY KEY (exploration_id, request_id))"
        )
        yield db


def save_new(snapshot: Exploration) -> None:
    with connection() as db:
        db.execute("INSERT INTO explorations VALUES (?, ?)", (snapshot.id, snapshot.model_dump_json()))


def read(db: sqlite3.Connection, exploration_id: str) -> Exploration:
    row = db.execute("SELECT snapshot FROM explorations WHERE id=?", (exploration_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "未找到这次探索")
    snapshot = Exploration.model_validate_json(row[0])
    if snapshot.next_step_cards is None:
        analysis = read_condition_analysis(db, exploration_id, snapshot.condition_version)
        snapshot.next_step_cards = build_next_step_cards(snapshot, analysis.impact if analysis else None)
    return snapshot


def load(exploration_id: str) -> Exploration:
    with connection() as db:
        return read(db, exploration_id)


def load_condition_analysis(exploration_id: str, condition_version: int) -> StoredConditionAnalysis | None:
    with connection() as db:
        return read_condition_analysis(db, exploration_id, condition_version)


def read_condition_analysis(
    db: sqlite3.Connection, exploration_id: str, condition_version: int,
) -> StoredConditionAnalysis | None:
    row = db.execute(
        "SELECT impact FROM condition_impacts WHERE exploration_id=? AND condition_version=?",
        (exploration_id, condition_version),
    ).fetchone()
    if row is None:
        return None
    data = json.loads(row[0])
    if "impact" in data:
        return StoredConditionAnalysis.model_validate(data)
    # Earlier records do not identify which flags predated their analysis.
    return StoredConditionAnalysis(impact=ConditionImpact.model_validate(data), condition_review_ids=set())


def update(
    exploration_id: str, change: Callable[[Exploration], None], *, analysis: StoredConditionAnalysis | None = None,
) -> Exploration:
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        snapshot = read(db, exploration_id)
        change(snapshot)
        write_snapshot(db, snapshot)
        if analysis is not None:
            db.execute(
                "INSERT INTO condition_impacts VALUES (?, ?, ?) ON CONFLICT(exploration_id) DO UPDATE SET "
                "condition_version=excluded.condition_version, impact=excluded.impact",
                (exploration_id, snapshot.condition_version, analysis.model_dump_json()),
            )
        return snapshot


def write_snapshot(db: sqlite3.Connection, snapshot: Exploration) -> None:
    db.execute("UPDATE explorations SET snapshot=? WHERE id=?", (snapshot.model_dump_json(), snapshot.id))


def has_proactive_request(db: sqlite3.Connection, exploration_id: str, request_id: str) -> bool:
    return db.execute(
        "SELECT 1 FROM proactive_requests WHERE exploration_id=? AND request_id=?",
        (exploration_id, request_id),
    ).fetchone() is not None


def load_proactive_status(exploration_id: str, request_id: str) -> tuple[Exploration, bool]:
    with connection() as db:
        db.execute("BEGIN")
        return read(db, exploration_id), has_proactive_request(db, exploration_id, request_id)


def start_proactive(
    exploration_id: str,
    request_id: str,
    start: Callable[[Exploration, ConditionImpact | None], bool],
) -> tuple[Exploration, bool]:
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        snapshot = read(db, exploration_id)
        if has_proactive_request(db, exploration_id, request_id):
            return snapshot, False
        analysis = read_condition_analysis(db, exploration_id, snapshot.condition_version)
        started = start(snapshot, analysis.impact if analysis else None)
        db.execute("INSERT INTO proactive_requests VALUES (?, ?)", (exploration_id, request_id))
        if started:
            write_snapshot(db, snapshot)
        return snapshot, started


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
                snapshot.task.phase = None
                snapshot.task.detail = "服务重启中断了补查，可以重新开始。"
                write_snapshot(db, snapshot)
