"""PhyslibArena: suggest questions, directions and papers for PhyslibFrontier.

Signed-in people submit a question, a direction or a paper (by its arXiv
ID). It waits in a holding area until a maintainer approves or rejects it.
Approving it opens a change on the Core server that adds Questions/<id>/Question.md,
Directions/<id>.md or Papers/<arXiv id>/_defaults.json; once the reviewers
merge it, the Arena lists it, and the writer and reviewer agents read it
from the repository. The agents never talk to the Arena. A paper's page
shows how its results link to the library (Papers/<arXiv id>/links.jsonl).

    python3 backend/server.py                   local trial, read-only
    python3 backend/server.py --dev-login NAME  local trial, signed in as NAME

On a server it runs from Arena/server (see Arena/server/README.md).
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import re
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import arxiv
from activity import Activity
from reviewing import Reviewing
from behaviour import Behaviour
from core import ITEM_ID, Core, CoreError, slug, title_of
from reviewer_keys import ReviewerKeys
from github_auth import AuthError, GithubAuth, GithubUser
from papers import PAPER_ID, folder_name
from submissions import NOTE_LIMIT, Submissions, clean_text
from votes import Votes

ROOT = Path(__file__).resolve().parent.parent
REQUEST_LIMIT = 32_768
STATIC_FILES = {
    "/": "index.html",
    "/index.html": "index.html",
    "/app.js": "app.js",
    "/landing-ripple.js": "landing-ripple.js",
    "/reviewer-key-encrypt.js": "reviewer-key-encrypt.js",   # encrypts a reviewer key in the browser
    "/styles.css": "styles.css",
    "/physlib-theme.css": "physlib-theme.css",
    "/physlib-navbar.js": "physlib-navbar.js",
    "/fonts/geist-latin.woff2": "fonts/geist-latin.woff2",
    "/fonts/geist-mono-latin.woff2": "fonts/geist-mono-latin.woff2",
}
MODERATED_FILE_LIMIT = 20_000      # as the reviewers allow for a file from the Arena
LOGIN = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})")


def item_file(kind: str, item_id: str) -> str:
    return f"Questions/{item_id}/Question.md" if kind == "question" else f"Directions/{item_id}.md"


def item_content(submission, maintainer: str) -> str:
    day = datetime.fromtimestamp(submission.created_at, timezone.utc).strftime("%Y-%m-%d")
    return (f"# {submission.title}\n\n{submission.text}\n\n---\n\n"
            f"Proposed by [@{submission.author}](https://github.com/{submission.author}) on PhyslibArena, {day}. "
            f"Approved by [@{maintainer}](https://github.com/{maintainer}).\n")


def make_handler(*, frontend: Path, submissions: Submissions, votes: Votes, core: Core, auth: GithubAuth | None,
                 maintainers: set[str], public_origin: str | None, dev_login: str | None,
                 mirror_url: str = "https://github.com/physlib-community/PhyslibFrontier_mirror",
                 reviewer_dir: Path | None = None, data_dir: Path = ROOT / "backend" / ".local",
                 reviewer_keys: ReviewerKeys | None = None, behaviour_dir: Path | None = None):
    signing_in = auth is not None or dev_login is not None
    # Third-party libraries kept in the repository (KaTeX, for the maths in questions and papers),
    # served from the Arena itself so the page loads no scripts from elsewhere.
    static_files = dict(STATIC_FILES)
    for file in sorted((frontend / "vendor").rglob("*")):
        if file.is_file() and not file.is_symlink():
            relative = file.relative_to(frontend).as_posix()
            static_files[f"/{relative}"] = relative
    activity = Activity(core.public_url, core.api_url, core.project, reviewer_dir=reviewer_dir)
    reviewing = Reviewing(reviewer_dir, data_dir)
    # The behaviour files sit next to the Reviewer folder in the checkout (and in the container).
    behaviour = Behaviour(behaviour_dir or (reviewer_dir.parent / "Behaviour" if reviewer_dir else None))
    # Reviewer keys, kept as ciphertext in their own database (reviewer_keys.py).
    reviewer_keys = reviewer_keys or ReviewerKeys(data_dir / "reviewer-keys.sqlite3", reviewer_dir)

    def submission_activity(submission, viewer: str | None, maintainer: bool) -> dict:
        """A submission as the dashboard shows it. Until a maintainer approves it, only they and its author
        see its title: the dashboard is public, and what's in the holding area hasn't been checked yet."""
        shown = submission.status == "approved" or maintainer or viewer == submission.author
        return {"id": submission.id, "kind": submission.kind, "author": submission.author,
                "status": submission.status, "title": submission.title if shown else None,
                "created_at": submission.created_at, "decided_at": submission.decided_at,
                "decided_by": submission.decided_by, "item_id": submission.item_id,
                "change_url": submission.change_url}

    class Handler(BaseHTTPRequestHandler):
        server_version = "PhyslibArena"
        sys_version = ""
        timeout = 30  # drop clients that stop sending

        # ------------------------------------------------------------ helpers

        def send(self, status: int, body: bytes, content_type: str, *headers: tuple[str, str]) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cache-Control", "no-store" if content_type.startswith("application/json") else "no-cache")
            for name, value in headers:
                self.send_header(name, value)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def json(self, status: int, data: object, *headers: tuple[str, str]) -> None:
            self.send(status, json.dumps(data).encode(), "application/json; charset=utf-8", *headers)

        def redirect(self, location: str, *headers: tuple[str, str]) -> None:
            self.send_response(HTTPStatus.FOUND)
            self.send_header("Location", location)
            self.send_header("Content-Length", "0")
            for name, value in headers:
                self.send_header(name, value)
            self.end_headers()

        def user(self) -> GithubUser | None:
            if dev_login:
                return GithubUser("0", dev_login)
            return auth.user(self.headers.get("Cookie")) if auth else None

        def read_json(self) -> dict:
            if self.headers.get_content_type() != "application/json":
                raise ValueError("Use a JSON request.")
            length = int(self.headers.get("Content-Length") or 0)
            if not 0 < length <= REQUEST_LIMIT:
                raise ValueError("Invalid request size.")
            try:
                data = json.loads(self.rfile.read(length))
            except (ValueError, RecursionError):
                raise ValueError("Invalid request.") from None
            if not isinstance(data, dict):
                raise ValueError("Invalid request.")
            return data

        def log_message(self, fmt, *args):
            # Never log query strings: the sign-in callback carries a one-time code.
            status = args[1] if len(args) > 1 else ""
            super().log_message('"%s %s" %s', self.command, urlsplit(self.path).path, status)

        # ------------------------------------------------------------ GET

        def do_HEAD(self):
            self.do_GET()

        def do_GET(self):
            url = urlsplit(self.path)
            path = url.path
            if path == "/healthz":
                return self.json(HTTPStatus.OK, {"ok": True})
            if path in static_files:
                file = frontend / static_files[path]
                kind = mimetypes.guess_type(file.name)[0] or "application/octet-stream"
                if kind.startswith("text/") or kind.endswith("javascript"):
                    kind += "; charset=utf-8"
                return self.send(HTTPStatus.OK, file.read_bytes(), kind)
            if path == "/auth/github/start" and auth:
                location, cookie = auth.start(parse_qs(url.query).get("return", [""])[0])
                return self.redirect(location, ("Set-Cookie", cookie))
            if path == "/auth/github/callback" and auth:
                query = parse_qs(url.query)
                try:
                    location, cookie = auth.complete(self.headers.get("Cookie"), query.get("state", [""])[0],
                                                     query.get("code", [""])[0])
                    return self.redirect(location, ("Set-Cookie", cookie), ("Set-Cookie", auth.clear_flow_cookie()))
                except AuthError as error:
                    return self.send(HTTPStatus.BAD_REQUEST, str(error).encode(), "text/plain; charset=utf-8",
                                     ("Set-Cookie", auth.clear_flow_cookie()))
            if path == "/auth/github/logout":
                return self.redirect("/")   # signing out is a POST (below), so a link elsewhere can't do it

            user = self.user()
            maintainer = bool(user and user.login in maintainers)
            if path == "/api/reviewer-keys/setup":
                return self.json(HTTPStatus.OK, reviewer_keys.setup())
            if path == "/api/reviewer-keys/mine":
                if not user:
                    return self.json(HTTPStatus.UNAUTHORIZED, {"error": "Sign in first."})
                return self.json(HTTPStatus.OK, {"keys": reviewer_keys.mine(user.login)})
            if path == "/api/state":
                return self.json(HTTPStatus.OK, {
                    "sign_in": auth is not None,
                    "submissions_open": signing_in,
                    "user": {"login": user.login, "maintainer": maintainer} if user else None,
                    "core_url": core.public_url,
                    "mirror_url": mirror_url,
                })
            if path == "/api/questions":
                return self.json(HTTPStatus.OK, {"questions": [q.public() for q in core.questions()], "error": core.error})
            if path == "/api/directions":
                return self.json(HTTPStatus.OK, {"directions": [d.public() for d in core.directions()],
                                                 "error": core.error})
            if path == "/api/reviewing":
                return self.json(HTTPStatus.OK, reviewing.info())
            if path == "/api/behaviour":
                return self.json(HTTPStatus.OK, behaviour.info())
            if path == "/api/activity":
                viewer = user.login if user else None
                return self.json(HTTPStatus.OK, {
                    "changes": activity.changes(), "error": activity.error,
                    "submissions": [submission_activity(s, viewer, maintainer) for s in submissions.recent()],
                    "days": 30})
            if path == "/api/papers":
                return self.json(HTTPStatus.OK, {"papers": core.papers(), "error": core.error})
            match = re.fullmatch(r"/api/papers/([A-Za-z0-9._-]{1,64})", path)
            if match:
                paper = core.paper(match[1])
                if paper is None:
                    return self.json(HTTPStatus.NOT_FOUND, {"error": "No such paper."})
                return self.json(HTTPStatus.OK, {**paper, "history_url": core.history_url(f"Papers/{paper['id']}")})
            match = re.fullmatch(r"/api/directions/([a-z0-9-]{1,64})", path)
            if match:
                direction = next((d for d in core.directions() if d.id == match[1]), None)
                if direction is None:
                    return self.json(HTTPStatus.NOT_FOUND, {"error": "No such direction."})
                return self.json(HTTPStatus.OK, {**direction.public(),
                                                 "scratchpad": core.direction_scratchpad(direction.id),
                                                 "history_url": core.history_url(f"Directions/{direction.id}.md")})
            match = re.fullmatch(r"/api/questions/([a-z0-9-]{1,64})", path)
            if match:
                question = next((q for q in core.questions() if q.id == match[1]), None)
                if question is None:
                    return self.json(HTTPStatus.NOT_FOUND, {"error": "No such question."})
                return self.json(HTTPStatus.OK, {**question.public(), "files": core.question_evidence(question.id),
                                                 "scratchpad": core.question_scratchpad(question.id),
                                                 "history_url": core.history_url(f"Questions/{question.id}")})
            if path == "/api/votes":
                return self.json(HTTPStatus.OK, {"votes": votes.scores(), "comments": votes.comment_counts(),
                                                 "folders": votes.folders(),
                                                 "mine": votes.by_voter(user.login) if user else {}})
            if path == "/api/comments":
                item = parse_qs(url.query).get("item", [""])[0]
                return self.json(HTTPStatus.OK, {"comments": votes.comments(item)})
            if path == "/api/submissions/mine":
                if not user:
                    return self.json(HTTPStatus.UNAUTHORIZED, {"error": "Sign in first."})
                return self.json(HTTPStatus.OK, {"submissions": [s.public() for s in submissions.by_author(user.login)]})
            if path == "/api/submissions/pending":
                if not maintainer:
                    return self.json(HTTPStatus.FORBIDDEN, {"error": "Only maintainers can see the holding area."})
                return self.json(HTTPStatus.OK, {"submissions": [s.public() for s in submissions.pending()],
                                                 "can_approve": core.can_write})
            return self.json(HTTPStatus.NOT_FOUND, {"error": "Page not found."})

        # ------------------------------------------------------------ POST

        def do_POST(self):
            path = urlsplit(self.path).path
            if path in ("/api/reviewer-keys/lease", "/api/reviewer-keys/report"):
                # A reviewer server asking for a key for a review, or saying how one did: checked by its
                # token, not a person's sign-in, so before those checks.
                server = reviewer_keys.server_for(self.headers.get("X-Reviewer"), self.headers.get("Authorization"))
                if server is None:
                    return self.json(HTTPStatus.UNAUTHORIZED, {"error": "Not a reviewer server."})
                try:
                    payload = self.read_json()
                    if path.endswith("/lease"):
                        return self.json(HTTPStatus.OK, {"key": reviewer_keys.lease(
                            server, payload.get("owner"), payload.get("providers"), payload.get("change"),
                            payload.get("patch_set"))})
                    return self.json(HTTPStatus.OK, {"stored": reviewer_keys.report(server, payload)})
                except ValueError as error:
                    return self.json(HTTPStatus.BAD_REQUEST, {"error": str(error)})
            if not signing_in:
                return self.json(HTTPStatus.FORBIDDEN, {"error": "Submissions are closed on this Arena."})
            if public_origin and self.headers.get("Origin") != public_origin:
                return self.json(HTTPStatus.FORBIDDEN, {"error": "Requests must come from the Arena's own pages."})
            if path == "/auth/github/logout":
                cookie = auth.logout(self.headers.get("Cookie")) if auth else None
                return self.json(HTTPStatus.OK, {"signed_out": True}, *([("Set-Cookie", cookie)] if cookie else []))
            user = self.user()
            if not user:
                return self.json(HTTPStatus.UNAUTHORIZED, {"error": "Sign in with GitHub first."})
            try:
                payload = self.read_json()
                if path == "/api/submissions":
                    if payload.get("kind") == "paper":
                        created = self.submit_paper(user.login, payload)
                    else:
                        created = submissions.submit(user.login, payload.get("kind"), payload.get("title"),
                                                     payload.get("text"))
                    return self.json(HTTPStatus.OK, {"submission": created.public()})
                if path == "/api/votes":
                    item = payload.get("item")
                    if not isinstance(item, str) or item not in self.votable():
                        raise ValueError("No such entry.")
                    value = payload.get("value")
                    if isinstance(value, bool) or value not in (-1, 0, 1):
                        raise ValueError("A vote is 1, -1 or 0.")
                    return self.json(HTTPStatus.OK, {"item": item, "votes": votes.set(item, user.login, value),
                                                     "value": value})
                if path == "/api/comments":
                    item = payload.get("item")
                    if not isinstance(item, str) or item not in self.votable():
                        raise ValueError("No such entry.")
                    return self.json(HTTPStatus.OK, {"comment": votes.comment(item, user.login, payload.get("text"))})
                if path == "/api/folders":
                    if user.login not in maintainers:
                        return self.json(HTTPStatus.FORBIDDEN, {"error": "Only maintainers can file an entry."})
                    item = payload.get("item")
                    if not isinstance(item, str) or item not in self.votable():
                        raise ValueError("No such entry.")
                    return self.json(HTTPStatus.OK, {"item": item, "folders": votes.set_folders(item, payload.get("folders"))})
                if path == "/api/account/delete":
                    # Everything the Arena keeps about this person, gone; they're signed out everywhere.
                    # (What was approved is in the repository, which this doesn't change.)
                    if payload.get("confirm") != user.login:
                        raise ValueError(f"Type your GitHub login, {user.login}, to confirm.")
                    removed = {**reviewer_keys.forget(user.login), **votes.forget(user.login),
                               **submissions.forget(user.login)}
                    cookie = auth.logout_everywhere(user.login) if auth else None
                    return self.json(HTTPStatus.OK, {"deleted": removed}, *([("Set-Cookie", cookie)] if cookie else []))
                if path == "/api/reviewer-keys":
                    return self.json(HTTPStatus.OK, {"key": reviewer_keys.add(user.login, payload)})
                if path == "/api/reviewer-keys/update":
                    reviewer_keys.update(user.login, payload)
                    return self.json(HTTPStatus.OK, {"keys": reviewer_keys.mine(user.login)})
                if path == "/api/reviewer-keys/delete":
                    reviewer_keys.delete(user.login, payload.get("id"))
                    return self.json(HTTPStatus.OK, {"keys": reviewer_keys.mine(user.login)})
                if path == "/api/comments/delete":
                    votes.delete_comment(payload.get("id"), user.login, user.login in maintainers)
                    return self.json(HTTPStatus.OK, {"deleted": payload.get("id")})
                if path == "/api/moderate":
                    if user.login not in maintainers:
                        return self.json(HTTPStatus.FORBIDDEN, {"error": "Only maintainers can change or remove entries."})
                    return self.json(HTTPStatus.OK, {"change_url": self.moderate(user.login, payload)})
                if path == "/api/submissions/decide":
                    if user.login not in maintainers:
                        return self.json(HTTPStatus.FORBIDDEN, {"error": "Only maintainers can decide."})
                    return self.json(HTTPStatus.OK, {"submission": self.decide(user.login, payload).public()})
            except ValueError as error:
                return self.json(HTTPStatus.BAD_REQUEST, {"error": str(error)})
            except KeyError:
                return self.json(HTTPStatus.NOT_FOUND, {"error": "No such submission or entry."})
            except (CoreError, arxiv.ArxivError) as error:
                return self.json(HTTPStatus.BAD_GATEWAY, {"error": str(error)})
            return self.json(HTTPStatus.NOT_FOUND, {"error": "Page not found."})

        def votable(self) -> set[str]:
            """Everything that can be upvoted: what PhyslibFrontier holds now."""
            return ({f"question/{question.id}" for question in core.questions()}
                    | {f"direction/{direction.id}" for direction in core.directions()}
                    | {f"paper/{paper['id']}" for paper in core.papers()})

        def submit_paper(self, author: str, payload: dict):
            paper = arxiv.normalize(payload.get("arxiv"))
            if core.has_paper(paper):
                raise ValueError(f"arXiv:{paper} is already in PhyslibFrontier.")
            meta = arxiv.lookup(paper)
            return submissions.submit(author, "paper", meta["title"], payload.get("text", ""), meta)

        def decide(self, maintainer: str, payload: dict):
            submission = submissions.get(payload.get("id"))
            if submission.status != "pending":
                raise ValueError("This submission has already been decided.")
            note = clean_text(payload.get("note", ""), NOTE_LIMIT, "note", required=False) or None
            if payload.get("decision") == "reject":
                return submissions.decide(submission.id, maintainer, "rejected", note)
            if payload.get("decision") != "approve":
                raise ValueError("Approve or reject.")
            core.refresh(force=True)
            if submission.kind == "paper":
                return self.approve_paper(submission, maintainer, note)
            taken = core.taken_ids() | submissions.item_ids()
            base = slug(submission.title)
            item_id, n = base, 2
            while item_id in taken:
                item_id, n = f"{base}-{n}", n + 1
            if not ITEM_ID.fullmatch(item_id):
                raise ValueError("This title can't be turned into a file name.")
            kind = submission.kind   # "question" or "direction"
            footer = (f"Proposed by @{submission.author} on PhyslibArena and approved by @{maintainer}.\n\n"
                      f"Task: add-{kind}\n{kind.capitalize()}: {item_id}\n"
                      f"Arena-Submission: {submission.id}\nApproved-by: {maintainer}")
            change_url = core.open_change(item_file(submission.kind, item_id), item_content(submission, maintainer),
                                          f"Add {kind}: {submission.title}"[:120], footer)
            return submissions.decide(submission.id, maintainer, "approved", note, item_id, change_url)

        def moderate(self, maintainer: str, payload: dict) -> str:
            """A maintainer edits, moves or removes a question, direction or paper: open the change that does it.

            Like an approval, it takes effect when the reviewers merge the change. The tasks
            (edit-question, question-to-direction, remove-paper, ...) are in Writer/tasks.toml, and the
            reviewers accept them only from the Arena's account, with the maintainer named.
            """
            action, kind, item_id = payload.get("action"), payload.get("kind"), payload.get("id")
            if kind not in ("question", "direction", "paper"):
                raise ValueError("Choose a question, a direction or a paper.")
            if not isinstance(item_id, str) or not (PAPER_ID if kind == "paper" else ITEM_ID).fullmatch(item_id):
                raise KeyError(item_id)
            # One line, so nothing in it can look like the commit's Task: or Approved-by: lines.
            reason = " ".join(clean_text(payload.get("reason", ""), NOTE_LIMIT, "reason", required=False).split())
            core.refresh(force=True)
            if kind == "paper":
                paper = core.paper(item_id)
                if paper is None:
                    raise KeyError(item_id)
                if action != "delete":
                    raise ValueError("A paper can only be removed.")
                files = {path: None for path in core.files_under(f"Papers/{item_id}")}
                task, names = "remove-paper", f"Paper: {item_id}"
                subject, done = f"Remove paper arXiv:{paper.get('arxiv', item_id)}: {paper.get('title', '')}", "Removed"
            else:
                item = {i.id: i for i in (core.questions() if kind == "question" else core.directions())}.get(item_id)
                if item is None:
                    raise KeyError(item_id)
                other = "direction" if kind == "question" else "question"
                path = item_file(kind, item_id)
                every = (core.files_under(f"Questions/{item_id}") if kind == "question"
                         else [path, *core.files_under(f"Directions/{item_id}")])   # with its Scratchpad.md
                names = f"{kind.capitalize()}: {item_id}"
                if action == "edit":
                    text = clean_text(payload.get("text"), MODERATED_FILE_LIMIT, "text") + "\n"
                    if not text.startswith("# "):
                        raise ValueError("The text must start with a \"# Title\" line.")
                    if text.strip() == item.text.strip():
                        raise ValueError("Nothing has changed.")
                    files, task = {path: text}, f"edit-{kind}"
                    subject, done = f"Edit {kind}: {title_of(text, item_id)}", "Edited"
                elif action == "move":
                    new_path = item_file(other, item_id)
                    if (core.checkout / new_path).exists() or (kind == "direction" and (core.checkout / "Questions" / item_id).exists()):
                        raise ValueError(f"There is already a {other} with the id {item_id}.")
                    files = {new_path: item.text, **{old: None for old in every}}
                    task, names = f"{kind}-to-{other}", f"Question: {item_id}\nDirection: {item_id}"
                    subject, done = f"Make {kind} a {other}: {item.title}", f"Made a {other}"
                elif action == "delete":
                    files, task = {old: None for old in every}, f"remove-{kind}"
                    subject, done = f"Remove {kind}: {item.title}", "Removed"
                else:
                    raise ValueError("Edit, move or delete.")
            if not files:
                raise ValueError("There is nothing to change.")
            footer = (f"{done} on PhyslibArena by @{maintainer}." + (f"\n\nReason: {reason}" if reason else "")
                      + f"\n\nTask: {task}\n{names}\nApproved-by: {maintainer}")
            return core.open_change_files(files, subject[:120], footer)

        def approve_paper(self, submission, maintainer: str, note: str | None):
            meta = json.loads(submission.meta or "{}")
            paper = meta.get("arxiv", "")
            item_id = folder_name(paper)
            if not PAPER_ID.fullmatch(item_id):
                raise ValueError("This submission has no valid arXiv ID.")
            if core.has_paper(paper) or item_id in submissions.item_ids():
                raise ValueError(f"arXiv:{paper} has already been added.")
            content = json.dumps(arxiv.defaults_file(meta), indent=2, ensure_ascii=False) + "\n"
            footer = (f"Proposed by @{submission.author} on PhyslibArena and approved by @{maintainer}.\n\n"
                      f"Task: add-paper\nPaper: {item_id}\n"
                      f"Arena-Submission: {submission.id}\nApproved-by: {maintainer}")
            change_url = core.open_change(f"Papers/{item_id}/_defaults.json", content,
                                          f"Add paper arXiv:{paper}: {submission.title}"[:120], footer)
            return submissions.decide(submission.id, maintainer, "approved", note, item_id, change_url)

    return Handler


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--host", default="127.0.0.1",
                        help="Address to listen on. Only use 0.0.0.0 inside a container behind a proxy.")
    parser.add_argument("--port", type=int, default=8876)
    parser.add_argument("--frontend-dir", type=Path, default=ROOT / "public")
    parser.add_argument("--reviewer-dir", type=Path, default=None,
                        help="The PhyslibFrontier-meta Reviewer folder, shown on the Review process page.")
    parser.add_argument("--behaviour-dir", type=Path, default=None,
                        help="The PhyslibFrontier-meta Behaviour folder, shown on the How it behaves page "
                             "(default: Behaviour next to --reviewer-dir).")
    parser.add_argument("--data-dir", type=Path, default=ROOT / "backend" / ".local")
    parser.add_argument("--public-origin", help="The Arena's public address, e.g. https://arena.physlib.io")
    parser.add_argument("--public-read-only", action="store_true", help="Show questions, directions and papers; no sign-in.")
    parser.add_argument("--github-client-id-file", type=Path)
    parser.add_argument("--github-client-secret-file", type=Path)
    parser.add_argument("--dev-login", help="Local trial only: act as this GitHub user, without signing in.")
    parser.add_argument("--maintainers", default="", help="Comma-separated GitHub logins who decide submissions.")
    parser.add_argument("--core-url", default="https://frontier.physlib.io/", help="The Core's public address.")
    parser.add_argument("--mirror-url", default="https://github.com/physlib-community/PhyslibFrontier_mirror",
                        help="The repository's read-only copy, linked from the page.")
    parser.add_argument("--core-api-url", help="How the Arena reaches the Core, if not by its public address.")
    parser.add_argument("--project", default="PhyslibFrontier")
    parser.add_argument("--branch", default="main")
    parser.add_argument("--gerrit-user", help="The Arena's Gerrit account, used to open approved changes.")
    parser.add_argument("--gerrit-password-file", type=Path)
    args = parser.parse_args()

    local = args.host in ("127.0.0.1", "::1", "localhost")
    if not local and not args.public_origin:
        parser.error("Listening beyond this machine needs --public-origin, with --public-read-only or GitHub sign-in.")
    if args.dev_login and (args.public_origin or not local):
        parser.error("--dev-login is for a local trial only.")
    if args.dev_login and not LOGIN.fullmatch(args.dev_login):
        parser.error("--dev-login must be a GitHub login.")
    if (args.public_origin and not args.public_read_only
            and not (args.github_client_id_file and args.github_client_secret_file)):
        parser.error("Give --public-read-only, or GitHub sign-in (--github-client-id-file and --github-client-secret-file).")
    if not (args.frontend_dir / "index.html").is_file():
        parser.error("--frontend-dir must point to the Arena's public/ folder.")

    args.data_dir.mkdir(parents=True, exist_ok=True)
    auth = None
    if args.public_origin and not args.public_read_only:
        try:
            auth = GithubAuth(args.data_dir / "github-auth.sqlite3", args.github_client_id_file.read_text().strip(),
                              args.github_client_secret_file.read_text().strip(), args.public_origin, "/")
        except (OSError, ValueError) as error:
            parser.error(str(error))
    password = None
    if args.gerrit_password_file and args.gerrit_password_file.is_file():
        password = args.gerrit_password_file.read_text().strip() or None
    core = Core(args.core_url, args.core_api_url or args.core_url, args.project, args.branch,
                args.data_dir / "repository", args.gerrit_user or None, password)
    maintainers = {login.strip() for login in args.maintainers.split(",") if LOGIN.fullmatch(login.strip())}
    handler = make_handler(frontend=args.frontend_dir, submissions=Submissions(args.data_dir / "submissions.sqlite3"),
                           votes=Votes(args.data_dir / "submissions.sqlite3"),
                           core=core, auth=auth, maintainers=maintainers, public_origin=args.public_origin,
                           dev_login=args.dev_login, mirror_url=args.mirror_url,
                           reviewer_dir=args.reviewer_dir, data_dir=args.data_dir,
                           behaviour_dir=args.behaviour_dir)
    if args.dev_login:
        print(f"LOCAL TRIAL: everyone who can reach this server acts as {args.dev_login}.", flush=True)
    with ThreadingHTTPServer((args.host, args.port), handler) as server:
        print(f"Physlib Arena at http://{args.host}:{server.server_port}", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
