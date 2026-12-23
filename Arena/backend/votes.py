"""Votes and comments on goals: questions, directions and papers.

A signed-in person can vote an entry up or down once, and take the vote back, and can
comment on it. Both are shown on the Arena only; neither is written to PhyslibFrontier, so
writers and reviewers never read them.
"""

from __future__ import annotations

import secrets
import sqlite3
import time
from contextlib import closing
from pathlib import Path

KINDS = ("question", "direction", "paper")

SCHEMA = """
CREATE TABLE IF NOT EXISTS votes (
    item TEXT NOT NULL,
    voter TEXT NOT NULL,
    value INTEGER NOT NULL CHECK (value IN (-1, 1)),
    created_at REAL NOT NULL,
    PRIMARY KEY (item, voter)
);

CREATE TABLE IF NOT EXISTS comments (
    id TEXT PRIMARY KEY,
    item TEXT NOT NULL,
    author TEXT NOT NULL,
    text TEXT NOT NULL,
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS comments_item ON comments (item, created_at);

CREATE TABLE IF NOT EXISTS folders (
    item TEXT NOT NULL,
    folder TEXT NOT NULL,
    PRIMARY KEY (item, folder)
);
"""

# The Physlib areas an entry can be filed under: the twelve on physlib.io's home page, by its names.
FOLDERS = ("classical mechanics", "electromagnetism", "relativity", "quantum mechanics", "quantum field theory",
           "particle physics", "statistical mechanics", "thermodynamics", "condensed matter", "quantum information",
           "cosmology", "classical field theory")

COMMENT_LIMIT = 2000
COMMENTS_PER_HOUR = 20      # each person's comments, across all entries

# Every table that names an entry by its item string, "<kind>/<id>".
ITEM_TABLES = ("votes", "comments", "folders")


def migrate_question_items(conn: sqlite3.Connection) -> None:
    """Questions were once called goals: rename items "goal/<id>" to "question/<id>", in place.

    Runs on every start and does nothing once no "goal/" items are left. If both names somehow
    exist for the same person or folder, the "question/" row is kept.
    """
    for table in ITEM_TABLES:
        conn.execute(f"UPDATE OR IGNORE {table} SET item = 'question/' || substr(item, 6) WHERE item LIKE 'goal/%'")
        conn.execute(f"DELETE FROM {table} WHERE item LIKE 'goal/%'")


class Votes:
    def __init__(self, database: Path, clock=time.time):
        self.database = database
        self.clock = clock
        with closing(self._connect()) as conn, conn:
            conn.executescript(SCHEMA)
            migrate_question_items(conn)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.database, timeout=10)
        conn.execute("PRAGMA secure_delete = ON")   # what is deleted is overwritten, not left in the file
        return conn

    def set(self, item: str, voter: str, value: int) -> int:
        """Record one person's vote (1 up, -1 down, 0 none), and return the entry's new score."""
        with closing(self._connect()) as conn, conn:
            conn.execute("DELETE FROM votes WHERE item = ? AND voter = ?", (item, voter))
            if value:
                conn.execute("INSERT INTO votes VALUES (?, ?, ?, ?)", (item, voter, value, self.clock()))
            return conn.execute("SELECT COALESCE(SUM(value), 0) FROM votes WHERE item = ?", (item,)).fetchone()[0]

    def scores(self) -> dict[str, int]:
        with closing(self._connect()) as conn:
            return dict(conn.execute("SELECT item, SUM(value) FROM votes GROUP BY item"))

    def by_voter(self, voter: str) -> dict[str, int]:
        with closing(self._connect()) as conn:
            return dict(conn.execute("SELECT item, value FROM votes WHERE voter = ?", (voter,)))

    # ------------------------------------------------------------ comments

    def comment(self, item: str, author: str, text: object) -> dict:
        if not isinstance(text, str) or not text.strip():
            raise ValueError("Write a comment first.")
        text = text.strip()
        if len(text) > COMMENT_LIMIT:
            raise ValueError(f"A comment can be at most {COMMENT_LIMIT} characters.")
        row = {"id": secrets.token_hex(8), "item": item, "author": author, "text": text, "created_at": self.clock()}
        with closing(self._connect()) as conn, conn:
            recent = conn.execute("SELECT COUNT(*) FROM comments WHERE author = ? AND created_at > ?",
                                  (author, row["created_at"] - 3600)).fetchone()[0]
            if recent >= COMMENTS_PER_HOUR:
                raise ValueError(f"You can post at most {COMMENTS_PER_HOUR} comments an hour. Try again later.")
            conn.execute("INSERT INTO comments VALUES (:id, :item, :author, :text, :created_at)", row)
        return row

    def comments(self, item: str) -> list[dict]:
        with closing(self._connect()) as conn:
            rows = conn.execute("SELECT id, item, author, text, created_at FROM comments WHERE item = ? "
                                "ORDER BY created_at", (item,))
            return [dict(zip(("id", "item", "author", "text", "created_at"), row)) for row in rows]

    def folders(self) -> dict[str, list[str]]:
        """The Physlib folders each entry is filed under."""
        found: dict[str, list[str]] = {}
        with closing(self._connect()) as conn:
            for item, folder in conn.execute("SELECT item, folder FROM folders ORDER BY item, folder"):
                found.setdefault(item, []).append(folder)
        return found

    def set_folders(self, item: str, folders: object) -> list[str]:
        """A maintainer files an entry under Physlib folders, replacing the ones it had."""
        if not isinstance(folders, list) or any(folder not in FOLDERS for folder in folders):
            raise ValueError("Choose from the Physlib folders.")
        chosen = sorted(set(folders))
        with closing(self._connect()) as conn, conn:
            conn.execute("DELETE FROM folders WHERE item = ?", (item,))
            conn.executemany("INSERT INTO folders (item, folder) VALUES (?, ?)", [(item, folder) for folder in chosen])
        return chosen

    def activity_by_person(self) -> dict[str, dict[str, int]]:
        """How many votes and comments each person has made, by login."""
        found: dict[str, dict[str, int]] = {}
        with closing(self._connect()) as conn:
            for login, count in conn.execute("SELECT voter, COUNT(*) FROM votes GROUP BY voter"):
                found.setdefault(login, {})["votes"] = count
            for login, count in conn.execute("SELECT author, COUNT(*) FROM comments GROUP BY author"):
                found.setdefault(login, {})["comments"] = count
        return found

    def comment_counts(self) -> dict[str, int]:
        with closing(self._connect()) as conn:
            return dict(conn.execute("SELECT item, COUNT(*) FROM comments GROUP BY item"))

    def delete_comment(self, comment_id: object, by: str, maintainer: bool) -> None:
        """Its author or a maintainer can remove a comment."""
        with closing(self._connect()) as conn, conn:
            row = conn.execute("SELECT author FROM comments WHERE id = ?", (comment_id,)).fetchone()
            if row is None:
                raise ValueError("No such comment.")
            if row[0] != by and not maintainer:
                raise ValueError("Only its author or a maintainer can remove a comment.")
            conn.execute("DELETE FROM comments WHERE id = ?", (comment_id,))

    def forget(self, person: str) -> dict:
        """Delete someone's votes and comments (deleting their account)."""
        with closing(self._connect()) as conn, conn:
            votes = conn.execute("DELETE FROM votes WHERE voter = ?", (person,)).rowcount
            comments = conn.execute("DELETE FROM comments WHERE author = ?", (person,)).rowcount
        return {"votes": votes, "comments": comments}
