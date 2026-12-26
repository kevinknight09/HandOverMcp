"""SQLite persistence layer for structured Problem / Understanding / Solution handovers."""

from __future__ import annotations

import json
import os
import re
import sqlite3
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

VALID_STATUSES = ("planned", "in_progress", "blocked", "done", "archived")


def default_db_path() -> Path:
    """Resolve the shared SQLite database path from env or user home directory."""
    env_path = os.environ.get("HANDOVER_DB_PATH", "").strip()
    if env_path:
        return Path(env_path).expanduser()
    return Path.home() / ".handover-mcp" / "handover.db"


def utc_now_iso() -> str:
    """Return an ISO-8601 UTC timestamp string."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def normalize_project_path(project_path: str | None) -> str:
    """Normalize a workspace path so slash style differences match consistently."""
    if not project_path or not project_path.strip():
        return ""
    cleaned = project_path.strip().replace("\\", "/")
    while cleaned.endswith("/") and len(cleaned) > 1 and not (len(cleaned) == 3 and cleaned[1] == ":"):
        cleaned = cleaned[:-1]
    if os.name == "nt":
        cleaned = cleaned.lower()
    return cleaned


def slugify(text: str, max_length: int = 48) -> str:
    """Generate a URL-friendly slug from text with a short random suffix."""
    base = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    if not base:
        base = "handover"
    base = base[:max_length].rstrip("-")
    suffix = uuid.uuid4().hex[:6]
    return f"{base}-{suffix}"


def _clean_slug(slug: str) -> str:
    cleaned = re.sub(r"[^a-z0-9_-]+", "-", slug.strip().lower()).strip("-")
    if not cleaned:
        raise ValueError("Slug must contain at least one alphanumeric character.")
    return cleaned


@dataclass
class HandoverEvent:
    """Audit event recorded when a harness creates, resumes, or updates a handover."""

    id: int
    handover_id: str
    harness: str
    action: str
    summary: str
    created_at: str


@dataclass
class HandoverRecord:
    """Structured coding context shared across AI coding harnesses."""

    id: str
    slug: str
    title: str
    project_path: str
    problem: str
    understanding: str
    solution: str
    relevant_files: list[str] = field(default_factory=list)
    next_steps: str = ""
    verification_commands: list[str] = field(default_factory=list)
    status: str = "planned"
    source_harness: str = "unknown"
    target_harness: str = ""
    notes: str = ""
    created_at: str = ""
    updated_at: str = ""
    events: list[HandoverEvent] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """Serialize record to a JSON-compatible dictionary."""
        data = asdict(self)
        return data

    def to_markdown(self) -> str:
        """Render the handover as concise, action-ready markdown for the next harness."""
        lines = [
            f"# Handover: {self.title} (`{self.slug}`)",
            "",
            f"- **ID**: `{self.id}`",
            f"- **Status**: `{self.status}`",
            f"- **Source Harness**: `{self.source_harness}`",
        ]
        if self.target_harness:
            lines.append(f"- **Target Harness**: `{self.target_harness}`")
        if self.project_path:
            lines.append(f"- **Project Path**: `{self.project_path}`")
        lines.append(f"- **Updated**: {self.updated_at}")

        lines.extend(["", "## Problem", self.problem.strip()])
        lines.extend(["", "## Understanding", self.understanding.strip()])
        lines.extend(["", "## Solution", self.solution.strip()])

        if self.relevant_files:
            lines.append("")
            lines.append("## Relevant Files")
            for item in self.relevant_files:
                lines.append(f"- `{item}`")

        if self.next_steps.strip():
            lines.extend(["", "## Next Steps", self.next_steps.strip()])

        if self.verification_commands:
            lines.append("")
            lines.append("## Verification Commands")
            for cmd in self.verification_commands:
                lines.append(f"- `{cmd}`")

        if self.notes.strip():
            lines.extend(["", "## Progress Notes", self.notes.strip()])

        if self.events:
            lines.append("")
            lines.append("## Harness History")
            for ev in self.events[-10:]:
                summary_part = f" — {ev.summary}" if ev.summary else ""
                lines.append(f"- [{ev.created_at}] `{ev.harness}` `{ev.action}`{summary_part}")

        return "\n".join(lines)


class HandoverStore:
    """Thread-safe SQLite store for cross-harness context handovers."""

    def __init__(self, db_path: str | Path | None = None) -> None:
        self.db_path = Path(db_path).expanduser() if db_path else default_db_path()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=10.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA busy_timeout=5000;")
        conn.execute("PRAGMA foreign_keys=ON;")
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS handovers (
                    id TEXT PRIMARY KEY,
                    slug TEXT UNIQUE NOT NULL,
                    title TEXT NOT NULL,
                    project_path TEXT NOT NULL DEFAULT '',
                    project_path_norm TEXT NOT NULL DEFAULT '',
                    problem TEXT NOT NULL,
                    understanding TEXT NOT NULL,
                    solution TEXT NOT NULL,
                    relevant_files TEXT NOT NULL DEFAULT '[]',
                    next_steps TEXT NOT NULL DEFAULT '',
                    verification_commands TEXT NOT NULL DEFAULT '[]',
                    status TEXT NOT NULL DEFAULT 'planned',
                    source_harness TEXT NOT NULL DEFAULT 'unknown',
                    target_harness TEXT NOT NULL DEFAULT '',
                    notes TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_handovers_project_updated
                    ON handovers(project_path_norm, updated_at DESC);

                CREATE INDEX IF NOT EXISTS idx_handovers_status_updated
                    ON handovers(status, updated_at DESC);

                CREATE TABLE IF NOT EXISTS handover_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    handover_id TEXT NOT NULL REFERENCES handovers(id) ON DELETE CASCADE,
                    harness TEXT NOT NULL,
                    action TEXT NOT NULL,
                    summary TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_handover_events_handover
                    ON handover_events(handover_id, id ASC);

                CREATE VIRTUAL TABLE IF NOT EXISTS handovers_fts USING fts5(
                    slug,
                    title,
                    problem,
                    understanding,
                    solution,
                    notes,
                    content='handovers',
                    content_rowid='rowid'
                );

                CREATE TRIGGER IF NOT EXISTS handovers_ai AFTER INSERT ON handovers BEGIN
                    INSERT INTO handovers_fts(rowid, slug, title, problem, understanding, solution, notes)
                    VALUES (new.rowid, new.slug, new.title, new.problem, new.understanding, new.solution, new.notes);
                END;

                CREATE TRIGGER IF NOT EXISTS handovers_ad AFTER DELETE ON handovers BEGIN
                    INSERT INTO handovers_fts(handovers_fts, rowid, slug, title, problem, understanding, solution, notes)
                    VALUES ('delete', old.rowid, old.slug, old.title, old.problem, old.understanding, old.solution, old.notes);
                END;

                CREATE TRIGGER IF NOT EXISTS handovers_au AFTER UPDATE ON handovers BEGIN
                    INSERT INTO handovers_fts(handovers_fts, rowid, slug, title, problem, understanding, solution, notes)
                    VALUES ('delete', old.rowid, old.slug, old.title, old.problem, old.understanding, old.solution, old.notes);
                    INSERT INTO handovers_fts(rowid, slug, title, problem, understanding, solution, notes)
                    VALUES (new.rowid, new.slug, new.title, new.problem, new.understanding, new.solution, new.notes);
                END;
                """
            )

    @staticmethod
    def _validate_status(status: str) -> str:
        normalized = status.strip().lower()
        if normalized not in VALID_STATUSES:
            raise ValueError(
                f"Invalid status '{status}'. Must be one of: {', '.join(VALID_STATUSES)}."
            )
        return normalized

    @staticmethod
    def _parse_json_list(raw: str) -> list[str]:
        try:
            data = json.loads(raw)
            if isinstance(data, list):
                return [str(x) for x in data]
        except json.JSONDecodeError:
            pass
        return []

    def _row_to_record(
        self, row: sqlite3.Row, events: list[HandoverEvent] | None = None
    ) -> HandoverRecord:
        return HandoverRecord(
            id=row["id"],
            slug=row["slug"],
            title=row["title"],
            project_path=row["project_path"],
            problem=row["problem"],
            understanding=row["understanding"],
            solution=row["solution"],
            relevant_files=self._parse_json_list(row["relevant_files"]),
            next_steps=row["next_steps"],
            verification_commands=self._parse_json_list(row["verification_commands"]),
            status=row["status"],
            source_harness=row["source_harness"],
            target_harness=row["target_harness"],
            notes=row["notes"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            events=events or [],
        )

    def _fetch_events(self, conn: sqlite3.Connection, handover_id: str) -> list[HandoverEvent]:
        rows = conn.execute(
            """
            SELECT id, handover_id, harness, action, summary, created_at
            FROM handover_events
            WHERE handover_id = ?
            ORDER BY id ASC
            """,
            (handover_id,),
        ).fetchall()
        return [
            HandoverEvent(
                id=r["id"],
                handover_id=r["handover_id"],
                harness=r["harness"],
                action=r["action"],
                summary=r["summary"],
                created_at=r["created_at"],
            )
            for r in rows
        ]

    def _record_event(
        self,
        conn: sqlite3.Connection,
        handover_id: str,
        harness: str,
        action: str,
        summary: str = "",
        created_at: str | None = None,
    ) -> None:
        conn.execute(
            """
            INSERT INTO handover_events (handover_id, harness, action, summary, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                handover_id,
                harness.strip() or "unknown",
                action,
                summary.strip(),
                created_at or utc_now_iso(),
            ),
        )

    def _find_row_by_identifier(
        self, conn: sqlite3.Connection, identifier: str
    ) -> sqlite3.Row | None:
        key = identifier.strip()
        return conn.execute(
            "SELECT * FROM handovers WHERE id = ? OR slug = ?",
            (key, key.lower()),
        ).fetchone()

    def save_handover(
        self,
        problem: str,
        understanding: str,
        solution: str,
        *,
        title: str | None = None,
        slug: str | None = None,
        project_path: str | None = None,
        relevant_files: list[str] | None = None,
        next_steps: str | None = None,
        verification_commands: list[str] | None = None,
        status: str = "planned",
        source_harness: str = "unknown",
        target_harness: str | None = None,
        notes: str | None = None,
    ) -> HandoverRecord:
        """Create or update a structured Problem / Understanding / Solution handover."""
        if not problem.strip():
            raise ValueError("'problem' cannot be empty.")
        if not understanding.strip():
            raise ValueError("'understanding' cannot be empty.")
        if not solution.strip():
            raise ValueError("'solution' cannot be empty.")

        validated_status = self._validate_status(status)
        now = utc_now_iso()
        resolved_title = (title or problem.strip().splitlines()[0][:80]).strip()
        norm_proj = normalize_project_path(project_path)
        raw_proj = (project_path or "").strip()
        harness = (source_harness or "unknown").strip()
        target = (target_harness or "").strip()
        files_json = json.dumps([f.strip() for f in (relevant_files or []) if f.strip()])
        cmds_json = json.dumps([c.strip() for c in (verification_commands or []) if c.strip()])

        with self._connect() as conn:
            existing: sqlite3.Row | None = None
            resolved_slug: str
            if slug and slug.strip():
                resolved_slug = _clean_slug(slug)
                existing = self._find_row_by_identifier(conn, resolved_slug)
            else:
                resolved_slug = slugify(resolved_title)

            if existing is not None:
                handover_id = existing["id"]
                merged_notes = existing["notes"]
                if notes and notes.strip():
                    merged_notes = (
                        f"{merged_notes}\n\n[{now} | {harness}] {notes.strip()}".strip()
                        if merged_notes
                        else f"[{now} | {harness}] {notes.strip()}"
                    )
                conn.execute(
                    """
                    UPDATE handovers
                    SET title = ?,
                        project_path = ?,
                        project_path_norm = ?,
                        problem = ?,
                        understanding = ?,
                        solution = ?,
                        relevant_files = ?,
                        next_steps = ?,
                        verification_commands = ?,
                        status = ?,
                        source_harness = ?,
                        target_harness = ?,
                        notes = ?,
                        updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        resolved_title,
                        raw_proj or existing["project_path"],
                        norm_proj or existing["project_path_norm"],
                        problem.strip(),
                        understanding.strip(),
                        solution.strip(),
                        files_json if relevant_files is not None else existing["relevant_files"],
                        next_steps.strip() if next_steps is not None else existing["next_steps"],
                        cmds_json
                        if verification_commands is not None
                        else existing["verification_commands"],
                        validated_status,
                        harness,
                        target if target_harness is not None else existing["target_harness"],
                        merged_notes,
                        now,
                        handover_id,
                    ),
                )
                self._record_event(
                    conn,
                    handover_id,
                    harness,
                    "updated",
                    f"Updated handover (status={validated_status})",
                    now,
                )
            else:
                handover_id = uuid.uuid4().hex[:12]
                initial_notes = f"[{now} | {harness}] {notes.strip()}" if notes and notes.strip() else ""
                conn.execute(
                    """
                    INSERT INTO handovers (
                        id, slug, title, project_path, project_path_norm,
                        problem, understanding, solution,
                        relevant_files, next_steps, verification_commands,
                        status, source_harness, target_harness, notes,
                        created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        handover_id,
                        resolved_slug,
                        resolved_title,
                        raw_proj,
                        norm_proj,
                        problem.strip(),
                        understanding.strip(),
                        solution.strip(),
                        files_json,
                        (next_steps or "").strip(),
                        cmds_json,
                        validated_status,
                        harness,
                        target,
                        initial_notes,
                        now,
                        now,
                    ),
                )
                self._record_event(
                    conn,
                    handover_id,
                    harness,
                    "created",
                    f"Created handover (status={validated_status})",
                    now,
                )

            row = conn.execute(
                "SELECT * FROM handovers WHERE id = ?", (handover_id,)
            ).fetchone()
            assert row is not None
            events = self._fetch_events(conn, handover_id)
            return self._row_to_record(row, events)

    def get_handover(
        self,
        identifier: str | None = None,
        *,
        project_path: str | None = None,
        include_done: bool = False,
        resumed_by: str | None = None,
    ) -> HandoverRecord | None:
        """Fetch a handover by id/slug, or fetch the latest active one for a project."""
        with self._connect() as conn:
            if identifier and identifier.strip():
                row = self._find_row_by_identifier(conn, identifier)
            else:
                clauses: list[str] = []
                params: list[Any] = []
                norm_proj = normalize_project_path(project_path)
                if norm_proj:
                    clauses.append("project_path_norm = ?")
                    params.append(norm_proj)
                if not include_done:
                    clauses.append("status NOT IN ('done', 'archived')")
                where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
                row = conn.execute(
                    f"SELECT * FROM handovers {where_sql} ORDER BY updated_at DESC LIMIT 1",
                    params,
                ).fetchone()

            if row is None:
                return None

            if resumed_by and resumed_by.strip():
                self._record_event(
                    conn,
                    row["id"],
                    resumed_by.strip(),
                    "resumed",
                    f"Loaded handover context in {resumed_by.strip()}",
                )

            events = self._fetch_events(conn, row["id"])
            return self._row_to_record(row, events)

    def list_handovers(
        self,
        *,
        project_path: str | None = None,
        status: str | None = None,
        limit: int = 20,
    ) -> list[HandoverRecord]:
        """List recent handovers ordered by most recently updated."""
        capped_limit = max(1, min(limit, 100))
        clauses: list[str] = []
        params: list[Any] = []

        norm_proj = normalize_project_path(project_path)
        if norm_proj:
            clauses.append("project_path_norm = ?")
            params.append(norm_proj)
        if status and status.strip():
            clauses.append("status = ?")
            params.append(self._validate_status(status))

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(capped_limit)

        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT * FROM handovers {where_sql} ORDER BY updated_at DESC LIMIT ?",
                params,
            ).fetchall()
            return [self._row_to_record(row) for row in rows]

    def search_handovers(
        self,
        query: str,
        *,
        project_path: str | None = None,
        limit: int = 10,
    ) -> list[HandoverRecord]:
        """Full-text search across slug, title, problem, understanding, solution, and notes."""
        cleaned_query = query.strip()
        if not cleaned_query:
            return self.list_handovers(project_path=project_path, limit=limit)

        capped_limit = max(1, min(limit, 50))
        norm_proj = normalize_project_path(project_path)
        tokens = re.findall(r"[A-Za-z0-9_]+", cleaned_query)

        with self._connect() as conn:
            rows: list[sqlite3.Row] = []
            if tokens:
                fts_expr = " ".join(f'"{t}"*' for t in tokens)
                try:
                    if norm_proj:
                        rows = conn.execute(
                            """
                            SELECT h.*
                            FROM handovers_fts f
                            JOIN handovers h ON h.rowid = f.rowid
                            WHERE handovers_fts MATCH ? AND h.project_path_norm = ?
                            ORDER BY bm25(handovers_fts), h.updated_at DESC
                            LIMIT ?
                            """,
                            (fts_expr, norm_proj, capped_limit),
                        ).fetchall()
                    else:
                        rows = conn.execute(
                            """
                            SELECT h.*
                            FROM handovers_fts f
                            JOIN handovers h ON h.rowid = f.rowid
                            WHERE handovers_fts MATCH ?
                            ORDER BY bm25(handovers_fts), h.updated_at DESC
                            LIMIT ?
                            """,
                            (fts_expr, capped_limit),
                        ).fetchall()
                except sqlite3.OperationalError:
                    rows = []

            if not rows:
                like_pat = f"%{cleaned_query}%"
                params: list[Any] = [like_pat, like_pat, like_pat, like_pat, like_pat, like_pat]
                proj_sql = ""
                if norm_proj:
                    proj_sql = "AND project_path_norm = ?"
                    params.append(norm_proj)
                params.append(capped_limit)
                rows = conn.execute(
                    f"""
                    SELECT * FROM handovers
                    WHERE (
                        slug LIKE ? OR title LIKE ? OR problem LIKE ?
                        OR understanding LIKE ? OR solution LIKE ? OR notes LIKE ?
                    )
                    {proj_sql}
                    ORDER BY updated_at DESC
                    LIMIT ?
                    """,
                    params,
                ).fetchall()

            return [self._row_to_record(row) for row in rows]

    def update_progress(
        self,
        identifier: str,
        *,
        harness: str = "unknown",
        note: str = "",
        status: str | None = None,
        solution: str | None = None,
        next_steps: str | None = None,
    ) -> HandoverRecord | None:
        """Append progress notes and optionally update status/solution/next_steps."""
        now = utc_now_iso()
        actor = (harness or "unknown").strip()
        validated_status = self._validate_status(status) if status and status.strip() else None

        with self._connect() as conn:
            row = self._find_row_by_identifier(conn, identifier)
            if row is None:
                return None

            new_notes = row["notes"]
            if note.strip():
                entry = f"[{now} | {actor}] {note.strip()}"
                new_notes = f"{new_notes}\n\n{entry}".strip() if new_notes else entry

            new_status = validated_status or row["status"]
            new_solution = solution.strip() if solution is not None and solution.strip() else row["solution"]
            new_next_steps = next_steps.strip() if next_steps is not None else row["next_steps"]

            conn.execute(
                """
                UPDATE handovers
                SET status = ?,
                    solution = ?,
                    next_steps = ?,
                    notes = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (new_status, new_solution, new_next_steps, new_notes, now, row["id"]),
            )

            action = "completed" if new_status == "done" else "progress"
            summary = note.strip() or f"Status set to {new_status}"
            self._record_event(conn, row["id"], actor, action, summary, now)

            updated = conn.execute("SELECT * FROM handovers WHERE id = ?", (row["id"],)).fetchone()
            assert updated is not None
            events = self._fetch_events(conn, row["id"])
            return self._row_to_record(updated, events)

    def delete_handover(self, identifier: str) -> bool:
        """Delete a handover by id or slug. Returns True if a row was deleted."""
        with self._connect() as conn:
            row = self._find_row_by_identifier(conn, identifier)
            if row is None:
                return False
            conn.execute("DELETE FROM handovers WHERE id = ?", (row["id"],))
            return True
