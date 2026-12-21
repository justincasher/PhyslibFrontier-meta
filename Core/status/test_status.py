import copy
import csv
import io
import unittest
from unittest.mock import patch

import status


class StatusTest(unittest.TestCase):
    def setUp(self):
        self.original = copy.deepcopy(status.STATE)
        self.addCleanup(self.restore)

    def restore(self):
        with status.LOCK:
            status.STATE.clear()
            status.STATE.update(self.original)

    def test_pipeline_refresh_and_failure_are_independent_of_health(self):
        status.STATE["checks"] = {"Gerrit": {"state": status.OK}}
        with patch.object(status, "fetch_changes", return_value=[]):
            status.refresh_pipeline()
        good = copy.deepcopy(status.STATE["pipeline"])
        self.assertIsNone(good["error"])
        self.assertTrue(status.healthy())
        with patch.object(status, "fetch_changes", side_effect=OSError("offline")):
            status.refresh_pipeline()
        self.assertTrue(status.healthy())
        self.assertEqual(status.STATE["pipeline"]["days"], good["days"])
        self.assertEqual(status.STATE["pipeline"]["checked"], good["checked"])
        self.assertIsNotNone(status.STATE["pipeline"]["error"])

    def test_a_change_the_reviewer_gave_up_on_needs_a_person_and_isnt_waiting(self):
        def change(*texts):
            return {"current_revision": "r", "revisions": {"r": {"_number": 2}},
                    "messages": [{"tag": status.REVIEWER_TAG, "_revision_number": 2, "date": f"2026-12-17 10:0{i}:00",
                                  "message": text} for i, text in enumerate(texts)]}
        self.assertEqual(status.review_state(change()), "waiting")
        self.assertEqual(status.review_state(change("Patch Set 2:\n\nThe reviewer couldn't finish.")), "needs_person")
        self.assertEqual(status.review_state(change("Patch Set 2: Security-Check+1 Verified+1\n\nCode review: no vote.")),
                         "needs_person")
        self.assertEqual(status.review_state(change("Patch Set 2:\n\ngave up", "Patch Set 2: Verified-1\n\nCI: failed.")),
                         "reviewed")

    def test_version_refresh_retains_pinned_snapshot(self):
        pinned = {"revision": "a" * 40, "lean": "lean"}
        with patch.object(status, "pinned_versions", return_value=pinned):
            status.refresh_versions()
        rendered = status.render_versions(status.STATE["versions"])
        self.assertIn("Configured Lean toolchain", rendered)
        self.assertNotIn("Mathlib revision", rendered)
        self.assertNotIn("Physlib revision", rendered)
        with patch.object(status, "pinned_versions", side_effect=OSError("offline")):
            status.refresh_versions()
        self.assertEqual(status.STATE["versions"]["revision"], pinned["revision"])
        self.assertIn("last refresh failed", status.render_versions(status.STATE["versions"]))

    def test_observatory_csv(self):
        self.assertIsNone(status.observatory_csv({}))
        row = dict.fromkeys(("files", "lines", "definitions", "results", "types", "questions",
                            "solution_evidence", "partial_evidence", "no_evidence", "directions",
                            "papers", "annotation_records"), 0)
        row.update(revision="a" * 40, committed_at="2026-12-13T00:00:00+00:00")
        data = {"history": [row], "checked": row["committed_at"], "history_covers_30_days": False, "error": None}
        rows = list(csv.DictReader(io.StringIO(status.observatory_csv(data))))
        self.assertEqual(rows[0]["revision"], row["revision"])
        self.assertEqual(rows[0]["history_covers_30_days"], "False")

    def test_pipeline_csv(self):
        self.assertIsNone(status.pipeline_csv({}))
        data = {"checked": "2026-12-13T00:00:00+00:00", "error": "offline",
                "days": [{"date": "2026-12-13", "created": 2, "merged": 1, "abandoned": 0}]}
        rows = list(csv.DictReader(io.StringIO(status.pipeline_csv(data))))
        self.assertEqual(rows[0]["date_utc"], "2026-12-13")
        self.assertEqual(rows[0]["created"], "2")
        self.assertEqual(rows[0]["stale"], "True")


if __name__ == "__main__":
    unittest.main()


class BackupCheckTest(unittest.TestCase):
    """The status page's Backups check, from the record Core/server/backup writes."""

    def record(self, hours_ago, result="ok", offsite="yes"):
        when = (status.now() - status.dt.timedelta(hours=hours_ago)).isoformat(timespec="seconds")
        return lambda: {"time": when, "result": result, "message": "3 repositories and the settings, 2M", "offsite": offsite}

    def test_a_recent_off_site_backup_is_ok(self):
        self.assertEqual(status.check_backup(self.record(5))["state"], status.OK)

    def test_a_failed_old_or_missing_backup_warns(self):
        for read in (self.record(5, result="failed"), self.record(40), lambda: None):
            self.assertEqual(status.check_backup(read)["state"], status.WARN)

    def test_a_backup_only_on_this_disk_is_shown_as_off(self):
        self.assertEqual(status.check_backup(self.record(5, offsite=""))["state"], status.OFF)

    def test_a_change_that_needs_a_person_is_not_an_outage(self):
        with status.LOCK:
            saved = dict(status.STATE)
            status.STATE["checks"] = {"Gerrit": {"state": status.OK}, "Needs a person": {"state": status.WARN}}
        try:
            self.assertTrue(status.healthy())
        finally:
            with status.LOCK:
                status.STATE.clear(); status.STATE.update(saved)
