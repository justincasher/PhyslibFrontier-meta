"""The review desk: where reviewer servers hand a review's AI checks to trusted reviewers who are online.

A trusted reviewer is someone a maintainer has marked trusted here (the Maintainer page) whose public key is
in Reviewer/reviewer.toml ([desk] reviewers), which only a merged change can alter. Their writer
(`physlib-frontier review`) signs every request it makes here with the private half of that key: to check in
while it runs, take jobs, and answer them (each answer signed too, for the reviewer servers). There is no
token or password to keep. A reviewer server, with its own token (reviewer_keys.server_for), asks whether
anyone is online, posts a job (a change's security check and code review, with everything they read), and
reads the answer. The Arena only passes things along and keeps them for a day: the server checks every
answer's signature against reviewer.toml itself (Reviewer/app/desk.py) and falls back to reviewing the change
itself whenever anything is missing or wrong.

A check-in lasts ONLINE_SECONDS. A taken job is reserved for its reviewer for RESERVE_SECONDS. A signed
request counts only within REQUEST_SECONDS of when it says it was made, and only once. Removing someone's
trust here takes them offline at once and ends the jobs they hold.
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
import sqlite3
import time
import uuid
from contextlib import closing
from pathlib import Path

ONLINE_SECONDS = 90
RESERVE_SECONDS = 20 * 60
KEEP_SECONDS = 24 * 3600
REQUEST_SECONDS = 120          # how old (or how far ahead) a reviewer's signed request may be
MAX_CAPACITY = 4
MAX_OPEN_PER_SERVER = 20
MAX_PAGES = 80
# A job's and an answer's request bodies are allowed up to DESK_REQUEST_LIMIT bytes (under Caddy's 2 MB):
# the change (300,000 characters at most) and its handbook pages; other requests stay small.
DESK_REQUEST_LIMIT = 1_900_000
MAX_PAYLOAD = DESK_REQUEST_LIMIT
MAX_RESULT = 1_000_000
VERSION = re.compile(r"[0-9a-f]{8,64}")
LOGIN = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})")

SCHEMA = """
CREATE TABLE IF NOT EXISTS trusted_reviewers (
    login TEXT PRIMARY KEY COLLATE NOCASE,
    added_by TEXT NOT NULL,
    added_at REAL NOT NULL
);
DROP TABLE IF EXISTS desk_tokens;
-- Check-ins are per computer: a trusted reviewer may review from several, each with its own key.
DROP TABLE IF EXISTS desk_online;
CREATE TABLE IF NOT EXISTS desk_checkins (
    login TEXT NOT NULL COLLATE NOCASE,
    computer TEXT NOT NULL,               -- key_id of the key the computer signs with, and which run of its writer
    capacity INTEGER NOT NULL,
    version TEXT NOT NULL,
    seen_at REAL NOT NULL,
    own_only INTEGER NOT NULL DEFAULT 0,  -- only reviews of changes they uploaded themselves
    paused INTEGER NOT NULL DEFAULT 0,    -- at a limit of theirs: finishing what they hold, taking nothing new
    PRIMARY KEY (login, computer)
);
CREATE TABLE IF NOT EXISTS desk_jobs (
    id TEXT PRIMARY KEY,
    server TEXT NOT NULL,
    change INTEGER NOT NULL,
    patch_set INTEGER NOT NULL,
    uploader TEXT NOT NULL,
    version TEXT NOT NULL,
    fingerprint TEXT NOT NULL,
    payload TEXT NOT NULL,
    created_at REAL NOT NULL,
    state TEXT NOT NULL,           -- open, reserved, done, lapsed, cancelled
    reviewer TEXT,
    computer TEXT,                 -- which of the reviewer's computers holds it
    reserved_at REAL,
    result TEXT,
    answer_fingerprint TEXT,
    signature TEXT,
    finished_at REAL
);
CREATE INDEX IF NOT EXISTS desk_jobs_state ON desk_jobs (state, created_at);
-- A maintainer asking the reviewer servers to review a change's patch set again, after they couldn't vote on it.
CREATE TABLE IF NOT EXISTS review_again (
    id TEXT PRIMARY KEY,
    change INTEGER NOT NULL,
    revision TEXT NOT NULL,
    asked_by TEXT NOT NULL,
    asked_at REAL NOT NULL,
    done_by TEXT,             -- the reviewer server that took it up
    done_at REAL
);
"""


def request_text(method: str, path: str, moment: str, body: bytes) -> bytes:
    """What a trusted reviewer's writer signs for each request here (Writer/writer/review.py signs the same)."""
    return f"{method}\n{path}\n{moment}\n{hashlib.sha256(body).hexdigest()}".encode()


def key_id(public_key: str) -> str:
    """A short name for one of a trusted reviewer's keys, and so for the computer that holds it."""
    return hashlib.sha256(public_key.encode()).hexdigest()[:16]


def verify(public_key: str, signature: str, text: bytes) -> bool:
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    try:
        Ed25519PublicKey.from_public_bytes(base64.b64decode(public_key, validate=True)).verify(
            base64.b64decode(signature, validate=True), text)
        return True
    except (InvalidSignature, ValueError, TypeError):
        return False


class ReviewDesk:
    def __init__(self, database: Path, clock=time.time, pinned=lambda: {}):
        self.database = database
        self.clock = clock
        # The public keys in reviewer.toml ([desk] reviewers), a list by lower-case login (one per computer): a
        # reviewer's requests here, and their answers for the servers, count only signed by one of theirs.
        self.pinned = pinned
        self._seen: dict[str, float] = {}   # signatures of requests already counted, so none counts twice
        with closing(self._connect()) as conn, conn:
            conn.executescript(SCHEMA)
            if "computer" not in {row[1] for row in conn.execute("PRAGMA table_info(desk_jobs)")}:
                conn.execute("ALTER TABLE desk_jobs ADD COLUMN computer TEXT")

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.database, timeout=10)
        conn.execute("PRAGMA secure_delete = ON")
        conn.row_factory = sqlite3.Row
        return conn

    # ------------------------------------------------------------ who is trusted (maintainers)

    def trusted(self) -> dict[str, dict]:
        """Every trusted reviewer, by login: who made them one and when, and whether they are online now."""
        now = self.clock()
        with closing(self._connect()) as conn:
            online: dict[str, set[str]] = {}   # the computers (keys) each has online; several runs may share one
            for row in conn.execute("SELECT login, computer FROM desk_checkins WHERE seen_at >= ?",
                                    (now - ONLINE_SECONDS,)):
                online.setdefault(row["login"].lower(), set()).add(row["computer"].split(":")[0])
            pinned = self.pinned()
            return {row["login"]: {"added_by": row["added_by"], "added_at": row["added_at"],
                                   "has_key": bool(pinned.get(row["login"].lower())),
                                   "keys": len(pinned.get(row["login"].lower(), [])),
                                   "online": row["login"].lower() in online,
                                   "computers_online": len(online.get(row["login"].lower(), ()))}
                    for row in conn.execute("SELECT * FROM trusted_reviewers")}

    def is_trusted(self, login: str | None) -> bool:
        if not login:
            return False
        with closing(self._connect()) as conn:
            return conn.execute("SELECT 1 FROM trusted_reviewers WHERE login = ?", (login,)).fetchone() is not None

    def set_trusted(self, login: object, by: str, trusted: object) -> None:
        if not isinstance(login, str) or not LOGIN.fullmatch(login) or not isinstance(trusted, bool):
            raise ValueError("Give a GitHub login, and whether they are trusted.")
        with closing(self._connect()) as conn, conn:
            if trusted:
                conn.execute("INSERT OR IGNORE INTO trusted_reviewers VALUES (?, ?, ?)", (login, by, self.clock()))
                return
            conn.execute("DELETE FROM trusted_reviewers WHERE login = ?", (login,))
            conn.execute("DELETE FROM desk_checkins WHERE login = ?", (login,))
            conn.execute("UPDATE desk_jobs SET state = 'lapsed' WHERE state = 'reserved' AND reviewer = ? COLLATE NOCASE",
                         (login,))

    # ------------------------------------------------------------ a trusted reviewer's signed requests

    def mine(self, login: str) -> dict:
        with closing(self._connect()) as conn:
            done = conn.execute("SELECT COUNT(*) FROM desk_jobs WHERE reviewer = ? COLLATE NOCASE AND state = 'done'",
                                (login,)).fetchone()[0]
        keys = self.pinned().get(login.lower(), [])
        return {"trusted": self.is_trusted(login), "has_key": bool(keys), "keys": len(keys), "jobs_done_today": done}

    def reviewer_for(self, login: object, moment: object, signature: object, method: str, path: str,
                     body: bytes) -> tuple[str | None, str, str]:
        """(the trusted reviewer a signed request comes from, or None; the computer it comes from, the key_id of
        the listed key it is signed with; why not: "not_trusted", "no_key", "stale", "bad_signature",
        "replayed")."""
        if not isinstance(login, str) or not LOGIN.fullmatch(login) or not isinstance(signature, str) \
                or not isinstance(moment, str) or not moment.isdigit():
            return None, "", "bad_signature"
        if not self.is_trusted(login):
            return None, "", "not_trusted"
        keys = self.pinned().get(login.lower(), [])
        if not keys:
            return None, "", "no_key"
        now = self.clock()
        if abs(now - int(moment)) > REQUEST_SECONDS:
            return None, "", "stale"
        text = request_text(method, path, moment, body)
        key = next((key for key in keys if verify(key, signature, text)), None)
        if key is None:
            return None, "", "bad_signature"
        self._seen = {s: at for s, at in self._seen.items() if now - at <= 2 * REQUEST_SECONDS}
        if signature in self._seen:
            return None, "", "replayed"
        self._seen[signature] = now
        with closing(self._connect()) as conn:
            row = conn.execute("SELECT login FROM trusted_reviewers WHERE login = ?", (login,)).fetchone()
        return (row["login"] if row else login), key_id(key), ""

    # ------------------------------------------------------------ a trusted reviewer, online

    def check_in(self, login: str, capacity: object, version: object, own_only: object = False,
                 paused: object = False, computer: str = "") -> None:
        if type(capacity) is not int or not 1 <= capacity <= MAX_CAPACITY:
            raise ValueError(f"Take from 1 to {MAX_CAPACITY} changes at a time.")
        if not isinstance(version, str) or not VERSION.fullmatch(version):
            raise ValueError("No review version.")
        if not isinstance(own_only, bool) or not isinstance(paused, bool):
            raise ValueError("own_only and paused are true or false.")
        if not self.pinned().get(login.lower()):
            raise ValueError("Your public key isn't in Reviewer/reviewer.toml yet, so the reviewer servers can't "
                             "check your answers. Run physlib-frontier review --public-key and give a maintainer the "
                             "line it prints.")
        with closing(self._connect()) as conn, conn:
            conn.execute("INSERT INTO desk_checkins (login, computer, capacity, version, seen_at, own_only, paused) "
                         "VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(login, computer) DO UPDATE SET capacity = "
                         "excluded.capacity, version = excluded.version, seen_at = excluded.seen_at, own_only = "
                         "excluded.own_only, paused = excluded.paused",
                         (login, computer, capacity, version, self.clock(), int(own_only), int(paused)))

    def check_out(self, login: str, computer: str = "") -> None:
        """One of a trusted reviewer's computers stops: the jobs it holds go back to the servers."""
        with closing(self._connect()) as conn, conn:
            conn.execute("DELETE FROM desk_checkins WHERE login = ? AND computer = ?", (login, computer))
            conn.execute("UPDATE desk_jobs SET state = 'lapsed' WHERE state = 'reserved' AND reviewer = ? COLLATE NOCASE "
                         "AND IFNULL(computer, '') = ?", (login, computer))

    def _tidy(self, conn: sqlite3.Connection) -> None:
        now = self.clock()
        conn.execute("UPDATE desk_jobs SET state = 'lapsed' WHERE state = 'reserved' AND reserved_at < ?",
                     (now - RESERVE_SECONDS,))
        conn.execute("DELETE FROM desk_jobs WHERE created_at < ?", (now - KEEP_SECONDS,))
        conn.execute("DELETE FROM desk_checkins WHERE seen_at < ?", (now - ONLINE_SECONDS,))

    def _room(self, conn: sqlite3.Connection, version: str, login: str | None = None,
              uploader: str | None = None, computer: str | None = None) -> list[sqlite3.Row]:
        """Trusted reviewers' computers online with this version and room for another job (only `login`'s
        `computer`, if given), which would take a change `uploader` uploaded (one reviewing only their own
        changes takes only theirs)."""
        now = self.clock()
        rows = conn.execute("SELECT o.login, o.computer, o.capacity, o.own_only, o.paused, (SELECT COUNT(*) FROM "
                            "desk_jobs j WHERE j.state = 'reserved' AND j.reviewer = o.login COLLATE NOCASE AND "
                            "IFNULL(j.computer, '') = o.computer) AS held FROM desk_checkins o JOIN trusted_reviewers r "
                            "ON r.login = o.login WHERE o.version = ? AND o.seen_at >= ?",
                            (version, now - ONLINE_SECONDS)).fetchall()
        return [row for row in rows if not row["paused"] and row["held"] < row["capacity"]
                and (login is None or row["login"].lower() == login.lower())
                and (computer is None or row["computer"] == computer)
                and (uploader is None or not row["own_only"] or row["login"].lower() == uploader.lower())]

    def take(self, login: str, version: object, computer: str = "") -> dict | None:
        """The oldest open job for this review version, reserved for this reviewer, or None."""
        if not isinstance(version, str) or not VERSION.fullmatch(version):
            raise ValueError("No review version.")
        with closing(self._connect()) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")   # the room check and the reservation together, for two takes at once
            self._tidy(conn)
            room = self._room(conn, version, login, computer=computer)
            if not room:
                return None
            if room[0]["own_only"]:
                row = conn.execute("SELECT * FROM desk_jobs WHERE state = 'open' AND version = ? AND uploader = ? "
                                   "COLLATE NOCASE ORDER BY created_at LIMIT 1", (version, login)).fetchone()
            else:
                row = conn.execute("SELECT * FROM desk_jobs WHERE state = 'open' AND version = ? ORDER BY created_at "
                                   "LIMIT 1", (version,)).fetchone()
            if row is None:
                return None
            if conn.execute("UPDATE desk_jobs SET state = 'reserved', reviewer = ?, computer = ?, reserved_at = ? "
                            "WHERE id = ? AND state = 'open'", (login, computer, self.clock(), row["id"])).rowcount != 1:
                return None
        return {"id": row["id"], "fingerprint": row["fingerprint"], "payload": json.loads(row["payload"]),
                "uploader": row["uploader"], "reserved_seconds": RESERVE_SECONDS}

    def answer(self, login: str, job_id: object, fingerprint: object, result: object, signature: object = None,
               computer: str = "") -> None:
        if not isinstance(job_id, str) or not isinstance(fingerprint, str) or not isinstance(result, dict) \
                or not isinstance(signature, str) or len(signature) > 200:
            raise ValueError("Give the job, its fingerprint, the result and its signature.")
        text = json.dumps(result, ensure_ascii=False)
        if len(text.encode()) > MAX_RESULT:
            raise ValueError("The result is too large.")
        with closing(self._connect()) as conn, conn:
            self._tidy(conn)
            if conn.execute("UPDATE desk_jobs SET state = 'done', result = ?, answer_fingerprint = ?, signature = ?, "
                            "finished_at = ? WHERE id = ? AND state = 'reserved' AND reviewer = ? COLLATE NOCASE "
                            "AND IFNULL(computer, '') = ?",
                            (text, fingerprint, signature, self.clock(), job_id, login, computer)).rowcount != 1:
                raise KeyError(job_id)

    # ------------------------------------------------------------ the reviewer servers

    def available(self, version: object, uploader: object = None) -> bool:
        """Whether a trusted reviewer would take a change `uploader` uploaded, with this review version, now."""
        if not isinstance(version, str) or not VERSION.fullmatch(version):
            return False
        with closing(self._connect()) as conn, conn:
            self._tidy(conn)
            return bool(self._room(conn, version, uploader=uploader if isinstance(uploader, str) else None))

    def post(self, server: str, payload: object, fingerprint: object, uploader: object) -> str:
        if not isinstance(payload, dict) or not isinstance(fingerprint, str) or not re.fullmatch(r"[0-9a-f]{64}", fingerprint):
            raise ValueError("Give the job and its fingerprint.")
        text = json.dumps(payload, ensure_ascii=False)
        if len(text.encode()) > MAX_PAYLOAD:
            raise ValueError("The job is too large.")
        change, patch_set, version = payload.get("change_number"), payload.get("patch_set"), payload.get("version")
        if type(change) is not int or type(patch_set) is not int or not isinstance(version, str) \
                or not VERSION.fullmatch(version):
            raise ValueError("The job has no change, patch set or version.")
        pages = payload.get("pages") or {}
        if not isinstance(pages, dict) or sum(len(p) for p in pages.values() if isinstance(p, dict)) > MAX_PAGES:
            raise ValueError("The job asks for too many handbook pages.")
        job_id = str(uuid.uuid4())
        with closing(self._connect()) as conn, conn:
            self._tidy(conn)
            # A newer job for the same change and server replaces any it still has open.
            conn.execute("UPDATE desk_jobs SET state = 'cancelled' WHERE server = ? AND change = ? AND state = 'open'",
                         (server, change))
            if conn.execute("SELECT COUNT(*) FROM desk_jobs WHERE server = ? AND state IN ('open', 'reserved')",
                            (server,)).fetchone()[0] >= MAX_OPEN_PER_SERVER:
                raise ValueError("This server has too many jobs waiting.")
            conn.execute("INSERT INTO desk_jobs (id, server, change, patch_set, uploader, version, fingerprint, payload, "
                         "created_at, state) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'open')",
                         (job_id, server, change, patch_set, str(uploader or "")[:64], version, fingerprint, text,
                          self.clock()))
        return job_id

    def status(self, server: str, job_id: object) -> dict:
        with closing(self._connect()) as conn, conn:
            self._tidy(conn)
            row = conn.execute("SELECT * FROM desk_jobs WHERE id = ? AND server = ?", (job_id, server)).fetchone()
        if row is None:
            return {"state": "missing"}
        return {"state": row["state"], "reviewer": row["reviewer"], "reserved_at": row["reserved_at"],
                "finished_at": row["finished_at"], "fingerprint": row["answer_fingerprint"],
                "signature": row["signature"],
                "result": json.loads(row["result"]) if row["result"] else None}

    def cancel(self, server: str, job_id: object) -> None:
        with closing(self._connect()) as conn, conn:
            conn.execute("UPDATE desk_jobs SET state = 'cancelled' WHERE id = ? AND server = ? AND state IN "
                         "('open', 'reserved')", (job_id, server))

    # ------------------------------------------------------------ reviewing a patch set again (maintainers)

    def ask_again(self, change: int, revision: str, maintainer: str) -> None:
        """A maintainer asks for a patch set the reviewers couldn't vote on to be reviewed again. Asking again
        while it waits changes nothing."""
        if not isinstance(revision, str) or not re.fullmatch(r"[0-9a-f]{40}", revision):
            raise ValueError("No such patch set.")
        with closing(self._connect()) as conn, conn:
            if conn.execute("SELECT 1 FROM review_again WHERE change = ? AND revision = ? AND done_at IS NULL",
                            (change, revision)).fetchone():
                return
            conn.execute("INSERT INTO review_again (id, change, revision, asked_by, asked_at) VALUES (?, ?, ?, ?, ?)",
                         (str(uuid.uuid4()), change, revision, maintainer, self.clock()))

    def asked_again(self) -> dict[str, dict]:
        """The requests still waiting, and those taken up in the last day, by revision."""
        with closing(self._connect()) as conn:
            rows = conn.execute("SELECT * FROM review_again WHERE done_at IS NULL OR done_at > ?",
                                (self.clock() - KEEP_SECONDS,)).fetchall()
        return {row["revision"]: {"asked_by": row["asked_by"], "asked_at": row["asked_at"],
                                  "done_at": row["done_at"]} for row in rows}

    def waiting_again(self) -> list[dict]:
        """For a reviewer server: the patch sets maintainers asked to have reviewed again, not yet taken up."""
        with closing(self._connect()) as conn:
            return [{"id": row["id"], "change": row["change"], "revision": row["revision"], "asked_by": row["asked_by"]}
                    for row in conn.execute("SELECT * FROM review_again WHERE done_at IS NULL ORDER BY asked_at")]

    def taken_up(self, server: str, request_id: object) -> None:
        with closing(self._connect()) as conn, conn:
            conn.execute("UPDATE review_again SET done_by = ?, done_at = ? WHERE id = ? AND done_at IS NULL",
                         (server, self.clock(), request_id))

    def forget(self, login: str) -> dict:
        """Deleting someone's account: their trust and check-in go."""
        with closing(self._connect()) as conn, conn:
            removed = conn.execute("DELETE FROM trusted_reviewers WHERE login = ?", (login,)).rowcount
            conn.execute("DELETE FROM desk_checkins WHERE login = ?", (login,))
            conn.execute("UPDATE desk_jobs SET state = 'lapsed' WHERE state = 'reserved' AND reviewer = ? COLLATE NOCASE",
                         (login,))
        return {"trusted_reviewer": removed}
