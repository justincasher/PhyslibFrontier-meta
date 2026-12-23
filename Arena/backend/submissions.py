"""The holding area: questions, directions and papers waiting for a maintainer.

A submission is pending until a maintainer approves or rejects it. Approving
one opens a change on the Core server (see core.py); the submission then
records the change's link. Only approved, merged files in the repository are
shown as questions, directions and papers (the goals), and only those reach the agents.
"""

from __future__ import annotations

import json
import re
import secrets
import sqlite3
import time
from contextlib import closing
from dataclasses import asdict, dataclass
from pathlib import Path

KINDS = ("question", "direction", "paper")
TITLE_LIMIT = 150
TEXT_LIMIT = 10_000
NOTE_LIMIT = 2_000
PENDING_PER_PERSON = 5
PENDING_TOTAL = 500

SCHEMA = """
CREATE TABLE IF NOT EXISTS submissions (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL CHECK (kind IN ('question', 'direction', 'paper')),
    title TEXT NOT NULL,
    text TEXT NOT NULL,
    author TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('pending', 'approved', 'rejected')),
    decided_by TEXT,
    decided_at INTEGER,
    note TEXT,
    item_id TEXT,
    change_url TEXT,
    meta TEXT
);
CREATE INDEX IF NOT EXISTS submissions_by_status ON submissions (status, created_at);
CREATE INDEX IF NOT EXISTS submissions_by_author ON submissions (author, created_at);
"""


# Who decided a submission, once the maintainer who did has deleted their account.
FORMER = "a former maintainer"


@dataclass
class Submission:
    id: str
    kind: str
    title: str
    text: str
    author: str
    created_at: int
    status: str
    decided_by: str | None
    decided_at: int | None
    note: str | None
    item_id: str | None
    change_url: str | None
    meta: str | None = None   # JSON: for a paper, what arXiv says about it

    def public(self) -> dict:
        data = asdict(self)
        data["meta"] = json.loads(self.meta) if self.meta else None
        return data


def clean_text(value: object, limit: int, what: str, *, required: bool = True) -> str:
    if not isinstance(value, str):
        raise ValueError(f"Give a {what}.")
    # Keep line breaks and tabs; drop other control characters.
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", value.replace("\r\n", "\n")).strip()
    if required and not text:
        raise ValueError(f"Give a {what}.")
    if len(text) > limit:
        raise ValueError(f"The {what} is too long (at most {limit:,} characters).")
    return text


class Submissions:
    def __init__(self, database: Path, clock=time.time):
        self.database = database
        self.clock = clock
        with closing(self._connect()) as conn, conn:
            self._upgrade(conn)
            conn.executescript(SCHEMA)

    @staticmethod
    def _upgrade(conn: sqlite3.Connection) -> None:
        """Bring a database from an earlier version up to date, keeping its submissions."""
        row = conn.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'submissions'").fetchone()
        if row is None or "'paper'" in row[0]:
            return
        columns = [r[1] for r in conn.execute("PRAGMA table_info(submissions)")]
        conn.execute("ALTER TABLE submissions RENAME TO submissions_old")
        conn.executescript(SCHEMA)
        kept = ", ".join(c for c in columns if c != "meta")
        conn.execute(f"INSERT INTO submissions ({kept}) SELECT {kept} FROM submissions_old")
        conn.execute("DROP TABLE submissions_old")

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.database, timeout=10)
        conn.execute("PRAGMA secure_delete = ON")   # what is deleted is overwritten, not left in the file
        conn.row_factory = sqlite3.Row
        return conn

    def _rows(self, sql: str, *args) -> list[Submission]:
        with closing(self._connect()) as conn:
            return [Submission(**dict(row)) for row in conn.execute(sql, args)]

    def submit(self, author: str, kind: object, title: object, text: object, meta: dict | None = None) -> Submission:
        if kind not in KINDS:
            raise ValueError("Choose a question, a direction or a paper.")
        title = " ".join(clean_text(title, TITLE_LIMIT if kind != "paper" else 300, "title").split())
        text = clean_text(text, TEXT_LIMIT, "description", required=kind != "paper")
        with closing(self._connect()) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            mine = conn.execute("SELECT count(*) FROM submissions WHERE status = 'pending' AND author = ?",
                                (author,)).fetchone()[0]
            if mine >= PENDING_PER_PERSON:
                raise ValueError(f"You already have {PENDING_PER_PERSON} submissions waiting for a maintainer. "
                                 "Please wait until some are decided.")
            total = conn.execute("SELECT count(*) FROM submissions WHERE status = 'pending'").fetchone()[0]
            if total >= PENDING_TOTAL:
                raise ValueError("The holding area is full. Please try again later.")
            if kind == "paper" and meta:
                waiting = conn.execute("SELECT count(*) FROM submissions WHERE kind = 'paper' AND status = 'pending' "
                                       "AND json_extract(meta, '$.arxiv') = ?", (meta["arxiv"],)).fetchone()[0]
                if waiting:
                    raise ValueError("This paper has already been submitted and is waiting for a maintainer.")
            submission = Submission(secrets.token_hex(8), kind, title, text, author, int(self.clock()),
                                    "pending", None, None, None, None, None, json.dumps(meta) if meta else None)
            conn.execute("INSERT INTO submissions VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                         tuple(asdict(submission).values()))
        return submission

    def get(self, submission_id: object) -> Submission:
        if not isinstance(submission_id, str) or not re.fullmatch(r"[0-9a-f]{16}", submission_id):
            raise KeyError(submission_id)
        rows = self._rows("SELECT * FROM submissions WHERE id = ?", submission_id)
        if not rows:
            raise KeyError(submission_id)
        return rows[0]

    def pending(self) -> list[Submission]:
        return self._rows("SELECT * FROM submissions WHERE status = 'pending' ORDER BY created_at")

    def recent(self, days: int = 30) -> list[Submission]:
        """Submissions of the last `days` days, newest first, whatever their status."""
        since = int(self.clock()) - days * 86400
        return self._rows("SELECT * FROM submissions WHERE created_at >= ? OR decided_at >= ? "
                          "ORDER BY created_at DESC LIMIT 200", since, since)

    def counts_by_author(self) -> dict[str, dict[str, int]]:
        """How many proposals each person has made, and how many were approved, by login."""
        found: dict[str, dict[str, int]] = {}
        with closing(self._connect()) as conn:
            for author, status, count in conn.execute("SELECT author, status, COUNT(*) FROM submissions GROUP BY author, status"):
                person = found.setdefault(author, {"proposals": 0, "approved": 0})
                person["proposals"] += count
                if status == "approved":
                    person["approved"] += count
        return found

    def by_author(self, author: str) -> list[Submission]:
        return self._rows("SELECT * FROM submissions WHERE author = ? ORDER BY created_at DESC LIMIT 100", author)

    def item_ids(self) -> set[str]:
        """Ids already given to approved submissions (their changes may not be merged yet)."""
        return {s.item_id for s in self._rows("SELECT * FROM submissions WHERE item_id IS NOT NULL")}

    def decide(self, submission_id: str, maintainer: str, status: str, note: str | None = None,
               item_id: str | None = None, change_url: str | None = None) -> Submission:
        with closing(self._connect()) as conn, conn:
            updated = conn.execute("""
                UPDATE submissions SET status = ?, decided_by = ?, decided_at = ?, note = ?, item_id = ?, change_url = ?
                WHERE id = ? AND status = 'pending'
            """, (status, maintainer, int(self.clock()), note, item_id, change_url, submission_id)).rowcount
        if not updated:
            raise ValueError("This submission has already been decided.")
        return self.get(submission_id)

    def forget(self, person: str) -> dict:
        """Delete someone's submissions, pending or decided (deleting their account), and take their name
        off the decisions they made as a maintainer. What was approved is in the repository, which
        this doesn't change."""
        with closing(self._connect()) as conn, conn:
            removed = conn.execute("DELETE FROM submissions WHERE author = ?", (person,)).rowcount
            conn.execute("UPDATE submissions SET decided_by = ? WHERE decided_by = ?", (FORMER, person))
        return {"submissions": removed}
