"""Persistent history in a single SQLite file."""

import json
import sqlite3
import zlib
from datetime import UTC, datetime
from pathlib import Path

from theophrastus.domain import Event, Exchange, Project, Run, readable
from theophrastus.sources import SourceTree

_SCHEMA = """
CREATE TABLE IF NOT EXISTS projects (id TEXT PRIMARY KEY, created_at TEXT, document TEXT);
CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY, project_id TEXT REFERENCES projects(id) ON DELETE CASCADE,
    snapshot TEXT, created_at TEXT, document TEXT
);
CREATE INDEX IF NOT EXISTS runs_by_project ON runs (project_id, created_at);
CREATE TABLE IF NOT EXISTS events (
    run_id TEXT REFERENCES runs(id) ON DELETE CASCADE, sequence INTEGER, document TEXT,
    PRIMARY KEY (run_id, sequence)
);
CREATE TABLE IF NOT EXISTS exchanges (
    run_id TEXT REFERENCES runs(id) ON DELETE CASCADE, sequence INTEGER, document TEXT,
    PRIMARY KEY (run_id, sequence)
);
CREATE TABLE IF NOT EXISTS snapshots (digest TEXT PRIMARY KEY, files BLOB);
"""


class Store:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(path, autocommit=True)
        self._db.execute("PRAGMA journal_mode = WAL")
        self._db.execute("PRAGMA foreign_keys = ON")
        self._db.executescript(_SCHEMA)

    def close(self) -> None:
        self._db.close()

    def projects(self) -> list[Project]:
        rows = self._db.execute("SELECT document FROM projects ORDER BY created_at DESC")
        return [Project.model_validate_json(document) for (document,) in rows]

    def project(self, project_id: str) -> Project | None:
        query = "SELECT document FROM projects WHERE id = ?"
        row = self._db.execute(query, (project_id,)).fetchone()
        return Project.model_validate_json(row[0]) if row else None

    def save_project(self, project: Project) -> None:
        self._db.execute(
            "INSERT INTO projects VALUES (?, ?, ?) "
            "ON CONFLICT (id) DO UPDATE SET document = excluded.document",
            (project.id, project.created_at.isoformat(), project.model_dump_json()),
        )

    def delete_project(self, project_id: str) -> None:
        self._db.execute("DELETE FROM projects WHERE id = ?", (project_id,))
        self._db.execute("DELETE FROM snapshots WHERE digest NOT IN (SELECT snapshot FROM runs)")

    def runs(self, project_id: str | None = None) -> list[Run]:
        """Returns runs from newest to oldest."""
        rows = self._db.execute(
            "SELECT document FROM runs WHERE ? IS NULL OR project_id = ? ORDER BY created_at DESC",
            (project_id, project_id),
        )
        return [Run.model_validate_json(document) for (document,) in rows]

    def run(self, run_id: str) -> Run | None:
        query = "SELECT document FROM runs WHERE id = ?"
        row = self._db.execute(query, (run_id,)).fetchone()
        return Run.model_validate_json(row[0]) if row else None

    def save_run(self, run: Run) -> None:
        # Names and comments from the sources reach a run, and not all of them are text.
        document = json.dumps(readable(run.model_dump(mode="json")))
        self._db.execute(
            "INSERT INTO runs VALUES (?, ?, ?, ?, ?) ON CONFLICT (id) DO UPDATE "
            "SET document = excluded.document, snapshot = excluded.snapshot",
            (run.id, run.project_id, run.snapshot, run.created_at.isoformat(), document),
        )

    def events(self, run_id: str, after: int = 0) -> list[Event]:
        query = "SELECT document FROM events WHERE run_id = ? AND sequence > ? ORDER BY sequence"
        rows = self._db.execute(query, (run_id, after))
        return [Event.model_validate_json(document) for (document,) in rows]

    def add_event(self, run_id: str, message: str, property_id: str | None = None) -> None:
        query = "SELECT COALESCE(MAX(sequence), 0) + 1 FROM events WHERE run_id = ?"
        (sequence,) = self._db.execute(query, (run_id,)).fetchone()
        event = Event(
            sequence=sequence,
            at=datetime.now(UTC),
            message=readable(message),
            property_id=property_id,
        )
        self._db.execute(
            "INSERT INTO events VALUES (?, ?, ?)", (run_id, sequence, event.model_dump_json())
        )

    def exchanges(self, run_id: str) -> list[Exchange]:
        query = "SELECT document FROM exchanges WHERE run_id = ? ORDER BY sequence"
        return [Exchange.model_validate_json(d) for (d,) in self._db.execute(query, (run_id,))]

    def add_exchange(self, run_id: str, exchange: Exchange) -> Exchange:
        """Stores an exchange under the next number of its run."""
        query = "SELECT COALESCE(MAX(sequence), 0) + 1 FROM exchanges WHERE run_id = ?"
        (sequence,) = self._db.execute(query, (run_id,)).fetchone()
        numbered = exchange.model_copy(update={"sequence": sequence})
        document = json.dumps(readable(numbered.model_dump(mode="json")))
        self._db.execute("INSERT INTO exchanges VALUES (?, ?, ?)", (run_id, sequence, document))
        return numbered

    def snapshot(self, digest: str) -> SourceTree:
        query = "SELECT files FROM snapshots WHERE digest = ?"
        row = self._db.execute(query, (digest,)).fetchone()
        if row is None:
            raise LookupError(f"Snapshot {digest} does not exist.")
        return SourceTree(json.loads(zlib.decompress(row[0])))

    def save_snapshot(self, sources: SourceTree) -> None:
        data = zlib.compress(json.dumps(dict(sources)).encode())
        self._db.execute("INSERT OR IGNORE INTO snapshots VALUES (?, ?)", (sources.digest, data))
