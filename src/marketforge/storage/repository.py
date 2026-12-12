from datetime import datetime, timezone
from pathlib import Path

from marketforge.domain import AgentAnalysis, BusinessProfile, Candidate, Evidence, Observation, Snapshot


def _dt(value: str) -> datetime:
    return datetime.fromisoformat(value).astimezone(timezone.utc)


class Repository:
    def __init__(self, path: str | Path = "data/marketforge.sqlite") -> None:
        import sqlite3

        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(self.path)
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA foreign_keys = ON")
        self.connection.execute("PRAGMA journal_mode = WAL")
        self._init_schema()

    def close(self) -> None:
        self.connection.close()

    def _init_schema(self) -> None:
        self.connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS business_profiles (
                id INTEGER PRIMARY KEY CHECK (id = 1), payload TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS candidates (
                id TEXT PRIMARY KEY, payload TEXT NOT NULL, status TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS watchlist (
                candidate_id TEXT PRIMARY KEY REFERENCES candidates(id)
            );
            CREATE TABLE IF NOT EXISTS evidence (
                id TEXT PRIMARY KEY, payload TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS snapshots (
                id TEXT PRIMARY KEY, observed_at TEXT NOT NULL, data_mode TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS observations (
                snapshot_id TEXT NOT NULL REFERENCES snapshots(id), entity_id TEXT NOT NULL,
                payload TEXT NOT NULL, PRIMARY KEY (snapshot_id, entity_id)
            );
            CREATE TABLE IF NOT EXISTS analyses (
                id TEXT PRIMARY KEY, payload TEXT NOT NULL
            );
            """
        )
        self.connection.commit()

    def save_business_profile(self, profile: BusinessProfile) -> None:
        self.connection.execute(
            "INSERT INTO business_profiles(id,payload) VALUES(1,?) ON CONFLICT(id) DO UPDATE SET payload=excluded.payload",
            (profile.model_dump_json(),),
        )
        self.connection.commit()

    def get_business_profile(self) -> BusinessProfile | None:
        row = self.connection.execute("SELECT payload FROM business_profiles WHERE id=1").fetchone()
        return BusinessProfile.model_validate_json(row["payload"]) if row else None

    def save_candidates(self, candidates: list[Candidate]) -> None:
        with self.connection:
            for candidate in candidates:
                existing = self.connection.execute("SELECT status, payload FROM candidates WHERE id=?", (candidate.id,)).fetchone()
                status = "confirmed" if existing and existing["status"] == "confirmed" else candidate.status
                stored = candidate.model_copy(update={"status": status})
                if existing and existing["status"] == "confirmed":
                    old = Candidate.model_validate_json(existing["payload"])
                    stored = stored.model_copy(update={"status": "confirmed", "confirmed_at": old.confirmed_at})
                self.connection.execute(
                    "INSERT INTO candidates(id,payload,status) VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET payload=excluded.payload,status=excluded.status",
                    (stored.id, stored.model_dump_json(), stored.status),
                )

    def list_candidates(self) -> list[Candidate]:
        rows = self.connection.execute("SELECT payload FROM candidates ORDER BY id").fetchall()
        return [Candidate.model_validate_json(row["payload"]) for row in rows]

    def save_watchlist(self, candidate_ids: list[str]) -> None:
        unique_ids = list(dict.fromkeys(candidate_ids))
        rows = {}
        for candidate_id in unique_ids:
            row = self.connection.execute("SELECT payload FROM candidates WHERE id=?", (candidate_id,)).fetchone()
            if row is None:
                raise ValueError(f"Unknown candidate: {candidate_id}")
            rows[candidate_id] = row["payload"]
        with self.connection:
            for candidate_id in unique_ids:
                candidate = Candidate.model_validate_json(rows[candidate_id])
                candidate.status = "confirmed"
                candidate.confirmed_at = datetime.now(timezone.utc)
                self.connection.execute("UPDATE candidates SET payload=?, status=? WHERE id=?", (candidate.model_dump_json(), "confirmed", candidate_id))
                self.connection.execute("INSERT OR IGNORE INTO watchlist(candidate_id) VALUES(?)", (candidate_id,))

    def list_watchlist(self) -> list[Candidate]:
        rows = self.connection.execute("SELECT c.payload FROM candidates c JOIN watchlist w ON w.candidate_id=c.id ORDER BY c.id").fetchall()
        return [Candidate.model_validate_json(row["payload"]) for row in rows]

    def save_evidence(self, evidence: Evidence) -> None:
        self.connection.execute("INSERT OR IGNORE INTO evidence(id,payload) VALUES(?,?)", (evidence.id, evidence.model_dump_json()))
        self.connection.commit()

    def get_evidence(self, evidence_ids: list[str]) -> list[Evidence]:
        if not evidence_ids:
            return []
        marks = ",".join("?" for _ in evidence_ids)
        rows = self.connection.execute(f"SELECT payload FROM evidence WHERE id IN ({marks})", evidence_ids).fetchall()
        return [Evidence.model_validate_json(row["payload"]) for row in rows]

    def save_snapshot(self, snapshot: Snapshot) -> int:
        with self.connection:
            self.connection.execute("INSERT OR IGNORE INTO snapshots(id,observed_at,data_mode) VALUES(?,?,?)", (snapshot.id, snapshot.observed_at.isoformat(), snapshot.data_mode))
            inserted = 0
            for observation in snapshot.observations:
                cursor = self.connection.execute(
                    "INSERT OR IGNORE INTO observations(snapshot_id,entity_id,payload) VALUES(?,?,?)",
                    (snapshot.id, observation.entity_id, observation.model_dump_json()),
                )
                inserted += cursor.rowcount
        return inserted

    def list_snapshots(self) -> list[Snapshot]:
        rows = self.connection.execute("SELECT id,observed_at,data_mode FROM snapshots ORDER BY observed_at").fetchall()
        result = []
        for row in rows:
            obs_rows = self.connection.execute("SELECT payload FROM observations WHERE snapshot_id=? ORDER BY entity_id", (row["id"],)).fetchall()
            result.append(Snapshot(id=row["id"], observed_at=_dt(row["observed_at"]), data_mode=row["data_mode"], observations=[Observation.model_validate_json(item["payload"]) for item in obs_rows]))
        return result

    def save_analysis(self, analysis) -> None:
        with self.connection:
            self.connection.execute("INSERT OR REPLACE INTO analyses(id,payload) VALUES(?,?)", (analysis.id, analysis.model_dump_json()))

    def list_analyses(self, limit: int = 20) -> list[AgentAnalysis]:
        rows = self.connection.execute("SELECT payload FROM analyses").fetchall()
        items = [AgentAnalysis.model_validate_json(row["payload"]) for row in rows]
        return sorted(items, key=lambda item: item.created_at, reverse=True)[:max(1, limit)]
