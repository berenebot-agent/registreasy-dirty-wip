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
        maintenance.change("gc-settings", {"enabled": True, "time": "03:00"})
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

    def test_unsaved_schedule_does_not_run_with_pending_work(self):
        (self.data / maintenance.PENDING).touch()
        maintenance.schedule(self.now)
        status = maintenance.status()
        self.assertFalse(status["active"])
        self.assertFalse(status["enabled"])
        self.assertIsNone(status["next_run"])
        self.assertEqual(status["time"], "03:00")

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
            maintenance.change("gc-settings", {"enabled": True, "time": "03:00"})
            status = maintenance.status()
            self.assertEqual(status["timezone"], "Australia/Perth")
            self.assertEqual(status["next_run"], "2026-12-02T19:00:00+00:00")
            (self.data / maintenance.PENDING).touch()
            maintenance.schedule(self.now)
            self.assertFalse(maintenance.active())

    def test_saved_timezone_is_used_and_preserved_by_older_clients(self):
        maintenance.change("gc-settings", {"enabled": True, "time": "11:00", "timezone": "Australia/Perth"})
        maintenance.change("gc-settings", {"enabled": True, "time": "11:00"})
        self.assertEqual(maintenance.status()["timezone"], "Australia/Perth")
        (self.data / maintenance.PENDING).touch()
        maintenance.schedule(self.now)
        self.assertTrue(maintenance.active())

    def test_invalid_timezone_does_not_change_settings(self):
        for timezone in ("No/Such_Zone", "../UTC", "", None, 42):
            with self.subTest(timezone=timezone), self.assertRaises(ValueError):
                maintenance.change("gc-settings", {"enabled": True, "time": "03:00", "timezone": timezone})
        self.assertEqual(maintenance.status()["timezone"], "UTC")
        self.assertFalse((self.data / maintenance.STATE).exists())

    def test_next_window_skips_missing_dst_time_and_handles_repeated_time(self):
        state = {"settings": {"enabled": True, "time": "02:30", "timezone": "America/New_York"}}
        before_spring = dt.datetime(2026, 3, 8, 6, tzinfo=dt.timezone.utc)
        self.assertEqual(maintenance.view(state, before_spring)["next_run"], "2026-03-09T06:30:00+00:00")
        state["settings"]["time"] = "01:30"
        between_folds = dt.datetime(2026, 11, 1, 6, tzinfo=dt.timezone.utc)
        self.assertEqual(maintenance.view(state, between_folds)["next_run"], "2026-11-01T06:30:00+00:00")
        state["scheduled_date"] = "2026-11-01"
        self.assertEqual(maintenance.view(state, between_folds)["next_run"], "2026-11-02T06:30:00+00:00")

    def test_interrupted_run_is_reported_without_requeueing(self):
        pending = self.data / maintenance.PENDING
        pending.touch()
        maintenance.change("gc-run", {})
        maintenance.finish("interrupted")
        self.assertFalse(maintenance.active())
        self.assertTrue(pending.exists())
        self.assertEqual(maintenance.status()["last_run"]["outcome"], "interrupted")
