"""Agent state: runs, steps, judgements, proposals, locks, notifications.

Kept apart from storage.Repository (market facts) on purpose: deleting every agent_* table
loses no market history. Both may live in the same SQLite file.
"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterator
from uuid import uuid4

from marketforge.domain import NotFound
from marketforge.language import say
from marketforge.domain.agent_models import (
    AgentRun, AgentStep, Notification, RelevanceAssessment, WatchlistProposal,
)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS agent_runs (id TEXT PRIMARY KEY, started_at TEXT NOT NULL, payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS agent_steps (run_id TEXT NOT NULL, idx INTEGER NOT NULL, payload TEXT NOT NULL, PRIMARY KEY (run_id, idx));
CREATE TABLE IF NOT EXISTS agent_assessments (candidate_id TEXT PRIMARY KEY, run_id TEXT NOT NULL, payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS agent_proposals (id TEXT PRIMARY KEY, created_at TEXT NOT NULL, payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS agent_known_urls (url TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS agent_reviewed (snapshot_id TEXT PRIMARY KEY, reviewed_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS agent_locks (name TEXT PRIMARY KEY, owner TEXT NOT NULL, expires_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS agent_notifications (id TEXT PRIMARY KEY, created_at TEXT NOT NULL, payload TEXT NOT NULL);
"""


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def new_id(prefix: str) -> str:
    return f"{prefix}:{uuid4().hex[:12]}"


class AgentState:
    """Opens a short connection per call, so it is safe to use from tool worker threads."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._tx() as db:
            db.executescript(_SCHEMA)

    @contextmanager
    def _tx(self, *, immediate: bool = False) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self.path, timeout=15, isolation_level=None)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA journal_mode = WAL")
            if immediate:
                db.execute("BEGIN IMMEDIATE")
            yield db
            if db.in_transaction:
                db.execute("COMMIT")
        except BaseException:
            if db.in_transaction:
                db.execute("ROLLBACK")
            raise
        finally:
            db.close()

    # ---- runs and steps ----

    def save_run(self, run: AgentRun) -> AgentRun:
        with self._tx() as db:
            db.execute("INSERT OR REPLACE INTO agent_runs VALUES(?,?,?)", (run.id, run.started_at.isoformat(), run.model_dump_json()))
        return run

    def get_run(self, run_id: str) -> AgentRun:
        with self._tx() as db:
            row = db.execute("SELECT payload FROM agent_runs WHERE id=?", (run_id,)).fetchone()
        if row is None:
            raise NotFound(say(f"Run {run_id} was not found", f"Запуск {run_id} не найден"))
        return AgentRun.model_validate_json(row["payload"])

    def list_runs(self, limit: int = 20) -> list[AgentRun]:
        with self._tx() as db:
            rows = db.execute("SELECT payload FROM agent_runs ORDER BY started_at DESC LIMIT ?", (max(1, limit),)).fetchall()
        return [AgentRun.model_validate_json(row["payload"]) for row in rows]

    def close_stale_runs(self, max_age_seconds: float) -> None:
        """A killed process cannot write its own status. If it was only slow, its final save wins."""
        border = (now_utc() - timedelta(seconds=max_age_seconds)).isoformat()
        with self._tx(immediate=True) as db:
            for row in db.execute("SELECT payload FROM agent_runs WHERE started_at < ?", (border,)).fetchall():
                run = AgentRun.model_validate_json(row["payload"])
                if run.status == "running":
                    run = run.model_copy(update={"status": "failed", "error": say("The process was stopped before it finished", "Процесс был прерван до завершения"), "finished_at": now_utc()})
                    db.execute("UPDATE agent_runs SET payload=? WHERE id=?", (run.model_dump_json(), run.id))

    def add_step(self, step: AgentStep) -> AgentStep:
        with self._tx(immediate=True) as db:
            index = db.execute("SELECT COALESCE(MAX(idx), 0) + 1 FROM agent_steps WHERE run_id=?", (step.run_id,)).fetchone()[0]
            step = step.model_copy(update={"index": index})
            db.execute("INSERT INTO agent_steps VALUES(?,?,?)", (step.run_id, index, step.model_dump_json()))
        return step

    def list_steps(self, run_id: str) -> list[AgentStep]:
        with self._tx() as db:
            rows = db.execute("SELECT payload FROM agent_steps WHERE run_id=? ORDER BY idx", (run_id,)).fetchall()
        return [AgentStep.model_validate_json(row["payload"]) for row in rows]

    # ---- relevance judgements ----

    def save_assessment(self, run_id: str, item: RelevanceAssessment) -> None:
        with self._tx() as db:
            db.execute("INSERT OR REPLACE INTO agent_assessments VALUES(?,?,?)", (item.candidate_id, run_id, item.model_dump_json()))

    def assessments(self) -> dict[str, RelevanceAssessment]:
        with self._tx() as db:
            rows = db.execute("SELECT payload FROM agent_assessments").fetchall()
        items = [RelevanceAssessment.model_validate_json(row["payload"]) for row in rows]
        return {item.candidate_id: item for item in items}

    # ---- watchlist proposals (a human decides) ----

    def save_proposal(self, proposal: WatchlistProposal) -> WatchlistProposal:
        with self._tx() as db:
            db.execute("INSERT OR REPLACE INTO agent_proposals VALUES(?,?,?)", (proposal.id, proposal.created_at.isoformat(), proposal.model_dump_json()))
        return proposal

    def get_proposal(self, proposal_id: str) -> WatchlistProposal:
        with self._tx() as db:
            row = db.execute("SELECT payload FROM agent_proposals WHERE id=?", (proposal_id,)).fetchone()
        if row is None:
            raise NotFound(say(f"Proposal {proposal_id} was not found", f"Предложение {proposal_id} не найдено"))
        return WatchlistProposal.model_validate_json(row["payload"])

    def list_proposals(self, status: str | None = None) -> list[WatchlistProposal]:
        with self._tx() as db:
            rows = db.execute("SELECT payload FROM agent_proposals ORDER BY created_at DESC").fetchall()
        items = [WatchlistProposal.model_validate_json(row["payload"]) for row in rows]
        return [item for item in items if status is None or item.status == status]

    # ---- snapshots that already got an explanation ----

    def mark_reviewed(self, snapshot_id: str) -> None:
        with self._tx() as db:
            db.execute("INSERT OR IGNORE INTO agent_reviewed VALUES(?,?)", (snapshot_id, now_utc().isoformat()))

    def reviewed_snapshots(self) -> set[str]:
        with self._tx() as db:
            return {row["snapshot_id"] for row in db.execute("SELECT snapshot_id FROM agent_reviewed")}

    # ---- URLs the agent is allowed to open ----

    def add_known_urls(self, urls: list[str]) -> None:
        with self._tx(immediate=True) as db:
            db.executemany("INSERT OR IGNORE INTO agent_known_urls VALUES(?)", [(url,) for url in urls])

    def is_known_url(self, url: str) -> bool:
        with self._tx() as db:
            return db.execute("SELECT 1 FROM agent_known_urls WHERE url=?", (url,)).fetchone() is not None

    # ---- lock ----

    def acquire_lock(self, name: str, owner: str, ttl_seconds: float) -> bool:
        """Atomic across processes. An expired lock (crashed owner) is taken over."""
        moment = now_utc()
        with self._tx(immediate=True) as db:
            row = db.execute("SELECT expires_at FROM agent_locks WHERE name=?", (name,)).fetchone()
            if row is not None and datetime.fromisoformat(row["expires_at"]) > moment:
                return False
            db.execute("INSERT OR REPLACE INTO agent_locks VALUES(?,?,?)", (name, owner, (moment + timedelta(seconds=ttl_seconds)).isoformat()))
            return True

    def release_lock(self, name: str, owner: str) -> None:
        with self._tx() as db:
            db.execute("DELETE FROM agent_locks WHERE name=? AND owner=?", (name, owner))

    # ---- notifications ----

    def notify(self, item: Notification) -> Notification:
        with self._tx() as db:
            db.execute("INSERT INTO agent_notifications VALUES(?,?,?)", (item.id, item.created_at.isoformat(), item.model_dump_json()))
        return item

    def list_notifications(self, limit: int = 20) -> list[Notification]:
        with self._tx() as db:
            rows = db.execute("SELECT payload FROM agent_notifications ORDER BY created_at DESC LIMIT ?", (max(1, limit),)).fetchall()
        return [Notification.model_validate_json(row["payload"]) for row in rows]
