"""Reviewer keys: Anthropic or OpenAI API keys people add here for reviewing changes, stored as
ciphertext only.

Someone signed in adds an API key on their Profile page, says whose it is (Anthropic or OpenAI), and
chooses what it reviews (only their own changes, or anyone's) and how many reviews a day at most. Their browser encrypts it to every reviewer
server's public encryption key (public/reviewer-key-encrypt.js), so the Arena never sees the key and
can't decrypt what it stores. They can pause it, change its daily limit, or delete it at any time,
and see what it has done: its state, its reviews today and in all, and the changes it reviewed. They
choose whether the reviews it does name them (`named`): the reviewer then ends each review it did
with "on a key from @<login>", shown on the change and on the Arena's Workflow page.

For each review, a reviewer server asks for one key (`lease`) of the providers it names (a change
already reviewed by one provider's model gets only that provider's keys): the change's author's own
key if they have one free today, else one at random among those open to anyone. The author is
whoever uploaded the patch set (its Gerrit username, their GitHub login). Keys open to anyone review
at most `anyone_daily_per_author` patch sets a day by one author (reviewer.toml's [reviewer_keys],
20 by default), so one account uploading patch set after patch set can't spend everyone's keys. The
Arena counts the review against that key's daily limit and sends the server that key's ciphertext. The server
then reports how it went (`report`): working, refused by the provider, out of credit, rate limited,
or unreadable. Each lease is recorded as a use of the key, with the change and patch set it was for
(`reviewer_key_uses`), and dropped again if the report says the key wasn't used after all;
a key that failed is left out until a while has passed, or (refused, unreadable) until its owner
asks to try it again.

Reviewer servers prove who they are with a token whose SHA-256 is listed, with their public key, in
Reviewer/reviewer-keys/servers.json (Reviewer/app/reviewer_keys.py has the reviewer's side).
"""

from __future__ import annotations

import base64
import datetime
import hashlib
import hmac
import json
import random
import re
import sqlite3
import time
import tomllib
from contextlib import closing
from pathlib import Path

# The providers a key can be for: their name, and where their owner can revoke a key.
PROVIDERS = {"anthropic": ("Anthropic", "the Anthropic Console"), "openai": ("OpenAI", "the OpenAI dashboard")}
# The wording someone agrees to. Its version is stored with each key; change it when the wording changes.
CONSENT_VERSION = 2
CONSENT = {
    "own": ("I agree that PhyslibFrontier's reviewer may use this {name} API key to review my own changes, "
            "billed to my {name} account, up to the number of reviews a day I set here."),
    "anyone": ("I agree that PhyslibFrontier's reviewer may use this {name} API key to review anyone's changes, "
               "mine included, billed to my {name} account, up to the number of reviews a day I set here."),
}
CONSENT_AFTER = (" I can pause or delete it here, or revoke it in {console}, at any time. I am responsible "
                 "for the key under {name}'s terms.")


def consent(provider: str, scope: str) -> str:
    name, console = PROVIDERS[provider]
    return (CONSENT[scope] + CONSENT_AFTER).format(name=name, console=console)
KEY_ID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}")
HINT = re.compile(r"[A-Za-z0-9_-]{4}")
SCOPES = ("own", "anyone")
# What a reviewer server may report, and how long a key that failed is left out (None: until its
# owner asks to try it again).
STATES = {"working": 0, "invalid": None, "unreadable": None, "out_of_credit": 6 * 3600,
          "rate_limited": 3600, "error": 3600}
MAX_PER_PERSON = 5
MAX_DAILY = 500
ANYONE_PER_AUTHOR = 20   # patch sets a day one author may have reviewed on keys open to anyone (the default)
CIPHERTEXT_BYTES = (1 + 32 + 1088 + 12 + 16 + 20, 1 + 32 + 1088 + 12 + 16 + 400)

SCHEMA = """
CREATE TABLE IF NOT EXISTS reviewer_keys (
    id TEXT PRIMARY KEY,
    owner TEXT NOT NULL,              -- the GitHub login of who added it (the same as their Gerrit username)
    created_at REAL NOT NULL,
    scope TEXT NOT NULL,              -- "own": only their changes; "anyone": anyone's
    provider TEXT NOT NULL DEFAULT 'anthropic',   -- whose API key it is: "anthropic" or "openai"
    daily_limit INTEGER NOT NULL,
    paused INTEGER NOT NULL DEFAULT 0,
    hint TEXT NOT NULL,               -- the key's last four characters, to tell keys apart
    consent_version INTEGER NOT NULL,
    ciphertexts TEXT NOT NULL,        -- {reviewer server id: base64}, as the browser encrypted it
    state TEXT NOT NULL DEFAULT 'new',
    message TEXT NOT NULL DEFAULT '',
    state_at REAL,
    last_used REAL,
    total_reviews INTEGER NOT NULL DEFAULT 0,
    named INTEGER NOT NULL DEFAULT 0   -- whether the reviews it does name its owner, as they chose
);
CREATE INDEX IF NOT EXISTS reviewer_keys_owner ON reviewer_keys (owner);
CREATE TABLE IF NOT EXISTS reviewer_key_days (
    key TEXT NOT NULL,
    day TEXT NOT NULL,
    reviews INTEGER NOT NULL,
    PRIMARY KEY (key, day)
);
CREATE TABLE IF NOT EXISTS reviewer_key_uses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    key TEXT NOT NULL,
    at REAL NOT NULL,
    change INTEGER NOT NULL,          -- the change and patch set it was leased to review
    patch_set INTEGER,
    author TEXT                       -- whose patch set, when the key was open to anyone (counted below)
);
CREATE INDEX IF NOT EXISTS reviewer_key_uses_key ON reviewer_key_uses (key, at);
CREATE TABLE IF NOT EXISTS reviewer_key_author_days (
    author TEXT NOT NULL,             -- lowercased Gerrit username of the patch set's uploader
    day TEXT NOT NULL,
    reviews INTEGER NOT NULL,         -- reviews of their patch sets on keys open to anyone that day
    PRIMARY KEY (author, day)
);
"""
USES_SHOWN = 100   # the latest uses of a key its owner sees (and the Arena keeps)


def today(now: float) -> str:
    return datetime.datetime.fromtimestamp(now, datetime.timezone.utc).date().isoformat()


class ReviewerKeys:
    def __init__(self, database: Path, reviewer_dir: Path | None, clock=time.time):
        self.database = database
        self.registry = reviewer_dir / "reviewer-keys" / "servers.json" if reviewer_dir else None
        self.clock = clock
        with closing(self._connect()) as conn, conn:
            conn.executescript(SCHEMA)
            if "provider" not in {row[1] for row in conn.execute("PRAGMA table_info(reviewer_keys)")}:
                # Keys added before OpenAI keys were taken are all Anthropic keys.
                conn.execute("ALTER TABLE reviewer_keys ADD COLUMN provider TEXT NOT NULL DEFAULT 'anthropic'")
            if "named" not in {row[1] for row in conn.execute("PRAGMA table_info(reviewer_keys)")}:
                # Keys added before naming was a choice: their owners didn't agree to be named.
                conn.execute("ALTER TABLE reviewer_keys ADD COLUMN named INTEGER NOT NULL DEFAULT 0")
            if "author" not in {row[1] for row in conn.execute("PRAGMA table_info(reviewer_key_uses)")}:
                conn.execute("ALTER TABLE reviewer_key_uses ADD COLUMN author TEXT")
        self.anyone_per_author = ANYONE_PER_AUTHOR
        try:
            with (reviewer_dir / "reviewer.toml").open("rb") as f:
                self.anyone_per_author = int(tomllib.load(f).get("reviewer_keys", {}).get(
                    "anyone_daily_per_author", ANYONE_PER_AUTHOR))
        except (OSError, TypeError, ValueError, tomllib.TOMLDecodeError):
            pass

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.database, timeout=10)
        conn.execute("PRAGMA secure_delete = ON")   # a deleted key's ciphertext is overwritten, not left in the file
        conn.row_factory = sqlite3.Row
        return conn

    # ------------------------------------------------------------ the reviewer servers

    def servers(self) -> list[dict]:
        """The reviewer servers keys are encrypted for: id, public encryption key, token hash."""
        if self.registry is None or not self.registry.is_file():
            return []
        try:
            listed = json.loads(self.registry.read_text()).get("servers", [])
        except (OSError, ValueError):
            return []
        return [s for s in listed if isinstance(s, dict) and isinstance(s.get("id"), str)
                and isinstance(s.get("encryption_key"), str) and isinstance(s.get("token_sha256"), str)]

    def server_for(self, server_id: str | None, authorization: str | None) -> str | None:
        """The reviewer server a request comes from, if its token matches the hash in servers.json."""
        token = (authorization or "").removeprefix("Bearer ").strip()
        for server in self.servers():
            if server["id"] == server_id and token and hmac.compare_digest(
                    hashlib.sha256(token.encode()).hexdigest(), server["token_sha256"]):
                return server_id
        return None

    def setup(self) -> dict:
        """What the form needs: each server's public key, the wording to agree to, the limits."""
        return {"servers": [{"id": s["id"], "encryption_key": s["encryption_key"]} for s in self.servers()],
                "providers": [{"id": p, "name": name} for p, (name, _) in PROVIDERS.items()],
                "consent": {p: {scope: consent(p, scope) for scope in SCOPES} for p in PROVIDERS},
                "consent_version": CONSENT_VERSION, "max_daily": MAX_DAILY, "max_keys": MAX_PER_PERSON}

    # ------------------------------------------------------------ people's own keys

    def add(self, owner: str, payload: dict) -> dict:
        servers = {s["id"] for s in self.servers()}
        if not servers:
            raise ValueError("Reviewer keys aren't open yet: no reviewer server is set up to receive them.")
        scope = payload.get("scope")
        if scope not in SCOPES:
            raise ValueError("Choose whose changes the key reviews.")
        provider = payload.get("provider", "anthropic")
        if provider not in PROVIDERS:
            raise ValueError("Choose whose API key it is: Anthropic or OpenAI.")
        if payload.get("consent") is not True or payload.get("consent_version") != CONSENT_VERSION:
            raise ValueError("Tick the box to agree to how the key is used.")
        key_id, hint = payload.get("id"), payload.get("hint")
        if not isinstance(key_id, str) or not KEY_ID.fullmatch(key_id) or not isinstance(hint, str) \
                or not HINT.fullmatch(hint):
            raise ValueError("Invalid key.")
        limit = self._limit(payload.get("daily_limit"))
        named = payload.get("named", False)
        if type(named) is not bool:
            raise ValueError("Invalid key.")
        ciphertexts = payload.get("ciphertexts")
        if not isinstance(ciphertexts, dict) or set(ciphertexts) != servers:
            raise ValueError("The key must be encrypted for every reviewer server; reload the page and try again.")
        for value in ciphertexts.values():
            try:
                data = base64.b64decode(value, validate=True) if isinstance(value, str) else b""
                # Only the second format seals in the provider; the first is for Anthropic keys only.
                if not CIPHERTEXT_BYTES[0] <= len(data) <= CIPHERTEXT_BYTES[1] or \
                        data[0] not in ((1, 2) if provider == "anthropic" else (2,)):
                    raise ValueError
            except (ValueError, TypeError):
                raise ValueError("Invalid key.") from None
        with closing(self._connect()) as conn, conn:
            if conn.execute("SELECT COUNT(*) FROM reviewer_keys WHERE owner = ?", (owner,)).fetchone()[0] >= MAX_PER_PERSON:
                raise ValueError(f"You can have at most {MAX_PER_PERSON} reviewer keys; delete one first.")
            try:
                conn.execute("INSERT INTO reviewer_keys (id, owner, created_at, scope, provider, daily_limit, hint, "
                             "consent_version, ciphertexts, named) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                             (key_id, owner, self.clock(), scope, provider, limit, hint, CONSENT_VERSION,
                              json.dumps(ciphertexts), int(named)))
            except sqlite3.IntegrityError:
                raise ValueError("Invalid key.") from None
        return next(k for k in self.mine(owner) if k["id"] == key_id)

    @staticmethod
    def _limit(value: object) -> int:
        if type(value) is not int or not 1 <= value <= MAX_DAILY:
            raise ValueError(f"Reviews a day must be a whole number from 1 to {MAX_DAILY}.")
        return value

    def mine(self, owner: str) -> list[dict]:
        """Someone's keys, newest first, with what they've done. Never the ciphertext."""
        day = today(self.clock())
        with closing(self._connect()) as conn:
            rows = conn.execute(
                "SELECT k.*, COALESCE(d.reviews, 0) AS reviews_today FROM reviewer_keys k LEFT JOIN reviewer_key_days d "
                "ON d.key = k.id AND d.day = ? WHERE k.owner = ? ORDER BY k.created_at DESC", (day, owner)).fetchall()
            uses = {r["id"]: [{"change": u["change"], "patch_set": u["patch_set"], "at": u["at"]} for u in conn.execute(
                "SELECT change, patch_set, at FROM reviewer_key_uses WHERE key = ? ORDER BY at DESC, id DESC LIMIT ?",
                (r["id"], USES_SHOWN))] for r in rows}
        return [{"id": r["id"], "created_at": r["created_at"], "scope": r["scope"], "provider": r["provider"],
                 "daily_limit": r["daily_limit"], "named": bool(r["named"]),
                 "paused": bool(r["paused"]), "hint": r["hint"], "state": r["state"], "message": r["message"],
                 "state_at": r["state_at"], "last_used": r["last_used"], "reviews_today": r["reviews_today"],
                 "total_reviews": r["total_reviews"], "resting_until": self._resting_until(r),
                 "uses": uses[r["id"]]} for r in rows]

    def update(self, owner: str, payload: dict) -> None:
        """Change a key's daily limit, pause or resume it, or try a failed key again."""
        key_id = payload.get("id")
        changes, values = [], []
        if "daily_limit" in payload:
            changes.append("daily_limit = ?"); values.append(self._limit(payload["daily_limit"]))
        if "paused" in payload:
            if not isinstance(payload["paused"], bool):
                raise ValueError("Invalid change.")
            changes.append("paused = ?"); values.append(int(payload["paused"]))
        if "named" in payload:
            if type(payload["named"]) is not bool:
                raise ValueError("Invalid change.")
            changes.append("named = ?"); values.append(int(payload["named"]))
        if payload.get("retry") is True:
            changes.append("state = 'new', message = '', state_at = NULL")
        if not changes:
            raise ValueError("Nothing to change.")
        with closing(self._connect()) as conn, conn:
            if conn.execute(f"UPDATE reviewer_keys SET {', '.join(changes)} WHERE id = ? AND owner = ?",
                            (*values, key_id, owner)).rowcount != 1:
                raise KeyError(key_id)

    def delete(self, owner: str, key_id: object) -> None:
        with closing(self._connect()) as conn, conn:
            if conn.execute("DELETE FROM reviewer_keys WHERE id = ? AND owner = ?", (key_id, owner)).rowcount != 1:
                raise KeyError(key_id)
            conn.execute("DELETE FROM reviewer_key_days WHERE key = ?", (key_id,))
            conn.execute("DELETE FROM reviewer_key_uses WHERE key = ?", (key_id,))

    def forget(self, owner: str) -> dict:
        """Delete all of someone's reviewer keys (deleting their account): no server can lease them again."""
        with closing(self._connect()) as conn, conn:
            ids = [row[0] for row in conn.execute("SELECT id FROM reviewer_keys WHERE owner = ?", (owner,))]
            conn.executemany("DELETE FROM reviewer_key_days WHERE key = ?", [(i,) for i in ids])
            conn.executemany("DELETE FROM reviewer_key_uses WHERE key = ?", [(i,) for i in ids])
            conn.execute("DELETE FROM reviewer_keys WHERE owner = ?", (owner,))
        return {"reviewer_keys": len(ids)}

    # ------------------------------------------------------------ the reviewer servers' requests

    def _resting_until(self, row) -> float | None:
        """When a key that failed may be used again (None: it may now, or only once its owner retries)."""
        rest = STATES.get(row["state"])
        if not rest or row["state_at"] is None:
            return None
        until = row["state_at"] + rest
        return until if until > self.clock() else None

    def _usable(self, row) -> bool:
        if row["paused"] or row["reviews_today"] >= row["daily_limit"]:
            return False
        if row["state"] in STATES and STATES[row["state"]] is None:
            return False   # refused or unreadable: until its owner tries again
        return self._resting_until(row) is None

    def lease(self, server_id: str, change_owner: object, providers: object = None, change: object = None,
              patch_set: object = None) -> dict | None:
        """A key of one of `providers` for reviewing `change` (its patch set `patch_set`), by `change_owner`
        (their Gerrit username, which is their GitHub login, as the uploader of that patch set): their own
        first, else one open to anyone, at random, while they have had fewer than `anyone_per_author`
        reviews on such keys today. Counts the review against it, and records the use for its owner to see
        (`use`, which the server's report names). A server that names no providers predates OpenAI keys:
        Anthropic only."""
        if not isinstance(change_owner, str):
            change_owner = ""
        change = change if type(change) is int and change > 0 else None
        patch_set = patch_set if type(patch_set) is int and patch_set > 0 else None
        if providers is None:
            providers = ["anthropic"]
        if not isinstance(providers, list) or not all(p in PROVIDERS for p in providers):
            raise ValueError("Invalid providers.")
        now = self.clock()
        day = today(now)
        with closing(self._connect()) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            rows = conn.execute(
                "SELECT k.*, COALESCE(d.reviews, 0) AS reviews_today FROM reviewer_keys k LEFT JOIN reviewer_key_days d "
                "ON d.key = k.id AND d.day = ?", (day,)).fetchall()
            usable = [r for r in rows if r["provider"] in providers and self._usable(r)
                      and json.loads(r["ciphertexts"]).get(server_id)]
            own = [r for r in usable if change_owner and r["owner"].lower() == change_owner.lower()]
            author = None if own else change_owner.lower()   # counted only on keys open to anyone
            if author is not None:
                row = conn.execute("SELECT reviews FROM reviewer_key_author_days WHERE author = ? AND day = ?",
                                   (author, day)).fetchone()
                if row is not None and row["reviews"] >= self.anyone_per_author:
                    return None
            pool = own or [r for r in usable if r["scope"] == "anyone"]
            if not pool:
                return None
            chosen = random.choice(pool)
            if author is not None:
                conn.execute("INSERT INTO reviewer_key_author_days VALUES (?, ?, 1) ON CONFLICT (author, day) DO UPDATE "
                             "SET reviews = reviews + 1", (author, day))
            conn.execute("INSERT INTO reviewer_key_days VALUES (?, ?, 1) ON CONFLICT (key, day) DO UPDATE SET "
                         "reviews = reviews + 1", (chosen["id"], day))
            conn.execute("UPDATE reviewer_keys SET last_used = ?, total_reviews = total_reviews + 1 WHERE id = ?",
                         (now, chosen["id"]))
            use = None
            if change is not None:
                use = conn.execute("INSERT INTO reviewer_key_uses (key, at, change, patch_set, author) "
                                   "VALUES (?, ?, ?, ?, ?)", (chosen["id"], now, change, patch_set, author)).lastrowid
                conn.execute("DELETE FROM reviewer_key_uses WHERE key = ? AND id NOT IN (SELECT id FROM reviewer_key_uses "
                             "WHERE key = ? ORDER BY at DESC, id DESC LIMIT ?)", (chosen["id"], chosen["id"], USES_SHOWN))
        return {"id": chosen["id"], "owner": chosen["owner"], "scope": chosen["scope"], "provider": chosen["provider"],
                "named": bool(chosen["named"]), "use": use, "ciphertext": json.loads(chosen["ciphertexts"])[server_id]}

    def report(self, server_id: str, payload: object) -> bool:
        """How a key did: its new state (or "" to keep it), a message for its owner, and whether the review
        it was leased for used it (if not, the review is given back)."""
        if not isinstance(payload, dict):
            raise ValueError("Invalid report.")
        key_id, state = payload.get("id"), payload.get("state")
        if state not in (*STATES, ""):
            raise ValueError("Invalid report.")
        with closing(self._connect()) as conn, conn:
            row = conn.execute("SELECT ciphertexts FROM reviewer_keys WHERE id = ?", (key_id,)).fetchone()
            if row is None or server_id not in json.loads(row["ciphertexts"]):
                return False
            if state:
                conn.execute("UPDATE reviewer_keys SET state = ?, message = ?, state_at = ? WHERE id = ?",
                             (state, str(payload.get("message") or "")[:300], self.clock(), key_id))
            if payload.get("used") is False:
                conn.execute("UPDATE reviewer_key_days SET reviews = MAX(0, reviews - 1) WHERE key = ? AND day = ?",
                             (key_id, today(self.clock())))
                conn.execute("UPDATE reviewer_keys SET total_reviews = MAX(0, total_reviews - 1) WHERE id = ?", (key_id,))
                if type(payload.get("use")) is int:   # not a use after all: off its owner's list
                    used = conn.execute("SELECT author, at FROM reviewer_key_uses WHERE id = ? AND key = ?",
                                        (payload["use"], key_id)).fetchone()
                    if used is not None and used["author"] is not None:   # nor against its author's daily count
                        conn.execute("UPDATE reviewer_key_author_days SET reviews = MAX(0, reviews - 1) "
                                     "WHERE author = ? AND day = ?", (used["author"], today(used["at"])))
                    conn.execute("DELETE FROM reviewer_key_uses WHERE id = ? AND key = ?", (payload["use"], key_id))
        return True
