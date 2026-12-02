"""Telemetry consent and feedback state. The QuollCall SDK is not wired in yet:
consent is stored and previewed, but nothing is sent and feedback is unavailable."""
import json
import os
import pathlib
import re
import tempfile
import threading

DATA = pathlib.Path("/data")
STATE = ".registreasy-telemetry.json"
POLICY_VERSION = 1
LOCK = threading.Lock()
SDK_READY = False  # flips to True when the SDK client replaces the stubs below
FEEDBACK_TYPES = ("general", "feature_request", "bug")
EMAIL_RE = re.compile(r"[^@\s]{1,64}@[^@\s]{1,189}")

# (name, kind, description). The UI renders this table and the previews.
CATALOG = [
    ("repositories_total", "gauge", "Repositories in the registry."),
    ("tags_total", "gauge", "Tags across all repositories."),
    ("registry_size_mib", "gauge", "Last measured registry size in MiB (omitted if never measured)."),
    ("pull_auth_required", "gauge", "Whether pulls require sign-in."),
    ("gc_schedule_enabled", "gauge", "Whether scheduled garbage collection is on."),
    ("storage_writable", "gauge", "Whether the data directory is writable."),
    ("storage_free_percent", "gauge", "Free space on the data volume, as a percentage."),
    ("inventory_loads_total", "counter", "Inventory loads since the process started."),
    ("sign_ins_total", "counter", "Successful sign-ins since the process started."),
    ("delete_previews_total", "counter", "Delete previews since the process started."),
    ("delete_requests_total", "counter", "Confirmed delete requests since the process started."),
    ("tags_deleted_total", "counter", "Tags deleted since the process started."),
    ("gc_runs_total", "counter", "Garbage collection runs since the process started."),
    ("feedback_sent_total", "counter", "Feedback submissions since the process started."),
    ("registry_unavailable", "error", "Requests that failed because the registry was unreachable."),
    ("tags_unavailable", "error", "Repositories whose tag list could not be read."),
    ("inventory_limit_exceeded", "error", "Inventory loads that hit the size limit."),
    ("delete_refused", "error", "Deletes the registry refused."),
    ("delete_conflict", "error", "Deletes rejected because the registry changed after the preview."),
    ("gc_failed", "error", "Garbage collection runs that failed."),
    ("gc_timeout", "error", "Garbage collection runs that timed out."),
    ("storage_unwritable", "error", "Health checks that found the data directory unwritable."),
    ("sign_in_throttled", "error", "Sign-in attempts that were rate limited."),
]
SAMPLE = {"repositories_total": 12, "tags_total": 58, "registry_size_mib": 2048, "pull_auth_required": True,
          "gc_schedule_enabled": True, "storage_writable": True, "storage_free_percent": 63}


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


def preview(level):
    data = {"consent_level": level, "consent_version": POLICY_VERSION, "session_id": "0" * 32,
            "environment": "self-hosted", "deployment": "docker", "platform": "linux/amd64", "uptime_seconds": 0}
    if level == 2:
        data["metrics"] = dict(SAMPLE)
        data["errors"] = {}
    return data


def view():
    level = read_level()
    return {
        "level": level,  # null undecided, 0 declined, 1 install count, 2 usage metadata
        "policy_version": POLICY_VERSION,
        "do_not_track": do_not_track(),
        "reporting": bool(SDK_READY and level in (1, 2) and not do_not_track()),
        "feedback_available": SDK_READY,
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
        with tempfile.NamedTemporaryFile(mode="w", dir=DATA, delete=False) as stream:
            path = pathlib.Path(stream.name)
            try:
                json.dump({"level": level, "policy_version": POLICY_VERSION}, stream)
                stream.flush()
                os.fsync(stream.fileno())
                path.replace(DATA / STATE)
            finally:
                path.unlink(missing_ok=True)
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


def send_feedback(body):
    clean_feedback(body)
    raise RuntimeError("feedback unavailable until the QuollCall SDK is wired in")
