"""Telemetry consent, QuollCall reporting and feedback.

Nothing is sent, no identity is created and no provider runs until the admin
chooses level 1 or 2. Counters are in memory and start with the process."""
import json
import logging
import os
import pathlib
import re
import tempfile
import threading
import time

try:
    import quollcall
except ImportError:  # SDK missing: consent still works, nothing is sent
    quollcall = None

DATA = pathlib.Path("/data")
STATE = ".registreasy-telemetry.json"
ORIGIN = "https://telemetry.hgolabs.com"
PRODUCT = "registreasy"
POLICY_VERSION = 1
LOCK = threading.Lock()
CLIENT = None
GAUGES = lambda: {}  # replaced by inventory.py: returns the installation gauges
COUNTS = {}
COUNT_LOCK = threading.Lock()
FEEDBACK_TYPES = ("general", "feature_request", "bug")
EMAIL_RE = re.compile(r"[^@\s]{1,64}@[^@\s]{1,189}")
FEEDBACK_LIMIT, FEEDBACK_WINDOW = 5, 3600
FEEDBACK_LOG = {}
log = logging.getLogger("registreasy.telemetry")


class FeedbackError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status, self.message = status, message


# (name, kind, description). The UI renders this table and the previews.
CATALOG = [
    ("repositories_total", "gauge", "Repositories in the registry."),
    ("tags_total", "gauge", "Tags across all repositories."),
    ("registry_size_mib", "gauge", "Last measured registry size in MiB (omitted if never measured)."),
    ("pull_auth_required", "gauge", "Whether pulls require sign-in."),
    ("gc_schedule_enabled", "gauge", "Whether scheduled garbage collection is on."),
    ("storage_writable", "gauge", "Whether the data directory is writable."),
    ("gc_last_run_succeeded", "gauge", "Whether the last garbage collection run completed (omitted if none has run)."),
    ("storage_free_percent", "gauge", "Free space on the data volume, as a percentage."),
    ("inventory_loads_total", "counter", "Inventory loads since the process started."),
    ("sign_ins_total", "counter", "Successful sign-ins since the process started."),
    ("delete_previews_total", "counter", "Delete previews since the process started."),
    ("delete_requests_total", "counter", "Confirmed delete requests since the process started."),
    ("tags_deleted_total", "counter", "Tags deleted since the process started."),
    ("feedback_sent_total", "counter", "Feedback submissions since the process started."),
    ("registry_unavailable", "error", "Requests that failed because the registry was unreachable."),
    ("tags_unavailable", "error", "Repositories whose tag list could not be read."),
    ("inventory_limit_exceeded", "error", "Inventory loads that hit the size limit."),
    ("delete_refused", "error", "Deletes the registry refused."),
    ("delete_conflict", "error", "Deletes rejected because the registry changed after the preview."),
    ("storage_unwritable", "error", "Health checks that found the data directory unwritable."),
    ("sign_in_throttled", "error", "Sign-in attempts that were rate limited."),
]


def do_not_track():
    return os.environ.get("DO_NOT_TRACK", "").strip().lower() in ("1", "true")


def read_level():
    """None = undecided. Unreadable or unknown values fail closed to undecided."""
    try:
        state = json.loads((DATA / STATE).read_text())
        level = state["level"]
        if type(level) is int and level in (0, 1, 2) and state.get("policy_version") == POLICY_VERSION:
            return level
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


ERROR_NAMES = {n for n, k, _ in CATALOG if k == "error"}
COUNTER_NAMES = {n for n, k, _ in CATALOG if k == "counter"}


def count(name, amount=1):
    """Count an event. Always counted (in memory only); transmitted only after consent."""
    with COUNT_LOCK:
        COUNTS[name] = COUNTS.get(name, 0) + amount


def snapshot():
    """(metrics, errors): gauges plus counters, and non-zero error counters."""
    with COUNT_LOCK:
        counts = dict(COUNTS)
    metrics = dict(GAUGES())
    metrics.update({n: counts.get(n, 0) for n in COUNTER_NAMES})
    return metrics, {n: v for n, v in counts.items() if n in ERROR_NAMES and v}


def metrics_provider():
    # The SDK leaves consent levels to the app: usage data goes out only at level 2.
    return snapshot()[0] if read_level() == 2 else {}


def errors_provider():
    return snapshot()[1] if read_level() == 2 else {}


def version():
    value = os.environ.get("REGISTREASY_VERSION", "") or "dev"
    return value if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.+_-]{0,63}", value) else "dev"


def deployment():
    value = os.environ.get("REGISTREASY_TELEMETRY_DEPLOYMENT", "docker")
    return value if re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,31}", value) else ""


def start():
    """Create the client and apply stored consent. Never raises: telemetry is not on the request path."""
    global CLIENT
    if quollcall is None:
        log.warning("QuollCall SDK not importable; telemetry and feedback are unavailable")
        return
    try:
        client = quollcall.Client(quollcall.Config(
            product=PRODUCT, version=version(), origin=ORIGIN, data_dir=str(DATA), deployment=deployment()))
        client.set_metrics_provider(metrics_provider)
        client.set_errors_provider(errors_provider)
        level = read_level()
        # Honour stored consent only if a later withdrawal could be saved too.
        if level in (1, 2) and os.access(DATA, os.W_OK):
            client.set_consent(level, POLICY_VERSION)
        client.start()
        CLIENT = client
    except Exception as exc:  # noqa: BLE001 - never break the app over telemetry
        log.warning("telemetry unavailable: %s", type(exc).__name__)


def stop():
    if CLIENT is not None:
        CLIENT.stop(2.0)


def preview(level):
    metrics, errors = snapshot()
    if CLIENT is None:
        return None
    try:
        if level == 1:
            return CLIENT.preview_telemetry(1, POLICY_VERSION)
        return CLIENT.preview_telemetry(2, POLICY_VERSION, metrics, errors)
    except Exception:  # noqa: BLE001
        return None


def view():
    level = read_level()
    return {
        "level": level,  # null undecided, 0 declined, 1 install count, 2 usage metadata
        "policy_version": POLICY_VERSION,
        "do_not_track": do_not_track(),
        "reporting": bool(CLIENT and level in (1, 2) and not do_not_track() and os.access(DATA, os.W_OK)),
        "feedback_available": CLIENT is not None,
        "previews": {"1": preview(1), "2": preview(2)},
        "catalog": [{"name": n, "kind": k, "description": d} for n, k, d in CATALOG],
        "never_collected": "Repository, image and tag names, digests, usernames, passwords, IP addresses, "
                           "hostnames, URLs, file paths and raw error text.",
    }


def set_consent(body):
    level = body.get("level")
    if type(level) is not int or level not in (0, 1, 2):
        raise ValueError("level must be 0, 1 or 2")
    with LOCK:
        if level == 0 and CLIENT is not None:
            CLIENT.set_consent(0, 0)  # stop first: withdrawal applies even if saving fails
        with tempfile.NamedTemporaryFile(mode="w", dir=DATA, delete=False) as stream:
            path = pathlib.Path(stream.name)
            try:
                json.dump({"level": level, "policy_version": POLICY_VERSION}, stream)
                stream.flush()
                os.fsync(stream.fileno())
                path.replace(DATA / STATE)
            finally:
                path.unlink(missing_ok=True)
        if level > 0 and CLIENT is not None:
            CLIENT.set_consent(level, POLICY_VERSION)
    return view()


def clean_feedback(body):
    kind = body.get("type", "general")
    subject = body.get("subject") or ""
    message = body.get("message")
    email = body.get("reply_email") or ""
    if kind not in FEEDBACK_TYPES:
        raise ValueError("unknown category")
    if not all(isinstance(v, str) for v in (subject, message or "", email)):
        raise ValueError("fields must be text")
    if not message or not message.strip() or len(message) > 5000:
        raise ValueError("message is required (up to 5,000 characters)")
    if len(subject) > 200 or len(email) > 254 or (email and not EMAIL_RE.fullmatch(email)):
        raise ValueError("subject or reply email is invalid")
    return {"type": kind, "subject": subject, "message": message, "reply_email": email}


def send_feedback(body, user):
    """Relay feedback through the SDK. Feedback works whatever the telemetry choice and enables nothing.
    Raises ValueError (bad input) or FeedbackError. Messages and emails are never logged."""
    data = clean_feedback(body)
    if CLIENT is None:
        raise FeedbackError(503, "Feedback submission is unavailable. Please use email or GitHub.")
    now = time.monotonic()
    with LOCK:
        recent = [t for t in FEEDBACK_LOG.get(user, []) if now - t < FEEDBACK_WINDOW]
        if len(recent) >= FEEDBACK_LIMIT:
            raise FeedbackError(429, "Too many feedback submissions this hour. Please use email or try later.")
        FEEDBACK_LOG[user] = recent + [now]
    try:
        CLIENT.send_feedback(quollcall.Feedback(**data))
    except quollcall.DeliveryUncertainError:
        raise FeedbackError(502, "Delivery could not be confirmed. Your message may already have been received; check before sending it again.") from None
    except quollcall.BusyError:
        raise FeedbackError(429, "Several submissions are in progress. Try again in a moment.") from None
    except quollcall.QuollCallError as exc:
        log.debug("feedback failed: %s", type(exc).__name__)
        raise FeedbackError(502, "Feedback could not be sent. Please use email or GitHub.") from None
    count("feedback_sent_total")
