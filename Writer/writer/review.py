"""`physlib-frontier review`: a trusted reviewer's computer does changes' AI checks for the reviewer servers.

While it runs, it tells PhyslibArena it is online (every CHECK_IN_SECONDS), takes the jobs reviewer servers
post there, and answers each with the two AI checks: the security check and the code review, with the
reviewers' own instructions, scoring and model (Writer/writer/local_review.py, Reviewer/app/ai.py). The
servers keep everything that runs code: the static security checks, the build and CI. They check each
answer against their own fingerprint and review version, and fall back to reviewing a change themselves
whenever anything is off (Reviewer/app/desk.py).

What this computer does with a change, and what it doesn't:

- It reads the change only as text, from the job: never a checkout, nothing written into a project, nothing
  of it built or run. The model calls have no tools (Claude Code in its safe mode, or the API), and get the
  change on standard input.
- Each check is a fresh call, with nothing from anything else: not from a writer on this computer, even
  the one that wrote the change (`write-review` runs that in a separate process), and not from an earlier
  review.
- It only runs on the latest code: it checks that its clone is exactly the latest `main`, with no local
  edits, before it starts and every UP_TO_DATE_SECONDS. When `main` moves on, it goes offline, finishes the
  reviews under way, and starts again on the latest version (selfupdate.py); started without the
  physlib-frontier command, it stops instead. The servers also refuse an answer made with any other review
  version.

Only a trusted reviewer can do this. Two steps, which `physlib-frontier review` walks you through:
1. a maintainer makes you a trusted reviewer on the Arena's Maintainer page;
2. your public key goes into Reviewer/reviewer.toml (`physlib-frontier review --public-key` gives a link that
   opens an issue asking for it, and a maintainer adds it).
Your writer then signs every request to the Arena, and every answer, with the private half, which never
leaves this computer. There is no token or password to keep.
"""

from __future__ import annotations

import base64
import fcntl
import importlib.util
import json
import os
import secrets
import signal
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import agents
import local_review
import selfupdate

WRITER = Path(__file__).resolve().parent.parent
META = WRITER.parent
SECRETS = WRITER / "secrets"
SIGNING_KEY = SECRETS / "review-signing-key"   # Ed25519; its public half goes into Reviewer/reviewer.toml
SIGNED = WRITER / ".data" / "review-signed.json"
REVIEW_LOCK = WRITER / ".data" / "review.lock"   # one `review` or `write-review` at a time on a computer
_spec = importlib.util.spec_from_file_location("reviewer_desk", META / "Reviewer" / "app" / "desk.py")
desk = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(desk)

CHECK_IN_SECONDS = 30
RESERVE_WAIT = 18 * 60   # how long to finish a review under way when done (the Arena reserves a job for 20)
TAKE_EVERY_SECONDS = 10
UP_TO_DATE_SECONDS = 5 * 60   # how often it looks for a newer version (and starts again on it)
WRITER_STOP_SECONDS = 120   # how long write-review waits for its writer to tidy up and stop
INTERRUPTED = threading.Event()   # set once Ctrl-C reached this process (and so the writer too)
BRANCH = os.environ.get("PHYSLIB_FRONTIER_BRANCH", "main")   # the launcher's branch: the latest code
# How this computer may run the reviewers' AI checks, each on the model the reviewer servers use for its provider
# (desk.BACKENDS): Claude with Claude Code or your API key, or OpenAI's model with Codex on your ChatGPT subscription.
BACKENDS = tuple(desk.BACKENDS)
HOW = {"claude": "Claude Code", "api": "your Anthropic API key", "codex": "Codex, on your ChatGPT subscription"}
NOT_THESE = ("Reviewing for the servers uses the reviewers' own models: Claude, with Claude Code (--agent claude) "
             "or your Anthropic API key (--agent api), or OpenAI's, with Codex on your ChatGPT subscription "
             "(--agent codex).")


class Stop(Exception):
    """Stop reviewing, saying why (`reason`: what the Arena gave, such as "not_trusted" or "no_key")."""

    def __init__(self, message: str, reason: str = ""):
        super().__init__(message)
        self.reason = reason


def write_secret(path: Path, data: bytes) -> None:
    """A file only you can read, from the moment it exists, in a folder only you can open."""
    SECRETS.mkdir(mode=0o700, exist_ok=True)
    os.chmod(SECRETS, 0o700)
    descriptor = os.open(path, os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "wb") as f:
        f.write(data)
    os.chmod(path, 0o600)


def signing_key():
    """This trusted reviewer's signing key, made the first time: the servers accept only answers it signs."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    if not SIGNING_KEY.is_file():
        key = Ed25519PrivateKey.generate()
        write_secret(SIGNING_KEY, key.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw,
                                                    serialization.NoEncryption()))
    return Ed25519PrivateKey.from_private_bytes(SIGNING_KEY.read_bytes())


def public_key() -> str:
    from cryptography.hazmat.primitives import serialization
    public = signing_key().public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return base64.b64encode(public).decode()


def public_key_line(login: str = "<your GitHub login>") -> str:
    return f'  {{ login = "{login}", public_key = "{public_key()}" }},'


def sign(fingerprint: str, job: str, result: dict) -> str:
    return base64.b64encode(signing_key().sign(desk.signed_text(fingerprint, job, result))).decode()


class Signed:
    """The changes (fingerprints) this computer has signed a review of, for a week, so it never signs one twice."""

    KEEP = 7 * 86400

    def __init__(self, path: Path, clock=time.time):
        self.path, self.clock, self.lock = path, clock, threading.Lock()

    def first(self, fingerprint: str) -> bool:
        """Record `fingerprint`; True if it wasn't signed before."""
        with self.lock:
            try:
                seen = json.loads(self.path.read_text())
            except (OSError, ValueError):
                seen = {}
            now = self.clock()
            seen = {f: at for f, at in seen.items() if isinstance(at, (int, float)) and now - at < self.KEEP}
            if fingerprint in seen:
                return False
            seen[fingerprint] = now
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(seen))
            return True


REPOSITORY = os.environ.get("PHYSLIB_FRONTIER_REPO_URL",
                            "https://github.com/physlib-community/PhyslibFrontier-meta.git").removesuffix(".git")


def issue_url(login: str) -> str:
    """A link that opens an issue on the repository asking a maintainer to add this computer's key."""
    title = f"Trusted reviewer key for @{login}"
    body = (f"Please add my reviewer's public key to `Reviewer/reviewer.toml`, under `reviewers` in `[desk]`, so the "
            f"reviewer servers accept the reviews I sign{' from this computer too (a line of its own; keep my other ones)' if listed_keys(login) else ''}:"
            f"\n\n```toml\n{public_key_line(login)}\n```\n\n"
            "(Printed by `physlib-frontier review --public-key`. It's only the public half: the private key never "
            "leaves my computer.)")
    return f"{REPOSITORY}/issues/new?" + urllib.parse.urlencode({"title": title, "body": body})


def show_public_key(login: str | None) -> int:
    login = login or "<your GitHub login>"
    print("Your reviewer's public key, for Reviewer/reviewer.toml (under `reviewers` in [desk]):\n")
    print(public_key_line(login))
    print(f"\nTo ask a maintainer to add it, open this issue (it's filled in):\n{issue_url(login)}")
    return 0


def listed_keys(login: str) -> list[str]:
    """The public keys Reviewer/reviewer.toml lists for this login (one per computer), in this copy of it."""
    import tomllib
    with open(META / "Reviewer" / "reviewer.toml", "rb") as f:
        return desk.pinned_reviewers(tomllib.load(f)).get(login.lower(), [])


def setup_steps(login: str, trusted: bool | None, listed: bool, mismatch: bool) -> str:
    """Where this trusted reviewer is in setting up, as a checklist."""
    tick = lambda done: "[x]" if done else "[ ]"  # noqa: E731
    first = ("" if trusted is None else tick(trusted)) or "[?]"
    second = ("Keys are listed for you, but not this computer's: open this issue to add this computer's too"
              if mismatch else "Your public key is in Reviewer/reviewer.toml: open this issue to ask for it")
    return (f"To review for the reviewer servers, as @{login}:\n"
            f"  {first} 1. A maintainer makes you a trusted reviewer on PhyslibArena (its Maintainer page): ask one.\n"
            f"  {tick(listed and not mismatch)} 2. {second}, and a maintainer adds it:\n"
            f"         {issue_url(login)}\n"
            "Then run physlib-frontier review again (once it's merged, and you have the latest version).")


def git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-c", "credential.helper=", "-C", str(META), *args], capture_output=True,
                          text=True, env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})


def out_of_date(branch: str = "main") -> str | None:
    """Why this clone isn't exactly the latest `main` with nothing edited, or None if it is."""
    if git("fetch", "--quiet", "origin", branch).returncode != 0:
        return "it couldn't check for the latest version (offline?)"
    head, latest = git("rev-parse", "HEAD").stdout.strip(), git("rev-parse", "FETCH_HEAD").stdout.strip()
    if not head or head != latest:
        return f"this copy ({head[:7]}) isn't the latest `{branch}` ({latest[:7]}): run physlib-frontier update"
    if git("status", "--porcelain", "--untracked-files=no").stdout.strip():
        return f"files in {META} have been edited: undo that (git -C {META} stash)"
    return None


def one_at_a_time(command: str):
    """Hold this computer's review lock for `command` ("review" or "write-review") while it runs, or stop with a
    message saying what to do instead: one runs at a time, since they share this computer's key and check-in on
    the Arena. Returns the open lock file, to keep for as long as the command runs."""
    REVIEW_LOCK.parent.mkdir(parents=True, exist_ok=True)
    held = open(REVIEW_LOCK, "a+")
    try:
        fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        held.seek(0)
        running = (held.read().split() or ["review"])[0]
        held.close()
        raise SystemExit(already_running(command, running)) from None
    held.seek(0)
    held.truncate()
    held.write(f"{command} {os.getpid()}\n")
    held.flush()
    return held


def already_running(command: str, running: str) -> str:
    """What to do when `command` is started while `running` is running on this computer."""
    same = (f"physlib-frontier {running} is already running on this computer. Only one review or write-review runs "
            "at a time on a computer, since they share its key.")
    if command == "write-review" and running == "review":
        return (same + " It reviews your own changes too, so to write while it runs, use physlib-frontier work: "
                "your change is reviewed when it's uploaded, by this computer or a server. Or stop review (Ctrl-C) "
                "and run write-review again.")
    if command == "review" and running == "write-review":
        return (same + " write-review reviews only its own change, and stops once that change has merged or been "
                "abandoned (or carries on with --loop). Stop it (Ctrl-C) to review anyone's changes instead.")
    if command == "review":
        return same + " To review more changes at once, stop it and start it again with --capacity 2 (up to 4)."
    return same + " To make another change at the same time, use physlib-frontier work."


class DeskClient:
    """The Arena's review desk, as this trusted reviewer: every request signed with this computer's key."""

    def __init__(self, arena_url: str, login: str):
        self.url, self.login = arena_url.rstrip("/"), login

    def call(self, path: str, body: dict | None = None):
        full = "/api/desk/reviewer/" + path
        # A fresh nonce in every request: Ed25519 signatures are deterministic and the time is in whole seconds,
        # so two identical requests in one second would otherwise look like a replay to the Arena.
        data = json.dumps({**(body or {}), "nonce": secrets.token_hex(12)}, ensure_ascii=False).encode()
        moment = str(int(time.time()))
        signature = base64.b64encode(signing_key().sign(desk.request_text("POST", full, moment, data))).decode()
        request = urllib.request.Request(self.url + full, data=data, headers={
            "X-Reviewer-Login": self.login, "X-Reviewer-Time": moment, "X-Reviewer-Signature": signature,
            "Content-Type": "application/json", "User-Agent": "physlib-frontier"})
        try:
            with desk.NO_REDIRECTS.open(request, timeout=60) as response:   # never follows a redirect elsewhere
                return json.loads(response.read(4_000_000) or b"null")
        except urllib.error.HTTPError as error:
            try:
                answer = json.loads(error.read(10_000))
            except ValueError:
                answer = {}
            if error.code == 401:
                raise Stop(answer.get("error") or "PhyslibArena didn't accept this computer's signature",
                           answer.get("reason", "")) from None
            raise RuntimeError(f"PhyslibArena refused (HTTP {error.code}): {answer.get('error', '')}") from None


def ready(cfg: dict, login: str | None) -> tuple[DeskClient, dict]:
    """The Arena's desk and who this trusted reviewer is, once everything is set up; otherwise stop, showing the
    steps still to do."""
    if not login:
        raise SystemExit("The writer isn't set up yet. Run `physlib-frontier setup` first.")
    signing_key()
    keys = listed_keys(login)
    listed = public_key() in keys
    mismatch = bool(keys) and not listed
    client = DeskClient(cfg["arena"]["url"], login)
    try:
        return client, client.call("me")
    except Stop as why:
        if why.reason == "stale":
            raise SystemExit(f"Not reviewing: {why}") from None
        if why.reason == "no_key" and listed and not mismatch:
            raise SystemExit("Not reviewing yet: your key is in Reviewer/reviewer.toml, but PhyslibArena hasn't "
                             "updated to that version. Try again in a few minutes.") from None
        if why.reason not in ("not_trusted", "no_key", "bad_signature", ""):
            raise SystemExit(f"Not reviewing: PhyslibArena refused ({why}). Try again.") from None   # not a setup step
        trusted = False if why.reason == "not_trusted" else True if why.reason in ("no_key", "bad_signature") else None
        raise SystemExit(f"Not reviewing yet ({why}).\n\n" + setup_steps(login, trusted, listed, mismatch)) from None


def answer_for(job: dict, version: str, reviewer: local_review.LocalReview, backend: str, model: str) -> dict:
    """The AI checks of one job, as the server reads them (desk.check_result)."""
    payload = job["payload"]
    if desk.fingerprint(payload) != job.get("fingerprint") or payload.get("version") != version:
        return {"error": "the job doesn't match its fingerprint or this review version", "version": version}
    security_prompt, code_prompt = desk.prompts(META / "Reviewer" / "reviewer.toml")
    if payload.get("security_prompt") != security_prompt or payload.get("code_prompt") != code_prompt:
        return {"error": "the job's instructions aren't the reviewers' own", "version": version}
    problem = desk.pages_problem(payload.get("pages"))
    if problem:
        return {"error": problem, "version": version}
    # The server's own instructions and pages, exactly as the job carries them (the fingerprint covers them).
    reviewer.handbooks = payload["pages"]
    reviewer.code_prompt = payload["code_prompt"]
    reviewer.security_instructions = payload["security_prompt"]
    result = reviewer.run(payload["change"])
    if result["error"]:
        return {"error": result["error"], "version": version}
    pages: dict = {}
    for (handbook, page), entry in result["pages"].items():
        pages.setdefault(handbook, {})[page] = {"error": str(entry) or "no answer"} if isinstance(entry, Exception) \
            else {"applies": entry["applies"], "score": entry["score"], "points": entry["points"]}
    return {"version": version, "backend": backend, "model": model,
            "security": {"decision": result["security"]["decision"], "reason": result["security"].get("reason", "")},
            "pages": pages}


class Limits:
    """At most so many reviews an hour and a day (None: no limit). With `path`, the reviews done are kept there,
    so the limits hold when review starts again (on a newer version, say)."""

    def __init__(self, per_hour: int | None = None, per_day: int | None = None, clock=time.time,
                 path: Path | None = None):
        self.per_hour, self.per_day, self.clock, self.path, self.done = per_hour, per_day, clock, path, []
        try:
            if path and path.is_file():
                self.done = [float(t) for t in json.loads(path.read_text())]
        except (OSError, ValueError, TypeError):
            self.done = []

    def reached(self) -> bool:
        now = self.clock()
        self.done = [t for t in self.done if now - t < 86400]
        return bool(self.per_day and len(self.done) >= self.per_day
                    or self.per_hour and sum(1 for t in self.done if now - t < 3600) >= self.per_hour)

    def count(self) -> None:
        self.done.append(self.clock())
        if self.path:
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                self.path.write_text(json.dumps([t for t in self.done if self.clock() - t < 86400]))
            except OSError:
                pass


def review_model(reviewer_cfg: dict, backend: str) -> str:
    """The reviewer servers' model for `backend`'s provider, which the review runs on, or SystemExit saying why
    this computer can't review with it."""
    if backend not in BACKENDS:
        raise SystemExit(NOT_THESE)
    model = desk.provider_model(reviewer_cfg, desk.BACKENDS[backend])
    if not model:
        raise SystemExit(f"The reviewers have no model for {desk.BACKENDS[backend]} ([ai] in Reviewer/reviewer.toml), "
                         "so this can't review with it.")
    if backend == "codex" and not agents.backend("codex").offers(model):
        raise SystemExit(f"Your Codex doesn't offer {model}, the reviewers' OpenAI model. Update Codex "
                         "(`npm install -g @openai/codex`), or review with Claude (--agent claude or --agent api).")
    return model


def run(cfg: dict, reviewer_cfg: dict, backend: str, capacity: int, log, until=None, own_only: bool = False,
        limits: Limits | None = None, login: str | None = None) -> int:
    """Review for the servers until Ctrl-C (or until `until()` says so): 0 when stopped, 1 on a problem.
    With own_only, only changes this person uploaded. With limits, at most so many an hour or a day: at a
    limit it goes offline, so the servers don't wait for it, and comes back once it is under it."""
    limits = limits or Limits()
    model = review_model(reviewer_cfg, backend)
    if backend == "codex":
        # The reviewers' OpenAI model, whatever --model or writer.toml say the writer's Codex runs on.
        cfg = {**cfg, "agents": {**cfg.get("agents", {}), "codex": {**cfg.get("agents", {}).get("codex", {}),
                                                                    "model": model}}}
    problem = out_of_date(BRANCH)
    if problem:
        raise SystemExit(f"Not reviewing: {problem}. Only the latest version may review.")
    client, me = ready(cfg, login)
    version = desk.review_version(META / "Reviewer" / "reviewer.toml")
    api_key = (SECRETS / "anthropic-api-key").read_text().strip() if backend == "api" else None
    limited = ", ".join(f"at most {n} {per}" for n, per in ((limits.per_hour, "an hour"), (limits.per_day, "a day"))
                        if n)
    log(f"Reviewing for the reviewer servers as trusted reviewer @{me['login']}"
        f"{', only your own changes' if own_only else ''}, up to {capacity} change(s) at a time"
        f"{', ' + limited if limited else ''}, with {model} "
        f"({HOW[backend]}). "
        "Changes are read as text only; nothing of them runs here. Ctrl-C to stop.")

    stopping = threading.Event()

    def stay_online() -> None:
        while not stopping.is_set():
            try:
                # At a limit: paused, so the servers don't wait for this computer, while it finishes what it holds.
                client.call("online", {"capacity": capacity, "version": version, "own_only": own_only,
                                       "paused": limits.reached()})
            except Exception as error:  # noqa: BLE001 - tried again shortly
                log(f"Couldn't tell PhyslibArena you are online: {error}")
            stopping.wait(CHECK_IN_SECONDS)

    def do_job(job: dict) -> None:
        payload = job["payload"]
        log(f"Reviewing change {payload['change_number']}, patch set {payload['patch_set']}, for the reviewers: "
            "the security check and the code review.")
        # A fresh review for every job: nothing carries over from one to the next.
        reviewer = local_review.LocalReview(reviewer_cfg, backend, {}, api_key, log,
                                            parallel=cfg.get("review", {}).get("parallel", 20), writer_cfg=cfg)
        try:
            answer = answer_for(job, version, reviewer, backend, model)
        except Exception as error:  # noqa: BLE001 - the server then reviews it itself
            answer = {"error": f"the review failed here ({type(error).__name__}: {str(error)[:300]})",
                      "version": version}
        mine = desk.fingerprint(payload)
        if not answer.get("error") and not signed.first(mine):
            # Never sign the same change twice: a second job for it could be fishing for a different verdict.
            answer = {"error": "this computer has already reviewed exactly this change", "version": version}
        try:
            client.call("answer", {"id": job["id"], "fingerprint": mine, "result": answer,
                                   "signature": sign(mine, job["id"], answer)})
        except (RuntimeError, OSError, Stop) as error:
            log(f"Couldn't send the answer for change {payload['change_number']} ({error}); the server reviews it "
                "itself.")
            return
        if answer.get("error"):
            log(f"Change {payload['change_number']}: couldn't review it here ({answer['error']}); the server reviews "
                "it itself.")
        elif not answer["pages"]:
            log(f"Change {payload['change_number']}: security check {answer['security']['decision']} (a PhyslibArena "
                "change: no code to review). Signed and sent; the server votes.")
        else:
            low = sum(1 for items in answer["pages"].values() for entry in items.values()
                      if entry.get("error") or entry.get("score", 5) < 5)
            log(f"Change {payload['change_number']}: security check {answer['security']['decision']}; {low} handbook "
                "page(s) below 5. Signed and sent; the server goes on with CI and votes.")

    working: list[threading.Thread] = []
    signed = Signed(SIGNED)
    signing_key()   # made now if need be, so a review never waits on it
    online = threading.Thread(target=stay_online, daemon=True)
    online.start()
    checked = time.monotonic()
    code, restart = 0, False
    try:
        while until is None or not until():
            if time.monotonic() - checked > UP_TO_DATE_SECONDS:
                checked = time.monotonic()
                if selfupdate.can_update() and selfupdate.behind(META):
                    # Only the latest version may review: take nothing new, and stop checking in (the Arena stops
                    # offering this computer jobs within a minute and a half), finish what this computer holds,
                    # then go offline (below) and start again on the latest version (the physlib-frontier command
                    # updates first). Not offline now: that gives back the jobs it holds, which the servers then
                    # review themselves, and the answers it sends as it finishes them would be refused.
                    log("A newer version is out: finishing the reviews under way here, then starting again on it.")
                    restart = True
                    stopping.set()
                    break
                problem = out_of_date(BRANCH)
                if problem and not problem.startswith("it couldn't check"):   # offline: carry on, look again later
                    raise Stop(f"{problem}. Start it again to carry on with the latest version")
            working[:] = [thread for thread in working if thread.is_alive()]
            if limits.reached() or len(working) >= capacity:
                time.sleep(TAKE_EVERY_SECONDS)
                continue
            try:
                job = (client.call("take", {"version": version}) or {}).get("job")
            except (RuntimeError, OSError) as error:
                # The Arena is away, or the connection dropped: carry on once it's back. A job this computer
                # held lapses there, and the server reviews it itself.
                log(f"Couldn't reach PhyslibArena ({error}); trying again in a minute.")
                time.sleep(60)
                continue
            if not job:
                time.sleep(TAKE_EVERY_SECONDS)
                continue
            limits.count()
            thread = threading.Thread(target=do_job, args=(job,), daemon=True)
            thread.start()
            working.append(thread)
        # Done (write-review's change merged or was abandoned, or starting again on a newer version): finish the
        # reviews under way first.
        for thread in working:
            thread.join(timeout=RESERVE_WAIT)
    except KeyboardInterrupt:
        INTERRUPTED.set()
        log("Stopping; reviews under way are left to the servers.")
    except Stop as why:
        log(f"Stopped reviewing: {why}.")
        code = 1
    finally:
        stopping.set()
        try:
            client.call("offline")
        except Exception:  # noqa: BLE001 - the check-in lapses by itself
            pass
    if restart:
        return selfupdate.restart(sys.argv[1:])
    return code


def reviewing_command(capacity: int, backend: str, per_hour: int | None = None,
                      per_day: int | None = None) -> list[str]:
    """write-review's reviewer half: `review`, only your own changes, with write-review's capacity, agent and
    limits (--max-per-hour, --max-per-day)."""
    return ["review", "--self-review-only", "--for-write-review", "--capacity", str(capacity), "--agent", backend,
            *(["--max-per-hour", str(per_hour)] if per_hour else []), *(["--max-per-day", str(per_day)] if per_day else [])]


def write_and_review(argv: list[str], cfg: dict, reviewer_cfg: dict, backend: str, capacity: int, log,
                     login: str | None = None, per_hour: int | None = None, per_day: int | None = None) -> int:
    """`write-review`: write a change (`work`, in a separate process) and review it, and only it, for the
    servers in this one, so the two never share anything. Like `work`, one change by default, seen through
    review until it merges or is abandoned; with --loop, one after another until Ctrl-C."""
    try:
        ready(cfg, login)   # set up as a trusted reviewer, or stop with the steps still to do
    except SystemExit as why:
        raise SystemExit(f"write-review is for trusted reviewers; to write without reviewing, use physlib-frontier "
                         f"work.\n\n{why}") from None
    # The reviewer half's own start-up checks first, so a problem there stops write-review before anything is
    # written (run makes them again).
    review_model(reviewer_cfg, backend)
    problem = out_of_date(BRANCH)
    if problem:
        raise SystemExit(f"Not reviewing: {problem}. Only the latest version may review.")
    # The writer half runs on the same as the reviewer half, unless --agent says otherwise.
    named = any(arg == "--agent" or arg.startswith("--agent=") for arg in argv)
    writing = ["work", *argv] if named else ["work", "--agent", backend, *argv]
    reviewing = reviewing_command(capacity, backend, per_hour, per_day)
    log("Writing in a separate process: " + " ".join(writing))
    INTERRUPTED.clear()
    writer, reviewer = start(writing), start(reviewing)
    again_at, pause = None, 60.0
    try:
        while True:
            ended = writer.poll()
            if ended == selfupdate.UPDATE_EXIT:
                update_clone(log)
                writer = start(writing, updated=True)
            elif ended is not None:
                break
            if reviewer is not None and reviewer.poll() is not None:
                if reviewer.returncode == selfupdate.UPDATE_EXIT:
                    update_clone(log)
                    reviewer, pause = start(reviewing, updated=True), 60.0
                else:
                    log(f"Reviewing here stopped; the servers review your changes meanwhile. Starting it again in "
                        f"{round(pause / 60)} minute(s).")
                    reviewer, again_at, pause = None, time.monotonic() + pause, min(pause * 2, 15 * 60.0)
            if reviewer is None and again_at is not None and time.monotonic() >= again_at:
                reviewer, again_at = start(reviewing), None
            time.sleep(1)
    except KeyboardInterrupt:
        INTERRUPTED.set()
    finally:
        let_finish(writer, log)
        finish_reviewing(reviewer, log)
    code = writer.returncode
    if code is None or code < 0:   # stopped by a signal
        return 0 if INTERRUPTED.is_set() else 1
    return code


def start(args: list[str], updated: bool = False) -> subprocess.Popen:
    """One of write-review's two processes. Once write-review has updated the clone, through the physlib-frontier
    command (which then refreshes the packages and sandbox if the update needs it, without updating again)."""
    env = {**os.environ, selfupdate.SUPERVISED: "1"}
    path = selfupdate.launcher()
    if updated and path:
        return subprocess.Popen([path, *args], env={**env, "PHYSLIB_FRONTIER_NO_UPDATE": "1"})
    return subprocess.Popen([sys.executable, str(WRITER / "writer" / "main.py"), *args], env=env)


def update_clone(log) -> None:
    """Bring the clone up to the latest `main`, for write-review's writer or reviewer half to start again on: one
    update at a time, here, never in both at once."""
    path = selfupdate.launcher()
    if path:
        log("Updating to the latest version.")
        try:
            subprocess.run([path, "update"], timeout=600, env={**os.environ, selfupdate.SUPERVISED: ""})
        except (OSError, subprocess.SubprocessError) as error:
            log(f"Couldn't update ({error}); carrying on with what's here.")


def finish_reviewing(reviewer: subprocess.Popen | None, log) -> None:
    """Stop write-review's reviewer half once the writer is done: it finishes the reviews it holds first. After
    Ctrl-C it has the signal already."""
    if reviewer is None or reviewer.poll() is not None:
        return
    if not INTERRUPTED.is_set():
        log("Finishing the reviews under way here, then stopping.")
        reviewer.send_signal(signal.SIGUSR1)
    try:
        reviewer.wait(timeout=60 if INTERRUPTED.is_set() else RESERVE_WAIT + 60)
        return
    except (subprocess.TimeoutExpired, KeyboardInterrupt):
        pass
    reviewer.terminate()
    try:
        reviewer.wait(timeout=30)
    except subprocess.TimeoutExpired:
        reviewer.kill()


def let_finish(writer: subprocess.Popen, log) -> None:
    """Stop the writer as Ctrl-C does and wait while it tidies up (it gives back a claim it holds, and stops
    its agent and sandbox), rather than cut that short. With Ctrl-C it has already had the signal: a second
    would interrupt its tidying."""
    if writer.poll() is not None:
        return
    if not INTERRUPTED.is_set():
        writer.send_signal(signal.SIGINT)
    log("Waiting for the writer to stop: it gives back what it holds first.")
    try:
        writer.wait(timeout=WRITER_STOP_SECONDS)
        return
    except subprocess.TimeoutExpired:
        log("The writer is taking too long to stop; ending it.")
    except KeyboardInterrupt:   # Ctrl-C again: don't wait
        pass
    writer.terminate()
    try:
        writer.wait(timeout=30)
    except subprocess.TimeoutExpired:
        writer.kill()
