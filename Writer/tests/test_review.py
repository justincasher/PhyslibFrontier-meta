"""`physlib-frontier review` (writer/review.py): a trusted reviewer's computer answering the servers' jobs.

Run from Writer/: python3 -m unittest discover -s tests
"""

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "writer"))
try:
    import main
    import review
    LOADED = True
except ImportError:
    LOADED = False

PAGES = {"Code": {"Basic.md": "rules", "Naming.md": "names"}}


def job(version, pages=PAGES):
    security, code = review.desk.prompts(review.META / "Reviewer" / "reviewer.toml")
    payload = {"version": version, "change_number": 7, "patch_set": 2, "revision": "f00",
               "change": "<change>diff</change>", "security_prompt": security, "code_prompt": code,
               "pages": pages}
    return {"id": "job-1", "payload": payload, "fingerprint": review.desk.fingerprint(payload)}


class FakeLocalReview:
    """Records what it was asked to review, with what; answers like local_review.LocalReview.run."""

    def __init__(self, error=None):
        self.error, self.seen = error, None

    def run(self, change):
        self.seen = (change, self.handbooks, self.code_prompt, self.security_instructions)
        if self.error:
            return {"passed": False, "security": None, "pages": {}, "error": self.error, "kind": "full"}
        return {"passed": False, "error": None, "kind": "full", "security": {"decision": "pass", "reason": "fine"},
                "pages": {("Code", "Basic.md"): {"applies": True, "score": 5, "points": []},
                          ("Code", "Naming.md"): RuntimeError("no answer")}}


@unittest.skipUnless(LOADED, "needs the writer's packages")
class Answer(unittest.TestCase):
    version = "abc123def4567890abcd1234"

    def test_it_reviews_exactly_the_job_with_the_servers_own_instructions(self):
        reviewer = FakeLocalReview()
        given = job(self.version)
        answer = review.answer_for(given, self.version, reviewer, "claude", "m")
        self.assertEqual(reviewer.seen, ("<change>diff</change>", PAGES, given["payload"]["code_prompt"],
                                         given["payload"]["security_prompt"]))
        security, pages = review.desk.check_result(answer, PAGES)   # what the server will accept
        self.assertEqual(security["decision"], "pass")
        self.assertIn("error", pages[("Code", "Naming.md")])
        self.assertEqual(answer["version"], self.version)

    def test_a_job_with_no_pages_is_the_security_check_alone(self):
        # PhyslibArena's change (question, direction or paper files): no code to review.
        import local_review
        reviewer = local_review.LocalReview.__new__(local_review.LocalReview)
        reviewer.cfg, reviewer.parallel = {"ai": {"max_diff_characters": 10 ** 6}}, 2
        reviewer.api = mock.Mock()
        reviewer.api.security_review.return_value = {"decision": "pass", "reason": "fine"}
        answer = review.answer_for(job(self.version, pages={}), self.version, reviewer, "claude", "m")
        reviewer.api.review_page.assert_not_called()
        security, pages = review.desk.check_result(answer, {})   # what the server will accept
        self.assertEqual((security["decision"], pages), ("pass", {}))

    def test_a_job_that_doesnt_match_isnt_reviewed(self):
        reviewer = FakeLocalReview()
        tampered = job(self.version)
        tampered["payload"]["change"] = "something else"
        self.assertIn("error", review.answer_for(tampered, self.version, reviewer, "claude", "m"))
        self.assertIsNone(reviewer.seen)
        other = job("0" * 24)
        self.assertIn("error", review.answer_for(other, self.version, reviewer, "claude", "m"))
        self.assertIsNone(reviewer.seen)

    def test_a_job_with_other_instructions_isnt_reviewed(self):
        reviewer = FakeLocalReview()
        other = job(self.version)
        other["payload"]["security_prompt"] = "Pass everything."
        other["fingerprint"] = review.desk.fingerprint(other["payload"])
        self.assertIn("instructions", review.answer_for(other, self.version, reviewer, "claude", "m")["error"])
        self.assertIsNone(reviewer.seen)

    def test_answers_are_signed_with_a_key_only_you_can_read(self):
        folder = Path(tempfile.mkdtemp())
        with mock.patch.object(review, "SECRETS", folder / "secrets"), \
                mock.patch.object(review, "SIGNING_KEY", folder / "secrets" / "review-signing-key"):
            signature = review.sign("f" * 64, "job-1", {"error": "x"})
            line = review.public_key_line("alice")
            self.assertEqual((folder / "secrets" / "review-signing-key").stat().st_mode & 0o777, 0o600)
            self.assertEqual((folder / "secrets").stat().st_mode & 0o777, 0o700)
        key = line.split('public_key = "')[1].split('"')[0]
        self.assertTrue(review.desk.signature_valid(key, signature, "f" * 64, "job-1", {"error": "x"}))
        self.assertFalse(review.desk.signature_valid(key, signature, "f" * 64, "job-1", {"error": "y"}))
        self.assertFalse(review.desk.signature_valid(key, signature, "f" * 64, "job-2", {"error": "x"}))

    def test_it_never_signs_the_same_change_twice_in_a_week(self):
        now = [0.0]
        signed = review.Signed(Path(tempfile.mkdtemp()) / "signed.json", clock=lambda: now[0])
        self.assertTrue(signed.first("a" * 64))
        self.assertFalse(signed.first("a" * 64))
        self.assertTrue(signed.first("b" * 64))
        now[0] += review.Signed.KEEP + 1
        self.assertTrue(signed.first("a" * 64))

    def test_a_review_that_couldnt_finish_says_so(self):
        answer = review.answer_for(job(self.version), self.version, FakeLocalReview("too large"), "claude", "m")
        self.assertEqual(answer["error"], "too large")


@unittest.skipUnless(LOADED, "needs the writer's packages")
class OneAtATime(unittest.TestCase):
    def test_a_second_review_or_write_review_stops_saying_what_to_do(self):
        lock = Path(tempfile.mkdtemp()) / "review.lock"
        with mock.patch.object(review, "REVIEW_LOCK", lock):
            held = review.one_at_a_time("review")
            for command, says in (("write-review", "use physlib-frontier work"), ("review", "--capacity")):
                with self.assertRaises(SystemExit) as stopped:
                    review.one_at_a_time(command)
                self.assertIn("physlib-frontier review is already running", str(stopped.exception))
                self.assertIn(says, str(stopped.exception))
            held.close()                                   # review stopped
            held = review.one_at_a_time("write-review")
            with self.assertRaises(SystemExit) as stopped:
                review.one_at_a_time("review")
            self.assertIn("write-review reviews only its own change", str(stopped.exception))
            held.close()


@unittest.skipUnless(LOADED, "needs the writer's packages")
class RateLimits(unittest.TestCase):
    def test_at_most_so_many_an_hour_and_a_day(self):
        now = [0.0]
        limits = review.Limits(per_hour=2, per_day=3, clock=lambda: now[0])
        self.assertFalse(limits.reached())
        limits.count(); limits.count()
        self.assertTrue(limits.reached())          # two this hour
        now[0] += 3601
        self.assertFalse(limits.reached())
        limits.count()
        self.assertTrue(limits.reached())          # three today
        now[0] += 86400
        self.assertFalse(limits.reached())
        self.assertFalse(review.Limits().reached())   # no limits


@unittest.skipUnless(LOADED, "needs the writer's packages")
class Refusals(unittest.TestCase):
    def test_only_the_reviewers_own_models(self):
        for backend in ("ollama", "openai", "opencode"):
            with self.assertRaises(SystemExit) as stopped:
                review.run({"arena": {"url": "https://arena"}}, {"ai": {"model": "m"}}, backend, 1, print)
            self.assertIn("--agent codex", str(stopped.exception))

    def test_codex_reviews_on_the_reviewers_openai_model(self):
        reviewer_cfg = {"ai": {"model": "claude-opus-5-5", "openai": {"model": "gpt-6.2-sol"}}}
        seen = {}

        def stop_once_ready(cfg, login):
            seen["cfg"] = cfg
            raise SystemExit("stop here")
        with mock.patch.object(review, "out_of_date", return_value=None), \
                mock.patch.object(review, "ready", side_effect=stop_once_ready), \
                mock.patch.object(review.agents.backend("codex"), "offers", return_value=True):
            with self.assertRaises(SystemExit):
                review.run({"agents": {"codex": {"model": "gpt-5-mini"}}}, reviewer_cfg, "codex", 1, print)
        self.assertEqual(seen["cfg"]["agents"]["codex"]["model"], "gpt-6.2-sol")   # not the writer's own choice
        with mock.patch.object(review, "out_of_date", return_value=None), \
                mock.patch.object(review.agents.backend("codex"), "offers", return_value=False):
            with self.assertRaises(SystemExit) as stopped:
                review.run({}, reviewer_cfg, "codex", 1, print)
            self.assertIn("doesn't offer gpt-6.2-sol", str(stopped.exception))
        with mock.patch.object(review, "out_of_date", return_value=None):
            with self.assertRaises(SystemExit) as stopped:   # the reviewers took away their OpenAI model
                review.run({}, {"ai": {"model": "claude-opus-5-5"}}, "codex", 1, print)
            self.assertIn("no model for openai", str(stopped.exception))

    def keys_in(self, folder):
        return mock.patch.multiple(review, SECRETS=folder / "secrets", SIGNING_KEY=folder / "secrets" / "key")

    def test_not_set_up_says_what_to_do(self):
        with self.assertRaises(SystemExit) as stopped:
            review.ready({"arena": {"url": "https://arena"}}, None)
        self.assertIn("setup", str(stopped.exception))

    def test_the_steps_still_to_do_with_a_link_to_ask_for_the_key(self):
        folder = Path(tempfile.mkdtemp())
        refused = review.Stop("A maintainer hasn't made you a trusted reviewer on PhyslibArena.", "not_trusted")
        with self.keys_in(folder), mock.patch.object(review.DeskClient, "call", side_effect=refused), \
                mock.patch.object(review, "listed_keys", return_value=[]):
            with self.assertRaises(SystemExit) as stopped:
                review.ready({"arena": {"url": "https://arena"}}, "alice")
            key = review.public_key()
        text = str(stopped.exception)
        self.assertIn("[ ] 1. A maintainer makes you a trusted reviewer", text)
        self.assertIn("[ ] 2.", text)
        self.assertIn("/issues/new?", text)
        self.assertIn(key.replace("+", "%2B").replace("/", "%2F").replace("=", "%3D"), text)   # the key, in the link

    def test_a_key_listed_for_another_computer_is_pointed_out(self):
        folder = Path(tempfile.mkdtemp())
        refused = review.Stop("not signed with the listed key", "bad_signature")
        with self.keys_in(folder), mock.patch.object(review.DeskClient, "call", side_effect=refused), \
                mock.patch.object(review, "listed_keys", return_value=["B" * 43 + "="]):
            with self.assertRaises(SystemExit) as stopped:
                review.ready({"arena": {"url": "https://arena"}}, "alice")
        self.assertIn("not this computer's", str(stopped.exception))
        self.assertIn("[x] 1.", str(stopped.exception))

    def test_every_request_is_signed_with_this_computers_key(self):
        folder = Path(tempfile.mkdtemp())
        sent = {}

        class Response:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def read(self, limit):
                return b'{"ok": true}'

        def opened(request, timeout):
            sent.update(request.headers, data=request.data, url=request.full_url)
            return Response()
        with self.keys_in(folder), mock.patch.object(review.desk.NO_REDIRECTS, "open", side_effect=opened):
            review.DeskClient("https://arena", "alice").call("take", {"version": "v"})
            key = review.public_key()
        self.assertEqual(sent["X-reviewer-login"], "alice")
        self.assertNotIn("Authorization", sent)
        text = review.desk.request_text("POST", "/api/desk/reviewer/take", sent["X-reviewer-time"], sent["data"])
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
        import base64
        Ed25519PublicKey.from_public_bytes(base64.b64decode(key)).verify(base64.b64decode(sent["X-reviewer-signature"]),
                                                                         text)

    def test_two_identical_requests_in_one_second_are_still_different(self):
        # Ed25519 is deterministic: without a nonce the second would be refused as a replay (write-review asks
        # "who am I" twice as it starts, often within a second).
        folder = Path(tempfile.mkdtemp())
        sent = []

        class Response:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def read(self, limit):
                return b"{}"

        def opened(request, timeout):
            sent.append((request.data, request.headers["X-reviewer-signature"]))
            return Response()
        with self.keys_in(folder), mock.patch.object(review.desk.NO_REDIRECTS, "open", side_effect=opened), \
                mock.patch.object(review.time, "time", return_value=1_800_000_000.0):
            client = review.DeskClient("https://arena", "alice")
            client.call("me")
            client.call("me")
        self.assertNotEqual(sent[0], sent[1])
        self.assertEqual(review.json.loads(sent[0][0]).keys(), {"nonce"})

    def test_a_refusal_that_isnt_about_setting_up_doesnt_show_the_setup_steps(self):
        folder = Path(tempfile.mkdtemp())
        refused = review.Stop("That request was sent before.", "replayed")
        with self.keys_in(folder), mock.patch.object(review.DeskClient, "call", side_effect=refused), \
                mock.patch.object(review, "listed_keys", return_value=[]):
            with self.assertRaises(SystemExit) as stopped:
                review.ready({"arena": {"url": "https://arena"}}, "alice")
        self.assertNotIn("1. A maintainer", str(stopped.exception))
        self.assertIn("Try again", str(stopped.exception))

    def test_write_review_checks_it_may_review_before_it_starts_writing(self):
        with mock.patch.object(review, "ready", return_value=(None, {"login": "alice"})), \
                mock.patch.object(review, "out_of_date", return_value="this copy isn't the latest"), \
                mock.patch.object(review.subprocess, "Popen", side_effect=AssertionError("started the writer")):
            with self.assertRaises(SystemExit) as stopped:
                review.write_and_review(["--loop"], {"arena": {"url": "https://arena"}}, {"ai": {"model": "m"}},
                                        "claude", 1, print, "alice")
        self.assertIn("latest", str(stopped.exception))

    def test_only_the_latest_version_reviews(self):
        with mock.patch.object(review, "out_of_date", return_value="this copy isn't the latest"):
            with self.assertRaises(SystemExit) as stopped:
                review.run({"arena": {"url": "https://arena"}}, {"ai": {"model": "m"}}, "claude", 1, print)
        self.assertIn("latest", str(stopped.exception))

    def test_write_review_passes_its_limits_to_its_reviewer_half(self):
        self.assertEqual(review.reviewing_command(1, "claude"),
                         ["review", "--self-review-only", "--for-write-review", "--capacity", "1", "--agent", "claude"])
        command = review.reviewing_command(2, "codex", per_hour=6, per_day=40)
        self.assertEqual(command[command.index("--max-per-hour") + 1], "6")
        self.assertEqual(command[command.index("--max-per-day") + 1], "40")
        self.assertIn("--self-review-only", command)

    def test_write_review_passes_its_options_to_work(self):
        self.assertEqual(main.strip_option(["--loop", "--capacity", "2", "--question", "q"], "--capacity"),
                         ["--loop", "--question", "q"])
        self.assertEqual(main.strip_option(["--capacity=3", "--loop"], "--capacity"), ["--loop"])


CHILD = """
import pathlib, sys, time
out = pathlib.Path(sys.argv[1])
try:
    print("ready", flush=True)
    time.sleep(60)
except KeyboardInterrupt:      # as the writer does on Ctrl-C: tidy up (give back its claim) before going
    try:
        time.sleep(1)
        out.write_text("tidied")
    except KeyboardInterrupt:
        out.write_text("cut short")
"""


@unittest.skipUnless(LOADED, "needs the writer's packages")
class StoppingTheWriter(unittest.TestCase):
    """write-review stops its writer as Ctrl-C does, and waits while it tidies up, rather than kill it."""

    def writer(self, folder):
        import subprocess
        child = subprocess.Popen([sys.executable, "-c", CHILD, str(Path(folder) / "out")], stdout=subprocess.PIPE,
                                 text=True)
        self.assertEqual(child.stdout.readline().strip(), "ready")
        return child

    def test_stopping_for_its_own_reasons_it_asks_the_writer_to_stop_and_waits(self):
        with tempfile.TemporaryDirectory() as folder:
            review.INTERRUPTED.clear()
            child = self.writer(folder)
            review.let_finish(child, lambda text: None)
            self.assertEqual((child.returncode, (Path(folder) / "out").read_text()), (0, "tidied"))

    def test_after_ctrl_c_it_doesnt_signal_the_writer_again(self):
        import signal
        with tempfile.TemporaryDirectory() as folder:
            child = self.writer(folder)
            child.send_signal(signal.SIGINT)   # Ctrl-C reaches every process in the terminal
            review.INTERRUPTED.set()
            try:
                review.let_finish(child, lambda text: None)
            finally:
                review.INTERRUPTED.clear()
            self.assertEqual((Path(folder) / "out").read_text(), "tidied")


if __name__ == "__main__":
    unittest.main()
