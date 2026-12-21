"""Public status page for the Core server.

Served at /status (through Caddy in production, on its own port in a
local trial). Every minute it checks:

- Gerrit answers;
- free disk space on the volume that holds Gerrit's data;
- days until the HTTPS certificate expires (production only);
- whether the GitHub mirror has the same `main` as Gerrit;
- changes waiting for a reviewer server, and how long the oldest has waited,
  and apart from them, changes the reviewer looked at but couldn't vote on in
  full, which need a person;
- when each reviewer server last voted;
- recently merged changes;
- on a server: whether automatic updates from the meta repository are
  running and succeeding, and, if ARENA_URL is set, whether the Arena
  answers and is updating (read from its public address, wherever it runs).

It reads Gerrit only as an anonymous visitor and never sees Gerrit's
config files or secrets.

    /status          the page
    /status/health   200 if every check passes, 503 otherwise (for an uptime monitor)
    /status/json     the same data as JSON
"""

from __future__ import annotations

import csv
import datetime as dt
import io
import html
import json
import os
import re
import shutil
import socket
import ssl
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from dashboard import STYLE as DASHBOARD_STYLE, render_pipeline, render_observatory
from metrics import aggregate
from pipeline import fetch_changes
from versions import pinned_versions
from observatory import collect as collect_observatory

GERRIT = os.environ.get("GERRIT_URL", "http://gerrit:8080").rstrip("/")
PUBLIC_URL = os.environ.get("PUBLIC_URL", "").rstrip("/")
PROJECT = os.environ.get("PROJECT_NAME", "PhyslibFrontier")
MIRROR_URL = os.environ.get("MIRROR_URL", "")
MIRROR_ENABLED = os.environ.get("MIRROR_ENABLED") == "yes"
TLS_HOST = os.environ.get("TLS_HOST", "")          # e.g. frontier.physlib.io; empty = no HTTPS check
TLS_CONNECT = os.environ.get("TLS_CONNECT", "caddy:443")
DISK_PATH = os.environ.get("DISK_PATH", "/data")
ARENA_URL = os.environ.get("ARENA_URL", "").rstrip("/")   # the Arena's public address; empty = don't show it
UPDATE_STATE = os.environ.get("UPDATE_STATE", "")          # file written by Core/server/update
UPDATE_STALE = dt.timedelta(minutes=30)                    # the updater runs every 5 minutes
BACKUP_STATE = os.environ.get("BACKUP_STATE", "")          # file written by Core/server/backup
BACKUP_STALE = dt.timedelta(hours=36)                      # the backup runs every night
INTERVAL = 60
WAIT_WARN = dt.timedelta(hours=1)         # a change waiting longer than this for review
MIRROR_LAG_WARN = dt.timedelta(minutes=15)
CERT_WARN_DAYS = 14
DISK_WARN_FRACTION = 0.10

OK, WARN, FAIL, OFF = "ok", "warn", "fail", "off"


def now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def gerrit_get(path: str):
    with urllib.request.urlopen(f"{GERRIT}{path}", timeout=20) as response:
        text = response.read().decode()
    return json.loads(text[4:] if text.startswith(")]}'") else text)


def gerrit_bytes(path: str, limit: int) -> bytes:
    with urllib.request.urlopen(f"{GERRIT}{path}", timeout=20) as response:
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError("Gerrit file exceeds collection size limit")
    return data


def gerrit_time(value: str) -> dt.datetime:
    # Gerrit timestamps look like "2026-12-02 06:40:49.000000000" (UTC).
    return dt.datetime.strptime(value[:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=dt.timezone.utc)


def ago(moment: dt.datetime | None) -> str:
    if moment is None:
        return "never"
    seconds = int((now() - moment).total_seconds())
    for unit, size in (("day", 86400), ("hour", 3600), ("minute", 60)):
        if seconds >= size:
            count = seconds // size
            return f"{count} {unit}{'s' if count != 1 else ''} ago"
    return "just now"


# --- Checks ------------------------------------------------------------------------

def check_gerrit() -> dict:
    started = time.monotonic()
    try:
        version = gerrit_get("/config/server/version")
        millis = int((time.monotonic() - started) * 1000)
        return {"state": OK, "summary": f"Gerrit {version} answered in {millis} ms"}
    except (urllib.error.URLError, OSError, ValueError) as error:
        return {"state": FAIL, "summary": f"Gerrit is not answering ({type(error).__name__})"}


def check_disk() -> dict:
    usage = shutil.disk_usage(DISK_PATH)
    free = usage.free / usage.total
    state = OK if free >= DISK_WARN_FRACTION else WARN
    return {"state": state, "summary": f"{usage.free / 1e9:.1f} GB free of {usage.total / 1e9:.0f} GB ({free:.0%})"}


def check_certificate() -> dict:
    if not TLS_HOST:
        return {"state": OFF, "summary": "No HTTPS in a local trial"}
    host, _, port = TLS_CONNECT.partition(":")
    try:
        context = ssl.create_default_context()
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
        with socket.create_connection((host, int(port or 443)), timeout=10) as raw:
            with context.wrap_socket(raw, server_hostname=TLS_HOST) as tls:
                der = tls.getpeercert(binary_form=True)
        with tempfile.NamedTemporaryFile("w", suffix=".pem") as pem:
            pem.write(ssl.DER_cert_to_PEM_cert(der))
            pem.flush()
            decoded = ssl._ssl._test_decode_cert(pem.name)  # stdlib has no public parser
        expires = dt.datetime.fromtimestamp(ssl.cert_time_to_seconds(decoded["notAfter"]), dt.timezone.utc)
        issuer_fields = dict(item[0] for item in decoded.get("issuer", ()))
        issuer = issuer_fields.get("organizationName") or issuer_fields.get("commonName") or "unknown issuer"
        left = expires - now()
        days = left.days
        state = OK if days >= CERT_WARN_DAYS else WARN if left.total_seconds() > 0 else FAIL
        when = f"{days} days" if days >= 1 else f"{max(0, int(left.total_seconds() // 3600))} hours"
        return {"state": state, "summary": f"Expires in {when} ({expires:%Y-%m-%d}), issued by {issuer}"}
    except (OSError, ssl.SSLError, ValueError, KeyError) as error:
        return {"state": FAIL, "summary": f"Could not read the certificate ({type(error).__name__})"}


def check_arena() -> dict:
    started = time.monotonic()
    try:
        with urllib.request.urlopen(f"{ARENA_URL}/healthz", timeout=10):
            pass
        return {"state": OK, "summary": f"Arena answered in {int((time.monotonic() - started) * 1000)} ms"}
    except (urllib.error.URLError, OSError) as error:
        return {"state": FAIL, "summary": f"The Arena is not answering ({type(error).__name__})"}


def read_local_update_record() -> dict | None:
    """The record Core/server/update leaves after every run."""
    try:
        with open(UPDATE_STATE) as handle:
            return json.load(handle)
    except FileNotFoundError:
        return None


def read_arena_update_record() -> dict | None:
    """The same record for the Arena, which it publishes at /server/update.json."""
    try:
        with urllib.request.urlopen(f"{ARENA_URL}/server/update.json", timeout=10) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return None
        raise OSError(f"HTTP {error.code}") from None


def check_updates(read) -> dict:
    try:
        record = read()
    except (OSError, ValueError):
        return {"state": WARN, "summary": "Could not read the automatic-update record"}
    if record is None:
        return {"state": WARN, "summary": "No automatic update has run yet"}
    checked = dt.datetime.fromisoformat(record["checked"])
    commit = str(record.get("commit", ""))[:7]
    if record.get("result") != "ok":
        return {"state": WARN, "summary": f"Last update {ago(checked)} did not apply: {record.get('message', 'unknown error')}"
                                          f" (running {commit})"}
    if now() - checked > UPDATE_STALE:
        return {"state": WARN, "summary": f"Updates last checked {ago(checked)}; the timer may have stopped (running {commit})"}
    deployed = dt.datetime.fromisoformat(record["deployed"]) if record.get("deployed") else None
    return {"state": OK, "summary": f"Running {commit}, deployed {ago(deployed)}; last checked {ago(checked)}"}


def check_backup(read) -> dict:
    """The last nightly backup (Core/server/backup): failed, too old, or only on this disk."""
    try:
        record = read()
    except (OSError, ValueError):
        return {"state": WARN, "summary": "Could not read the backup record"}
    if record is None:
        return {"state": WARN, "summary": "No backup has run yet"}
    when = dt.datetime.fromisoformat(record["time"])
    if record.get("result") != "ok":
        return {"state": WARN, "summary": f"The last backup, {ago(when)}, failed: {record.get('message', 'unknown error')}"}
    if now() - when > BACKUP_STALE:
        return {"state": WARN, "summary": f"The last backup was {ago(when)}; the nightly timer may have stopped"}
    if record.get("offsite") != "yes":   # off, like mirroring when it isn't set up: shown, but not unhealthy
        return {"state": OFF, "summary": f"Backed up {ago(when)}, only on this server's disk: no off-site copy (set BACKUP_REMOTE)"}
    return {"state": OK, "summary": f"Backed up {ago(when)}: {record.get('message', '')}"}


def read_backup_record() -> dict | None:
    try:
        with open(BACKUP_STATE) as handle:
            return json.load(handle)
    except FileNotFoundError:
        return None


_mirror_mismatch_since: dt.datetime | None = None


def ls_remote_main(url: str) -> str:
    result = subprocess.run(["git", "ls-remote", url, "refs/heads/main"],
                            capture_output=True, text=True, timeout=30,
                            env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
    if result.returncode:
        raise RuntimeError("git ls-remote failed")
    return result.stdout.split()[0] if result.stdout.strip() else ""


def check_mirror() -> dict:
    global _mirror_mismatch_since
    if not MIRROR_ENABLED:
        return {"state": OFF, "summary": "Mirroring to GitHub is off"}
    try:
        ours = ls_remote_main(f"{GERRIT}/{PROJECT}")
        theirs = ls_remote_main(MIRROR_URL)
    except (RuntimeError, subprocess.TimeoutExpired, OSError):
        return {"state": WARN, "summary": "Could not compare with the GitHub mirror"}
    if ours == theirs:
        _mirror_mismatch_since = None
        return {"state": OK, "summary": f"GitHub mirror has the same main ({ours[:7]})"}
    _mirror_mismatch_since = _mirror_mismatch_since or now()
    behind = now() - _mirror_mismatch_since
    state = WARN if behind > MIRROR_LAG_WARN else OK
    return {"state": state,
            "summary": f"GitHub mirror is behind (Gerrit {ours[:7]}, mirror {theirs[:7] or 'empty'}); first noticed {ago(_mirror_mismatch_since)}"}


REVIEWER_TAG = "autogenerated:physlib-reviewer"
VERDICT_VOTE = re.compile(r"\b(Security-Check|Verified|Code-Review)([+-]\d)")


def review_state(change: dict) -> str:
    """Where a change ready for review stands with the reviewer servers: "waiting" (no verdict on its
    current patch set yet), "needs_person" (the latest verdict voted on none or only some labels, all in
    favour: the reviewer couldn't finish, or couldn't vote on part), or "reviewed"."""
    revision = (change.get("revisions") or {}).get(change.get("current_revision")) or {}
    patch_set = revision.get("_number")
    verdicts = sorted((m for m in change.get("messages") or []
                       if m.get("tag") == REVIEWER_TAG and m.get("_revision_number") == patch_set),
                      key=lambda m: m.get("date", ""))
    if not verdicts:
        return "waiting"
    text = verdicts[-1].get("message") or ""
    votes = {label: int(value) for label, value in VERDICT_VOTE.findall(text.splitlines()[0] if text else "")}
    if any(value < 0 for value in votes.values()) or (len(votes) == 3 and all(v > 0 for v in votes.values())):
        return "reviewed"
    return "needs_person"


def review_activity() -> tuple[dict, dict, list[dict], list[dict]]:
    """Waiting changes, changes that need a person, last vote per reviewer server, recent merges.
    Work-in-progress changes (writers' claims among them) aren't waiting for anyone."""
    options = ("DETAILED_LABELS", "DETAILED_ACCOUNTS", "MESSAGES", "CURRENT_REVISION")
    open_changes = fetch_changes(gerrit_get, f"project:{PROJECT} status:open -is:wip", options)
    waiting, needs_person = [], []
    for change in open_changes:
        where = review_state(change)
        if where == "waiting":
            waiting.append(gerrit_time(change["updated"]))
        elif where == "needs_person":
            needs_person.append(change["_number"])
    if needs_person:
        person_check = {"state": WARN, "summary": f"{len(needs_person)} the reviewer couldn't vote on in full: "
                        + ", ".join(str(number) for number in sorted(needs_person)[:10])
                        + ("…" if len(needs_person) > 10 else "")}
    else:
        person_check = {"state": OK, "summary": "No changes need a person"}
    if waiting:
        oldest = min(waiting)
        state = WARN if now() - oldest > WAIT_WARN else OK
        summary = f"{len(waiting)} waiting for a reviewer server; oldest updated {ago(oldest)}"
    else:
        state, summary = OK, "No changes waiting for a reviewer server"
    waiting_check = {"state": state, "summary": summary}

    recent = fetch_changes(gerrit_get, f"project:{PROJECT} -age:30d", options)
    last_vote: dict[str, dt.datetime] = {}
    for change in recent:
        for vote in change.get("labels", {}).get("Verified", {}).get("all", []):
            # Only reviewer servers (Certified Reviewers) can vote Verified.
            if vote.get("value") and vote.get("date"):
                name = vote.get("username") or vote.get("name") or f"account {vote.get('_account_id')}"
                moment = gerrit_time(vote["date"])
                if name not in last_vote or moment > last_vote[name]:
                    last_vote[name] = moment
    reviewers = [{"name": name, "last_vote": moment.isoformat(), "ago": ago(moment)}
                 for name, moment in sorted(last_vote.items(), key=lambda item: item[1], reverse=True)]

    query = urllib.parse.quote(f"project:{PROJECT} status:merged")
    merged = gerrit_get(f"/changes/?q={query}&n=10") or []
    merges = [{"number": c["_number"], "subject": c["subject"],
               "ago": ago(gerrit_time(c.get("submitted") or c["updated"])),
               "url": f"{PUBLIC_URL}/c/{PROJECT}/+/{c['_number']}"} for c in merged]
    return waiting_check, person_check, reviewers, merges


# --- State ----------------------------------------------------------------------------

STATE: dict = {"checked": None, "checks": {}, "reviewers": [], "merges": [],
               "pipeline": {"checked": None, "error": None},
               "versions": {"checked": None, "error": None},
               "observatory": {"checked": None, "error": None}}
LOCK = threading.Lock()


def refresh() -> None:
    checks = {
        "Gerrit": check_gerrit(),
        "Disk": check_disk(),
        "HTTPS certificate": check_certificate(),
        "GitHub mirror": check_mirror(),
    }
    if UPDATE_STATE:
        checks["Core updates"] = check_updates(read_local_update_record)
    if BACKUP_STATE:
        checks["Backups"] = check_backup(read_backup_record)
    if ARENA_URL:
        checks["Arena"] = check_arena()
        checks["Arena updates"] = check_updates(read_arena_update_record)
    reviewers, merges = [], []
    if checks["Gerrit"]["state"] == OK:
        try:
            checks["Review queue"], checks["Needs a person"], reviewers, merges = review_activity()
        except (urllib.error.URLError, OSError, ValueError, KeyError) as error:
            checks["Review queue"] = {"state": WARN, "summary": f"Could not read changes ({type(error).__name__})"}
    else:
        checks["Review queue"] = {"state": WARN, "summary": "Unknown while Gerrit is down"}
    with LOCK:
        STATE.update(checked=now().isoformat(timespec="seconds"), checks=checks,
                     reviewers=reviewers, merges=merges)


def refresh_pipeline() -> None:
    """Collect statistics independently of health checks; retain the last good sample."""
    try:
        options = ("DETAILED_LABELS", "DETAILED_ACCOUNTS", "MESSAGES",
                   "CURRENT_REVISION", "CURRENT_COMMIT", "CURRENT_FILES")
        changes = fetch_changes(gerrit_get,
                                f"project:{PROJECT} (status:open OR -age:30d)", options)
        checked = now()
        activity = aggregate(changes, checked)
    except Exception as error:
        # Do not publish raw review messages or error details.
        print(f"[status] pipeline refresh failed: {type(error).__name__}", flush=True)
        with LOCK:
            STATE["pipeline"]["error"] = "Pipeline statistics unavailable on the last refresh"
        return
    with LOCK:
        STATE["pipeline"] = {"checked": checked.isoformat(timespec="seconds"),
                             "error": None, **activity}


def refresh_versions() -> None:
    """Read only pinned source configuration, not the worker's installed software."""
    with LOCK:
        previous = dict(STATE["versions"])
    try:
        versions = pinned_versions(gerrit_get, gerrit_bytes, PROJECT, previous)
    except Exception as error:
        print(f"[status] version refresh failed: {type(error).__name__}", flush=True)
        with LOCK:
            STATE["versions"]["error"] = "Lean toolchain unavailable on the last refresh"
        return
    with LOCK:
        STATE["versions"] = {"checked": now().isoformat(timespec="seconds"),
                             "error": None, **versions}


def refresh_observatory() -> None:
    """Read immutable merged source independently of pipeline and health checks."""
    try:
        branch = gerrit_get("/projects/" + urllib.parse.quote(PROJECT, safe="") + "/branches/main")
        revision = branch["revision"]
        with LOCK:
            previous = dict(STATE["observatory"])
        if previous.get("revision") == revision and previous.get("checked"):
            checked = dt.datetime.fromisoformat(previous["checked"])
            if not previous.get("error") and now() - checked < dt.timedelta(hours=1):
                return
        data = collect_observatory(f"{GERRIT}/{urllib.parse.quote(PROJECT, safe='')}",
                                   now(), revision)
    except Exception as error:
        print(f"[status] observatory refresh failed: {type(error).__name__}", flush=True)
        with LOCK:
            STATE["observatory"]["error"] = "Source statistics unavailable on the last refresh"
        return
    with LOCK:
        STATE["observatory"] = {"checked": now().isoformat(timespec="seconds"),
                                 "error": None, **data}


def observatory_loop() -> None:
    while True:
        refresh_observatory()
        time.sleep(600)


def pipeline_loop() -> None:
    while True:
        refresh_pipeline()
        refresh_versions()
        time.sleep(INTERVAL)


def loop() -> None:
    while True:
        try:
            refresh()
        except Exception as error:  # keep serving the last good state
            print(f"[status] refresh failed: {error!r}", flush=True)
        time.sleep(INTERVAL)


# Shown on the page, but not outages: an uptime monitor on /status/health shouldn't page anyone for them.
NOT_HEALTH = {"Needs a person"}


def healthy() -> bool:
    with LOCK:
        return bool(STATE["checks"]) and all(c["state"] in (OK, OFF) for name, c in STATE["checks"].items()
                                             if name not in NOT_HEALTH)


# --- Page ------------------------------------------------------------------------------

STYLE = """
:root{--bg:#F7F6F2;--card:#fff;--ink:#2C2C2A;--muted:#6B6A66;--line:#E4E2DA;
--ok:#0F6E56;--ok-bg:#E1F5EE;--warn:#8A5A00;--warn-bg:#FBF1DC;--fail:#993C1D;--fail-bg:#FAECE7;--off-bg:#F1EFE8}
@media (prefers-color-scheme:dark){:root{--bg:#161614;--card:#1F1F1C;--ink:#ECEAE4;--muted:#A3A19A;--line:#34332F;
--ok:#5DCAA5;--ok-bg:#0D2A22;--warn:#E8B85C;--warn-bg:#2E2412;--fail:#F0997B;--fail-bg:#33180F;--off-bg:#2A2926}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 system-ui,-apple-system,sans-serif}
main{max-width:1100px;margin:0 auto;padding:32px 20px 48px}
h1{font-size:22px;margin:0 0 4px}h2{font-size:15px;margin:28px 0 10px}
.sub{color:var(--muted);margin:0 0 20px;font-size:14px}
.banner{padding:14px 18px;border-radius:10px;font-weight:600;margin-bottom:20px}
.banner.ok{background:var(--ok-bg);color:var(--ok)}.banner.bad{background:var(--warn-bg);color:var(--warn)}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;overflow:hidden}
.row{display:flex;gap:14px;align-items:baseline;padding:11px 16px;border-top:1px solid var(--line)}
.row:first-child{border-top:0}.name{width:150px;flex:none;font-weight:600}.what{flex:1;color:var(--ink)}
.pill{flex:none;font-size:12px;font-weight:600;padding:2px 9px;border-radius:999px;text-transform:uppercase;letter-spacing:.03em}
.pill.ok{background:var(--ok-bg);color:var(--ok)}.pill.warn{background:var(--warn-bg);color:var(--warn)}
.pill.fail{background:var(--fail-bg);color:var(--fail)}.pill.off{background:var(--off-bg);color:var(--muted)}
.muted{color:var(--muted)}a{color:inherit}code,.what{overflow-wrap:anywhere}
 .sections{display:flex;flex-wrap:wrap;gap:16px;margin:0 0 20px;font-size:14px;color:var(--muted)}
footer{margin-top:28px;color:var(--muted);font-size:13px}
.experimental{margin:0;padding:7px 16px;text-align:center;font-size:14px;background:var(--warn-bg);border-bottom:1px solid var(--line)}
.experimental strong{color:var(--warn)}
@media (max-width:560px){.row{flex-wrap:wrap}.name{width:auto}}
"""

LABELS = {OK: "OK", WARN: "Check", FAIL: "Down", OFF: "Off"}


def render_versions(versions: dict) -> str:
    if not versions.get("revision"):
        return '<p class="sub">Configured Lean toolchain unavailable.</p>'
    lean = html.escape(versions["lean"])
    note = " (last refresh failed; cached value)" if versions.get("error") else ""
    return f'<p class="sub">Configured Lean toolchain: <code>{lean}</code>{note}.</p>'


def render() -> str:
    esc = html.escape
    with LOCK:
        state = json.loads(json.dumps(STATE))
    if not state["checks"]:
        body = '<p class="sub">Running the first checks…</p>'
    else:
        good = all(c["state"] in (OK, OFF) for c in state["checks"].values())
        banner = ('<div class="banner ok">All systems normal</div>' if good
                  else '<div class="banner bad">Something needs attention</div>')
        checks = "".join(
            f'<div class="row"><span class="name">{esc(name)}</span><span class="what">{esc(c["summary"])}</span>'
            f'<span class="pill {c["state"]}">{LABELS[c["state"]]}</span></div>'
            for name, c in state["checks"].items())
        reviewers = "".join(
            f'<div class="row"><span class="name">{esc(r["name"])}</span><span class="what">last voted {esc(r["ago"])}</span></div>'
            for r in state["reviewers"]) or '<div class="row"><span class="what muted">No reviewer votes in the last 30 days</span></div>'
        merges = "".join(
            f'<div class="row"><span class="name"><a href="{esc(m["url"])}">#{m["number"]}</a></span>'
            f'<span class="what">{esc(m["subject"])}</span><span class="muted">{esc(m["ago"])}</span></div>'
            for m in state["merges"]) or '<div class="row"><span class="what muted">Nothing merged through review yet</span></div>'
        body = (f'<section id="health">{banner}<div class="card">{checks}</div></section>'
                + render_versions(state["versions"])
                + render_pipeline(state["pipeline"])
                + render_observatory(state["observatory"])
                + f'<h2 id="reviewers">Reviewer servers</h2><div class="card">{reviewers}</div>'
                f'<h2>Recently merged</h2><div class="card">{merges}</div>')
    checked = state["checked"] or "not yet"
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="refresh" content="60">
<title>Server status · PhyslibFrontier</title><style>{STYLE}{DASHBOARD_STYLE}</style></head><body>
<p class="experimental" role="note"><strong>Experimental.</strong> PhyslibFrontier is an early-stage experiment. Features may change or break without notice.</p><main>
<h1>Server status</h1><p class="sub">PhyslibFrontier · <a href="{esc(PUBLIC_URL or '/')}">open Gerrit</a></p>
<nav class="sections" aria-label="Dashboard sections"><a href="#health">Health</a><a href="#pipeline">Pipeline</a><a href="#science">Science</a><a href="#library">Library</a><a href="#reviewers">Reviewers</a></nav>
{body}
<footer>Checked {esc(checked)} UTC, every minute. Machine-readable: <a href="/status/json">/status/json</a> · <a href="/status/pipeline.csv">Daily CSV</a> · <a href="/status/observatory.csv">Source CSV</a> ·
uptime monitors: <a href="/status/health">/status/health</a></footer>
</main></body></html>"""


def observatory_csv(data: dict) -> str | None:
    if not data.get("history"):
        return None
    columns = ("revision", "committed_at", "files", "lines", "definitions", "results", "types",
               "questions", "solution_evidence", "partial_evidence", "no_evidence", "directions",
               "papers", "annotation_records")
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow((*columns, "collected_at", "stale", "history_covers_30_days"))
    for row in data["history"]:
        writer.writerow((*[row[k] for k in columns], data["checked"], bool(data.get("error")),
                         data["history_covers_30_days"]))
    return output.getvalue()


def pipeline_csv(pipeline: dict) -> str | None:
    """Daily counts with the collection timestamp and completeness indicators."""
    if not pipeline.get("days"):
        return None
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(("date_utc", "created", "merged", "abandon_events",
                     "collected_at", "stale", "missing_fields"))
    missing = any(pipeline.get("missing_timestamps", {}).values()) or any(pipeline.get("data_gaps", {}).values())
    for day in pipeline["days"]:
        writer.writerow((day["date"], day["created"], day["merged"], day.get("abandoned", ""),
                         pipeline["checked"], bool(pipeline.get("error")), missing))
    return output.getvalue()


class Handler(BaseHTTPRequestHandler):
    def send(self, status: int, body: str, kind: str) -> None:
        data = body.encode()
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        path = self.path.split("?")[0].rstrip("/")
        if path in ("", "/status"):
            self.send(200, render(), "text/html; charset=utf-8")
        elif path == "/status/health":
            ok = healthy()
            self.send(200 if ok else 503, "ok\n" if ok else "attention needed\n", "text/plain")
        elif path == "/status/json":
            with LOCK:
                self.send(200, json.dumps(STATE, indent=1), "application/json")
        elif path == "/status/observatory.csv":
            with LOCK:
                body = observatory_csv(STATE["observatory"])
            if body is None:
                self.send(503, "Source statistics unavailable\n", "text/plain")
            else:
                self.send(200, body, "text/csv; charset=utf-8")
        elif path == "/status/pipeline.csv":
            with LOCK:
                body = pipeline_csv(STATE["pipeline"])
            if body is None:
                self.send(503, "Pipeline statistics unavailable\n", "text/plain")
            else:
                self.send(200, body, "text/csv; charset=utf-8")
        else:
            self.send(404, "not found\n", "text/plain")

    def log_message(self, *_args) -> None:
        pass


def main() -> None:
    threading.Thread(target=loop, daemon=True).start()
    threading.Thread(target=pipeline_loop, daemon=True).start()
    threading.Thread(target=observatory_loop, daemon=True).start()
    ThreadingHTTPServer(("0.0.0.0", 8000), Handler).serve_forever()


if __name__ == "__main__":
    main()
