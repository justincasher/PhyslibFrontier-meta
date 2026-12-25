"""The review desk: a review's AI checks done by a trusted reviewer on their own computer.

A reviewer server can hand a change's two AI checks, the security check and the code review, to a trusted
person who is online, through PhyslibArena. Everything that runs the change's code stays on the server: the
static security checks, the build and CI, in the sandbox. The trusted reviewer's writer
(`physlib-frontier review`, Writer/writer/review.py) only reads text: the job carries the change exactly as
the server describes it, and the prompts and handbook pages the server would use itself, and the model has
no tools. The server votes, naming who did the AI checks and when.

Both sides use this module, so it is the standard library only (the writer loads it from its clone):

- review_version: what, besides the texts a job carries, decides how a review comes out. A result counts
  only from a reviewer with the server's own version, so an out-of-date or edited reviewer can't take part.
- fingerprint: of exactly what is reviewed. The reviewer refuses a job whose fingerprint doesn't match its
  payload, and the server accepts a result only with its own fingerprint.
- check_result: the shape of what comes back, strictly.
- Desk: the server's side of the Arena's job queue, falling back to the server's own review whenever no
  one takes a job, a reservation runs out, or anything is wrong.
"""

from __future__ import annotations

import hashlib
import json
import time
import tomllib
import urllib.request
from pathlib import Path

APP = Path(__file__).resolve().parent
# How a trusted reviewer may run the AI checks (the writer's backend), and whose model that is: Claude, with
# Claude Code or their Anthropic API key, or OpenAI's model with Codex on their ChatGPT subscription. Either way
# it is the model this server would use for that provider ([ai] in reviewer.toml), at the same efforts. A trusted
# reviewer's review doesn't fix the provider for a change's later reviews (main.py reviewed_by).
BACKENDS = {"claude": "anthropic", "api": "anthropic", "codex": "openai"}
MAX_POINTS = 60
MAX_TEXT = 20_000


MAX_PAGES = 80                # handbook pages a job may ask to be scored (the reviewers' are about 20)
MAX_PAGE_CHARACTERS = 60_000


def provider_model(cfg: dict, provider: str) -> str | None:
    """The model this server reviews with for `provider` (as ai.settings): [ai] model for Anthropic, [ai.<provider>]
    model for the others; None if it has none."""
    section = cfg.get("ai") or {}
    own = section if provider == "anthropic" else section.get(provider)
    return (own or {}).get("model") if isinstance(own, dict) else None


def prompts(config_path: Path) -> tuple[str, str]:
    """The security check's and the code review's instructions, as this checkout has them."""
    with open(config_path, "rb") as f:
        cfg = tomllib.load(f)
    base = config_path.parent
    return ((base / cfg["security_review"]["prompt"]).read_text(), (base / cfg["code_review"]["prompt"]).read_text())


def review_version(config_path: Path) -> str:
    """This module, ai.py (the reviewer's frames, schemas and scoring rule), the two prompts, and the [ai],
    [code_review] and [security_review] settings of reviewer.toml (models and efforts), as a short hash."""
    digest = hashlib.sha256()
    for name in ("ai.py", "desk.py"):
        digest.update(name.encode() + b"\0" + (APP / name).read_bytes() + b"\0")
    for text in prompts(config_path):
        digest.update(text.encode() + b"\0")
    with open(config_path, "rb") as f:
        cfg = tomllib.load(f)
    settings = {section: cfg.get(section) for section in ("ai", "code_review", "security_review")}
    digest.update(json.dumps(settings, sort_keys=True, default=str).encode())
    return digest.hexdigest()[:24]


def pages_problem(pages: object) -> str | None:
    """Why a job's handbook pages can't be scored (too many, too long, the wrong shape), or None. None at all is
    fine: a job for PhyslibArena's change (question, direction or paper files, no code) is the security check alone."""
    if not isinstance(pages, dict) or not all(isinstance(items, dict) for items in pages.values()):
        return "the handbook pages have the wrong shape"
    every = [text for items in pages.values() for text in items.values()]
    if len(every) > MAX_PAGES or (pages and not every):
        return f"a job scores at most {MAX_PAGES} handbook pages, and no handbook without pages"
    if any(not isinstance(text, str) or len(text) > MAX_PAGE_CHARACTERS for text in every):
        return "a handbook page is too long"
    return None


# ------------------------------------------------------------ signatures

def signed_text(fingerprint: str, job: str, result: dict) -> bytes:
    """What a trusted reviewer signs: the job's fingerprint (which covers everything reviewed), the job it
    answers (so a signed answer can't be passed off as another job's), and the result."""
    return json.dumps({"fingerprint": fingerprint, "job": job, "result": result}, sort_keys=True, ensure_ascii=False,
                      separators=(",", ":")).encode()


def request_text(method: str, path: str, moment: str, body: bytes) -> bytes:
    """What a trusted reviewer's writer signs for each request to the Arena (Arena/backend/review_desk.py checks
    the same text)."""
    return f"{method}\n{path}\n{moment}\n{hashlib.sha256(body).hexdigest()}".encode()


def pinned_reviewers(cfg: dict) -> dict[str, list[str]]:
    """The trusted reviewers' public keys, a list by lower-case login (one line, and key, for each computer they
    review from), from reviewer.toml ([desk] reviewers): only an answer signed by one of these counts, so the
    Arena can't make one."""
    found: dict[str, list[str]] = {}
    for entry in (cfg.get("desk") or {}).get("reviewers", []) or []:
        if isinstance(entry, dict) and isinstance(entry.get("login"), str) and isinstance(entry.get("public_key"), str):
            found.setdefault(entry["login"].lower(), []).append(entry["public_key"])
    return found


def signature_valid(public_key: str, signature: object, fingerprint: str, job: str, result: dict) -> bool:
    """Whether `signature` (base64) is the Ed25519 signature of signed_text by `public_key` (base64, raw)."""
    import base64
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    try:
        key = Ed25519PublicKey.from_public_bytes(base64.b64decode(public_key, validate=True))
        key.verify(base64.b64decode(str(signature), validate=True), signed_text(fingerprint, job, result))
        return True
    except (InvalidSignature, ValueError, TypeError):
        return False


def fingerprint(payload: dict) -> str:
    """Of exactly what a job asks to be reviewed, and with what."""
    keys = ("version", "change_number", "patch_set", "revision", "change", "security_prompt", "code_prompt",
            "pages")
    canonical = json.dumps({key: payload.get(key) for key in keys}, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(canonical.encode()).hexdigest()


def _text(value: object, limit: int = MAX_TEXT) -> str:
    if not isinstance(value, str) or len(value) > limit:
        raise ValueError("a text is missing or too long")
    return value


def check_result(result: object, pages: dict) -> tuple[dict, dict]:
    """(security, {(handbook, page): page result or {"error": why}}) from a trusted reviewer's result, for
    exactly the job's pages, or ValueError. A page result is as ai.page_result gives it: a page that doesn't
    apply scores 5 with no points, and a score below 5 must say what to change, or it counts as not scored."""
    if not isinstance(result, dict) or not isinstance(result.get("security"), dict) \
            or not isinstance(result.get("pages"), dict):
        raise ValueError("the result isn't a review")
    security = result["security"]
    if security.get("decision") not in ("pass", "block"):
        raise ValueError("the security check has no decision")
    checked_security = {"decision": security["decision"], "reason": _text(security.get("reason", ""))}
    wanted = {(handbook, page) for handbook, items in pages.items() for page in items}
    given = result["pages"]
    found = {}
    for handbook, items in given.items():
        if not isinstance(items, dict):
            raise ValueError("the pages aren't grouped by handbook")
        for page, entry in items.items():
            found[(handbook, page)] = entry
    if set(found) != wanted:
        raise ValueError("the result doesn't score exactly the job's pages")
    checked: dict = {}
    for key, entry in found.items():
        if not isinstance(entry, dict):
            raise ValueError("a page's result isn't an object")
        if "error" in entry:
            checked[key] = {"error": _text(entry["error"], 1000)}
            continue
        applies, score, points = entry.get("applies"), entry.get("score"), entry.get("points")
        if not isinstance(applies, bool) or type(score) is not int or not 1 <= score <= 5 \
                or not isinstance(points, list) or len(points) > MAX_POINTS:
            raise ValueError("a page's result has the wrong shape")
        if not applies:
            checked[key] = {"applies": False, "score": 5, "points": []}
            continue
        clean = []
        for point in points:
            if not isinstance(point, dict) or type(point.get("line")) is not int or point["line"] < 0:
                raise ValueError("a point has the wrong shape")
            clean.append({"path": _text(point.get("path"), 400), "line": point["line"],
                          "point": _text(point.get("point"), 6000)})
        if score < 5 and not clean:
            checked[key] = {"error": "it scored below 5 without saying what to change"}
        else:
            checked[key] = {"applies": True, "score": score, "points": [] if score == 5 else clean}
    return checked_security, checked


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A request carrying a token or a signature must never follow a redirect to another address."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


NO_REDIRECTS = urllib.request.build_opener(_NoRedirect)


def when(moment: float) -> str:
    return time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(moment))


class DeskAI:
    """A trusted reviewer's finished AI checks, in the shape the reviewer's review uses for its AI (as
    reviewer_keys.KeyedAI): it answers only for exactly the change, prompts and pages the job carried."""

    answered = True

    def __init__(self, payload: dict, security: dict, pages: dict, reviewer: str, finished_at: float,
                 backend: str, unavailable: type[Exception]):
        self.payload, self.security, self.pages = payload, security, pages
        self.reviewer, self.finished_at, self.backend = reviewer, finished_at, backend
        self.provider = BACKENDS.get(backend, "anthropic")
        self.unavailable = unavailable

    def _same(self, prompt: str, change: str, field: str) -> None:
        if prompt != self.payload[field] or change != self.payload["change"]:
            raise self.unavailable("the trusted reviewer's review was for a different text")

    def security_review(self, prompt: str, change: str) -> dict:
        self._same(prompt, change, "security_prompt")
        return dict(self.security)

    def review_pages(self, prompt: str, handbooks: dict, change: str) -> dict:
        self._same(prompt, change, "code_prompt")
        if {h: dict(p) for h, p in handbooks.items()} != self.payload["pages"]:
            raise self.unavailable("the trusted reviewer's review was for different handbook pages")
        return {key: self.unavailable(entry["error"]) if "error" in entry else dict(entry)
                for key, entry in self.pages.items()}

    def credit(self) -> str:
        # Ends the reviewer's "AI reviewer: <model> (<provider>), on ..." line (MODEL_LINE in main.py).
        how = {"claude": "with Claude Code", "api": "with their Anthropic API key",
               "codex": "with Codex on their ChatGPT subscription"}.get(self.backend, "")
        return (f"on the computer of trusted reviewer @{self.reviewer}{' ' + how if how else ''}, "
                f"finished {when(self.finished_at)}")

    def finish(self) -> None:
        """Nothing to give back: no reviewer key was leased."""


class Desk:
    """The server's side of the Arena's review desk. Every failure means: review it on the server."""

    def __init__(self, cfg: dict, keys, log, clock=time.time, sleep=time.sleep):
        self.cfg = cfg
        self.settings = cfg.get("desk") or {}
        self.keys = keys                 # reviewer_keys.ReviewerKeys: the Arena's address and this server's token
        self.log, self.clock, self.sleep = log, clock, sleep

    @property
    def enabled(self) -> bool:
        return bool(self.settings.get("enabled")) and bool(self.keys.enabled)

    def _request(self, path: str, body: dict):
        """A request to the Arena as this reviewer server. UTF-8 as it is: Lean's symbols, escaped, would be
        six times longer, and a job carries the change and its handbook pages."""
        url = self.keys.settings["arena_url"].rstrip("/") + path
        request = urllib.request.Request(url, data=json.dumps(body, ensure_ascii=False).encode(), headers={
            "Authorization": f"Bearer {self.keys._token}", "X-Reviewer": self.keys.server_id,
            "Content-Type": "application/json", "User-Agent": "physlib-reviewer"})
        with NO_REDIRECTS.open(request, timeout=60) as response:
            return json.loads(response.read(4_000_000) or b"null")

    def online(self, version: str, uploader: str | None = None) -> bool:
        """Whether a trusted reviewer with this review version is online with room for a change `uploader`
        uploaded (one may review only their own changes)."""
        if not self.enabled:
            return False
        try:
            return bool((self._request("/api/desk/server/available", {"version": version, "uploader": uploader})
                         or {}).get("available"))
        except Exception as error:  # noqa: BLE001 - the Arena being away just means: review it here
            self.log(f"Couldn't ask PhyslibArena whether a trusted reviewer is online: {error}")
            return False

    def hand_off(self, payload: dict, uploader: str, unavailable: type[Exception]) -> DeskAI | None:
        """Post the job, wait for a trusted reviewer to take it and answer, and check the answer: a DeskAI,
        or None to review it on the server."""
        mine = fingerprint(payload)
        self._uploader = uploader
        try:
            job = (self._request("/api/desk/server/jobs", {"payload": payload, "fingerprint": mine,
                                                            "uploader": uploader}) or {}).get("id")
        except Exception as error:  # noqa: BLE001
            self.log(f"Couldn't post change {payload['change_number']} for a trusted reviewer: {error}")
            return None
        if not isinstance(job, str):
            return None
        take = float(self.settings.get("take_seconds", 120))
        answer = float(self.settings.get("answer_seconds", 900))
        poll = float(self.settings.get("poll_seconds", 5))
        posted = self.clock()
        while True:
            self.sleep(poll)
            try:
                status = self._request("/api/desk/server/job", {"id": job}) or {}
            except Exception as error:  # noqa: BLE001
                self.log(f"Couldn't read the trusted reviewer's job for change {payload['change_number']}: {error}")
                status = {}
            state = status.get("state")
            now = self.clock()
            if state == "done":
                return self._accept(job, payload, mine, status, unavailable)
            if state == "open" and now - posted > take or state == "reserved" and \
                    now - float(status.get("reserved_at") or posted) > answer or state not in ("open", "reserved"):
                self._cancel(job)
                why = {"open": "no trusted reviewer took it", "reserved": "the trusted reviewer took too long"}.get(
                    state, f"the job ended ({state or 'unreadable'})")
                self.log(f"Change {payload['change_number']}: {why}; reviewing it here.")
                return None

    def _accept(self, job: str, payload: dict, mine: str, status: dict, unavailable) -> DeskAI | None:
        reviewer = status.get("reviewer")
        result = status.get("result")
        try:
            if status.get("fingerprint") != mine:
                raise ValueError("its fingerprint isn't this server's: it reviewed something else")
            keys = pinned_reviewers(self.cfg).get(str(reviewer or "").lower(), [])
            if not keys:
                raise ValueError(f"@{reviewer} has no public key in reviewer.toml ([desk] reviewers)")
            if not isinstance(result, dict) or not any(
                    signature_valid(key, status.get("signature"), mine, job, result) for key in keys):
                raise ValueError(f"it isn't signed by any of @{reviewer}'s keys")
            if not isinstance(result, dict) or result.get("error"):
                raise ValueError(f"the reviewer couldn't review it ({(result or {}).get('error', 'no result')})")
            if result.get("version") != payload["version"]:
                raise ValueError("it was made by a different review version")
            provider = BACKENDS.get(str(result.get("backend") or ""))
            if provider is None:
                raise ValueError(f"it was made with {result.get('backend')!r}, which isn't one of "
                                 f"{', '.join(BACKENDS)}")
            if not provider_model(self.cfg, provider) or result.get("model") != provider_model(self.cfg, provider):
                raise ValueError(f"it was made with the model {result.get('model')!r}, not this server's for "
                                 f"{provider} ({provider_model(self.cfg, provider) or 'none'})")
            security, pages = check_result(result, payload["pages"])
        except ValueError as error:
            self.log(f"Change {payload['change_number']}: a trusted reviewer's answer wasn't used, because {error}; "
                     "reviewing it here.")
            return None
        if not isinstance(reviewer, str) or not reviewer:
            return None
        if not self.settings.get("allow_own_changes", True) and reviewer.lower() == str(self._uploader).lower():
            self.log(f"Change {payload['change_number']}: @{reviewer} reviewed their own change, which this server "
                     "doesn't accept ([desk] allow_own_changes); reviewing it here.")
            return None
        self.log(f"Change {payload['change_number']}: the AI checks were done by trusted reviewer @{reviewer}.")
        return DeskAI(payload, security, pages, reviewer, float(status.get("finished_at") or self.clock()),
                      str(result.get("backend") or ""), unavailable)

    def _cancel(self, job: str) -> None:
        try:
            self._request("/api/desk/server/cancel", {"id": job})
        except Exception:  # noqa: BLE001 - it lapses on the Arena by itself
            pass
