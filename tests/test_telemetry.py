import pathlib
import tempfile
import unittest
from unittest import mock

import inventory
import quollcall
import telemetry


class FakeClient:
    def __init__(self):
        self.consents, self.sent, self.fail = [], [], None

    def set_consent(self, level, version):
        self.consents.append((level, version))

    def send_feedback(self, feedback):
        if self.fail:
            raise self.fail
        self.sent.append(feedback)

    def preview_telemetry(self, level, version, metrics=None, errors=None):
        return {"consent_level": level, "metrics": metrics, "errors": errors}


class TelemetryTest(unittest.TestCase):
    def setUp(self):
        self.data = pathlib.Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(mock.patch.object(telemetry, "DATA", self.data))
        self.enterContext(mock.patch.dict(telemetry.os.environ, {"DO_NOT_TRACK": ""}))
        self.enterContext(mock.patch.object(telemetry, "COUNTS", {}))
        self.enterContext(mock.patch.object(telemetry, "FEEDBACK_LOG", {}))
        self.client = FakeClient()
        self.enterContext(mock.patch.object(telemetry, "CLIENT", self.client))

    def test_consent_is_stored_and_applied_and_withdrawal_stops_the_client(self):
        telemetry.set_consent({"level": 2})
        self.assertEqual(self.client.consents, [(2, 1)])
        self.assertTrue(telemetry.view()["reporting"])
        telemetry.set_consent({"level": 0})
        self.assertEqual(self.client.consents[-1], (0, 0))
        self.assertFalse(telemetry.view()["reporting"])
        for bad in (3, "1", True, None):
            with self.assertRaises(ValueError):
                telemetry.set_consent({"level": bad})

    def test_withdrawal_applies_even_if_saving_fails(self):
        with mock.patch.object(telemetry, "DATA", self.data / "missing"), self.assertRaises(OSError):
            telemetry.set_consent({"level": 0})
        self.assertEqual(self.client.consents, [(0, 0)])

    def test_do_not_track_overrides_stored_consent(self):
        telemetry.set_consent({"level": 2})
        with mock.patch.dict(telemetry.os.environ, {"DO_NOT_TRACK": "true"}):
            state = telemetry.view()
        self.assertEqual((state["level"], state["reporting"], state["do_not_track"]), (2, False, True))

    def test_payload_carries_only_catalogued_fields(self):
        telemetry.count("inventory_loads_total", 3)
        telemetry.count("delete_refused")
        with mock.patch.object(telemetry, "GAUGES", lambda: {"repositories_total": 4, "pull_auth_required": False}):
            metrics, errors = telemetry.snapshot()
        names = {n for n, _, _ in telemetry.CATALOG}
        self.assertLessEqual(set(metrics) | set(errors), names)
        self.assertEqual((metrics["inventory_loads_total"], metrics["repositories_total"], errors), (3, 4, {"delete_refused": 1}))

    def test_real_gauges_fit_the_catalogue_and_sdk_validation(self):
        gauges = inventory.telemetry_gauges()
        self.assertLessEqual(set(gauges), {n for n, k, _ in telemetry.CATALOG if k == "gauge"})
        client = quollcall.Client(quollcall.Config(product="registreasy", version="dev", origin="https://telemetry.hgolabs.com",
                                                   data_dir=str(self.data), deployment="docker"))
        metrics, errors = telemetry.snapshot()
        data = client.preview_telemetry(2, 1, metrics, errors)  # validates names, types and ranges
        self.assertNotIn("repo", str(data).lower().replace("repositories_total", ""))
        self.assertFalse(list(self.data.iterdir()))  # preview creates no identity

    def test_feedback_validation_errors_and_rate_limit(self):
        for body in ({"message": ""}, {"message": "x" * 5001}, {"message": "hi", "type": "nope"}, {"message": "hi", "reply_email": "bad"}):
            with self.assertRaises(ValueError):
                telemetry.send_feedback(body, "pull")
        for _ in range(5):
            telemetry.send_feedback({"type": "bug", "message": "hi"}, "pull")
        with self.assertRaises(telemetry.FeedbackError) as caught:
            telemetry.send_feedback({"message": "hi"}, "pull")
        self.assertEqual(caught.exception.status, 429)
        telemetry.send_feedback({"message": "hi"}, "push")  # limit is per user
        self.assertEqual(self.client.sent[0].type, "bug")

    def test_feedback_failures_map_to_safe_messages(self):
        for error, status in ((quollcall.DeliveryUncertainError("x"), 502), (quollcall.BusyError("x"), 429),
                              (quollcall.ResponseError("x"), 502)):
            self.client.fail = error
            with self.assertRaises(telemetry.FeedbackError) as caught:
                telemetry.send_feedback({"message": "secret text"}, "u%d" % status + type(error).__name__)
            self.assertEqual(caught.exception.status, status)
            self.assertNotIn("secret text", caught.exception.message)

    def test_feedback_unavailable_without_client(self):
        with mock.patch.object(telemetry, "CLIENT", None), self.assertRaises(telemetry.FeedbackError) as caught:
            telemetry.send_feedback({"message": "hi"}, "pull")
        self.assertEqual(caught.exception.status, 503)
