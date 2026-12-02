# Telemetry and feedback

Registreasy can send **optional** technical statistics and lets signed-in users send feedback, using
[QuollCall](https://github.com/dellarb/quollcall) at `https://telemetry.hgolabs.com` (product `registreasy`).
It is pseudonymous installation telemetry, not anonymous: see Identity below.

## Consent

Off until a signed-in user (pull or push) chooses, from the banner or **Settings → Privacy & Telemetry**:

| Choice | Sends |
| --- | --- |
| Undecided (new install or upgrade) | Nothing. A banner asks. |
| Count my install (level 1) | Common fields only: no `metrics`, no `errors`. |
| Share usage metadata (level 2) | Common fields plus the metrics and errors below. |
| Don't share data / Disable | Nothing. |

Before consent there is no request to the collector, no identity, no proof of work and no metric provider run.
The saved choice lives in `/data/.registreasy-telemetry.json`. An unreadable or unknown value reads as undecided.
Withdrawal stops reporting immediately, even if saving the choice fails. `DO_NOT_TRACK=1` (or `true`) in the
server environment forces reporting off and hides the banner. Reporting also stays off if `/data` is not writable.
Raising the consent policy version (currently 1) re-asks.

## What is sent

Reports go out after consent, then every 24 hours (plus jitter) and on a version change. Common fields:
`consent_level`, `consent_version`, `session_id` (random per process), `environment` (`self-hosted`),
`deployment` (`docker`), `platform`, `uptime_seconds`, plus the envelope (`product`, `version`, public key,
timestamp, proof of work, signature). The collector sees the server IP in memory for abuse control and does not store it.

Level 2 adds installation-wide totals. Counters live in memory, start with the process and count whatever the
consent state; nothing is transmitted before consent. The Settings tab shows a live preview of both options.

| Field | Kind | Meaning |
| --- | --- | --- |
| `repositories_total` | gauge | Repositories in the registry. |
| `tags_total` | gauge | Tags across all repositories. |
| `registry_size_mib` | gauge | Last measured registry size in MiB (omitted if never measured). |
| `pull_auth_required` | gauge | Whether pulls require sign-in. |
| `gc_schedule_enabled` | gauge | Whether scheduled garbage collection is on. |
| `storage_writable` | gauge | Whether the data directory is writable. |
| `gc_last_run_succeeded` | gauge | Whether the last garbage collection run completed (omitted if none has run). |
| `storage_free_percent` | gauge | Free space on the data volume, as a percentage. |
| `inventory_loads_total` | counter | Inventory loads since the process started. |
| `sign_ins_total` | counter | Successful sign-ins since the process started. |
| `delete_previews_total` | counter | Delete previews since the process started. |
| `delete_requests_total` | counter | Confirmed delete requests since the process started. |
| `tags_deleted_total` | counter | Tags deleted since the process started. |
| `feedback_sent_total` | counter | Feedback submissions since the process started. |
| `registry_unavailable` | error | Requests that failed because the registry was unreachable. |
| `tags_unavailable` | error | Repositories whose tag list could not be read. |
| `inventory_limit_exceeded` | error | Inventory loads that hit the size limit. |
| `delete_refused` | error | Deletes the registry refused. |
| `delete_conflict` | error | Deletes rejected because the registry changed after the preview. |
| `storage_unwritable` | error | Health checks that found the data directory unwritable. |
| `sign_in_throttled` | error | Sign-in attempts that were rate limited. |

**Never collected:** repository, image and tag names, digests, usernames, passwords, IP addresses, hostnames,
URLs, file paths, raw error text.

## Identity

On the first permitted transmission the SDK creates an Ed25519 key under `/data/quollcall/registreasy/`
(mode 0600). Its public key identifies the installation. It is not derived from hardware. Keep it across
upgrades; delete the directory to reset it (data the collector already holds is not removed). The directory
needs a filesystem that supports hard links.

## Feedback

The **Feedback** header button offers email (`registreasy@hgolabs.com`), GitHub, and a form (category,
optional subject, message up to 5,000 characters, optional reply email). The server relays it; the browser never
contacts the collector. It works whether telemetry is on or off, does not enable telemetry and attaches no
statistics. Limit: 5 per user per hour. Messages and reply emails are never logged. If delivery cannot be
confirmed the form keeps your message and warns it may already have been received.

## Configuration

| Variable | Default | Purpose |
| --- | --- | --- |
| `DO_NOT_TRACK` | unset | `1`/`true` forces automatic reporting off |
| `REGISTREASY_TELEMETRY_DEPLOYMENT` | `docker` | Optional deployment label |
| `REGISTREASY_VERSION` (build arg) | `dev` | Version reported to the collector |

The SDK is vendored in `quollcall/` (see `quollcall/VENDORED.txt`). Telemetry is never on the request path: if the
collector is unreachable or the client cannot start, the registry runs normally.
