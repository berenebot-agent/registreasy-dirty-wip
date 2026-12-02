import datetime as dt
import pathlib
import tempfile
import unittest
from unittest import mock

import maintenance


class MaintenanceTest(unittest.TestCase):
    now = dt.datetime(2026, 12, 2, 3, tzinfo=dt.timezone.utc)

    def setUp(self):
        self.data = pathlib.Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(mock.patch.object(maintenance, "DATA", self.data))
        self.enterContext(mock.patch.object(maintenance, "LOCK", self.data / "gc.lock"))
        self.enterContext(mock.patch.dict(maintenance.os.environ, {"TZ": "UTC"}))
        self.enterContext(mock.patch.object(maintenance, "utc_now", return_value=self.now))

    def test_scheduled_gc_waits_for_pending_work_and_never_retries_same_window(self):
        self.assertEqual(maintenance.status()["time"], "03:00")
        maintenance.schedule(self.now)
        self.assertFalse(maintenance.active())
        pending = self.data / maintenance.PENDING
        pending.touch()
        maintenance.schedule(self.now - dt.timedelta(minutes=1))
        self.assertFalse(maintenance.active())
        maintenance.schedule(self.now)
        self.assertTrue(maintenance.active())
        maintenance.finish("failed")
        self.assertTrue(pending.exists())
        maintenance.schedule(self.now)
        self.assertFalse(maintenance.active())
        self.assertEqual(maintenance.status()["last_run"]["outcome"], "failed")

    def test_manual_run_works_when_disabled_and_without_pending_work(self):
        maintenance.change("gc-settings", {"enabled": False, "time": "13:30"})
        self.assertIsNone(maintenance.status()["next_run"])
        maintenance.change("gc-run", {})
        with self.assertRaises(maintenance.Busy):
            maintenance.change("gc-run", {})
        (self.data / maintenance.PENDING).touch()
        maintenance.finish("completed")
        status = maintenance.status()
        self.assertFalse(status["active"])
        self.assertFalse(status["cleanup_pending"])
        self.assertEqual(status["time"], "13:30")
        self.assertEqual(status["last_run"]["trigger"], "manual")

    def test_timezone_and_missed_window(self):
        with mock.patch.dict(maintenance.os.environ, {"TZ": "Australia/Perth"}):
            status = maintenance.status()
            self.assertEqual(status["timezone"], "Australia/Perth")
            self.assertEqual(status["next_run"], "2026-12-02T19:00:00+00:00")
            (self.data / maintenance.PENDING).touch()
            maintenance.schedule(self.now)
            self.assertFalse(maintenance.active())

    def test_interrupted_run_is_reported_without_requeueing(self):
        pending = self.data / maintenance.PENDING
        pending.touch()
        maintenance.change("gc-run", {})
        maintenance.finish("interrupted")
        self.assertFalse(maintenance.active())
        self.assertTrue(pending.exists())
        self.assertEqual(maintenance.status()["last_run"]["outcome"], "interrupted")
