# Registreasy

A private Docker registry in one container. One port, two accounts: a **pull** account that can only read, and a **push** account that can also publish and delete. It comes with a small web page that lists your images.

Registreasy doesn't store images itself. It runs the upstream [CNCF Distribution](https://distribution.github.io/distribution/) registry (v3) behind [Nginx](https://nginx.org/), and adds account permissions, a web inventory, safe deletes and a health check.

> [!NOTE]
> Registreasy is pre-1.0. Configuration and endpoints may still change between releases, so read the release notes before you upgrade.

## Features

- **One container, one port, one data folder.** No database and no extra services.
- **Two accounts, one endpoint.** `pull` can read. `push` can read, publish and delete. Any write from `pull` gets HTTP 403.
- **Standard Docker workflow.** Works with `docker login`, `push`, `pull` and Compose. No custom auth protocol.
- **Web inventory.** Browse repositories, tags, digests, image sizes and build dates, then sign in as `push` to delete.
- **Safe deletes.** Every delete shows a preview first. It is refused if anything changed since that preview.
- **Safe by default.** Plain HTTP is accepted only from LAN/VPN addresses, sign-in is rate limited, sessions are server-side and the CSRF checks are strict.
- **Health endpoint.** `/healthz` checks that the registry responds and that storage is writable.

## Quick start

You need Docker with the Compose plugin.

```bash
git clone https://github.com/dellarb/registreasy.git
cd registreasy
cp .env.example .env
chmod 600 .env
# Edit .env and set PUSH_PASSWORD and PULL_PASSWORD to long random secrets,
# for example the output of: openssl rand -base64 32
docker compose up -d --build
```

The registry is now listening on `http://127.0.0.1:5000`. Check it:

```bash
curl http://127.0.0.1:5000/healthz
```

Images are stored in `./data`. Back that folder up.

### Use a prebuilt image instead

Each release is published to GitHub Container Registry for `linux/amd64` and `linux/arm64`. In `docker-compose.yml`, replace these two lines:

```yaml
    build: .
    image: registreasy:local
```

with:

```yaml
    image: ghcr.io/dellarb/registreasy:0.1
```

Then run `docker compose up -d`.

## Put HTTPS in front

Docker sends your password with every request, so other machines must reach the registry over HTTPS. Put any TLS-terminating reverse proxy in front of it (Caddy, Nginx Proxy Manager, Traefik, …) and point that proxy at the container:

```
registry.example.com  ->  http://registreasy:5000
```

The port is bound to `127.0.0.1` by default, so only that proxy can reach it.

- **Proxy on the same host:** attach the proxy container to the Compose network. The network name depends on your Compose project name, so check it with `docker network ls`.

  ```bash
  docker network connect registreasy_default <proxy-container-name>
  ```

- **Proxy on another host:** set `BIND_ADDRESS` in `.env` to this server's LAN IP, and use a firewall so only the proxy can connect.

If the registry is reachable from the internet, also read [Exposing it to the internet](#exposing-it-to-the-internet).

## Publish and pull images

Publish from a build machine with the `push` account:

```bash
docker login registry.example.com -u push
docker tag myapp:latest registry.example.com/myapp:1.0.0
docker push registry.example.com/myapp:1.0.0
```

Pull on deploy machines with the read-only `pull` account:

```bash
docker login registry.example.com -u pull
docker pull registry.example.com/myapp:1.0.0
```

Or use the image in Compose:

```yaml
services:
  app:
    image: registry.example.com/myapp:1.0.0
    restart: unless-stopped
```

To update, run `docker compose pull && docker compose up -d`.

Docker remembers one login per hostname, so a machine logged in as `pull` can't push. Log in as `push` on machines that publish. The `push` account can pull too.

`scripts/publish.sh` is a helper for publishing from the registry host itself. It builds a Dockerfile, labels the image with the source Git revision, and pushes it as the publisher. Usage is in the comment at the top of the script.

There are no anonymous pulls. Docker only sends credentials reliably when the `/v2/` probe asks for them, so a single endpoint that serves both accounts has to require a login.

## Web inventory

Open the root URL (for example `https://registry.example.com/`) and sign in with either account.

- The page lists each repository's tags grouped by manifest digest, with image size, build date and approximate last-update date. You can filter by repository or tag name.
- Signed in as `pull`, the page is read-only. Signed in as `push`, it also shows **Delete** buttons.
- Your password is sent once at sign-in and never stored by the page. The browser only keeps a session cookie that page scripts can't read.

What the columns mean:

- **Size** is the compressed size of the layers plus config for one platform. It is not the disk space the image uses on the server.
- **Build date** comes from the image's OCI/Docker metadata. Some images don't have one.
- **Updated** is the modification time of the tag's file on disk. It is only an approximation of when the tag was last pushed.

The inventory is cached for up to 20 seconds and lists up to 2,000 repositories and tags.

## Deleting images

Sign in as `push`. Each repository has a **Delete repository** button and each tag has a **Delete** button. Both show what will be removed, then ask you to confirm.

Deleting a tag deletes its manifest. Any other tag that points at the same digest is removed with it, and the preview lists those tags.

### Reclaim disk space

A delete only removes references. Disk space is freed when you run garbage collection. GC must not run while pushes can happen, so stop the registry first. Run these commands from the checkout folder:

```bash
docker compose stop
docker run --rm \
  -v "$PWD/registry.yml:/etc/distribution/config.yml:ro" \
  -v "$PWD/data:/data" \
  registry:3 garbage-collect --delete-untagged /etc/distribution/config.yml
docker compose start
```

Add `--dry-run` after `garbage-collect` to see what would be removed first.

If you delete a repository's last tag, the empty repository stays in the list. Use **Delete repository** to remove it.

## Configuration

Set these in `.env`:

| Variable | Default | Meaning |
| --- | --- | --- |
| `PUSH_PASSWORD` | **required** | Publisher password |
| `PUSH_USERNAME` | `push` | Publisher username |
| `PULL_PASSWORD` | **required** | Read-only password |
| `PULL_USERNAME` | `pull` | Read-only username |
| `BIND_ADDRESS` | `127.0.0.1` | Host address the port is published on |
| `PORT` | `5000` | Host port |
| `REQUIRE_HTTPS` | `0` | Set to `1` to refuse plain HTTP from every address |
| `SESSION_IDLE_SECONDS` | `1800` | Web sign-in ends after this much inactivity |
| `SESSION_MAX_SECONDS` | `43200` | Web sign-in ends after this long, whatever the activity |

The container won't start unless both passwords are set. Usernames may contain letters, numbers, `.`, `_` and `-`, and the two must be different (case is ignored).

## Security

The security of the registry rests on the two passwords, so use long random ones.

**Plain HTTP only works on your LAN.** Passwords and session cookies can be read in transit over plain HTTP. Plain HTTP is therefore accepted only from private addresses: 10/8, 172.16/12, 192.168/16, 100.64/10 (CGNAT and Tailscale-style VPNs), loopback, and IPv6 ULA/link-local. Other clients get HTTP 403 unless they come in over HTTPS. `/healthz` is always open.

**Trusted proxies.** A reverse proxy on a private address is trusted to report the real client address (`X-Forwarded-For`) and whether the client used HTTPS (`X-Forwarded-Proto`). These headers are ignored when they come from public addresses, so internet clients can't forge them.

### Exposing it to the internet

1. Put a TLS-terminating proxy in front and point it at `http://registreasy:5000`. The proxy must send `X-Forwarded-For` and `X-Forwarded-Proto`. Caddy, Nginx Proxy Manager and Traefik do this by default.
2. Set `REQUIRE_HTTPS=1`. This matters when Docker's userland proxy is in use (rootless Docker, some IPv6 or Docker Desktop setups). There, every client appears to come from Docker's private gateway address, so without this setting an internet client could use plain HTTP.
3. Keep `BIND_ADDRESS=127.0.0.1`, or firewall the port, so only the proxy can reach the container.
4. Watch the logs for `registreasy: authentication failed client=… user=…` lines. You can feed them to a tool such as fail2ban.

### What is enforced

- **Writes.** Nginx refuses any `/v2/` write (anything other than GET or HEAD) from a user other than the publisher, before checking the password. The publisher's password is still checked on every request.
- **Deletes.** Only the publisher can delete. The `pull` account gets HTTP 403 from `/api/delete` and never sees delete controls.
- **Sign-in throttling.** After 10 failed passwords in 15 minutes, a client must wait (HTTP 429 with `Retry-After`). Repeated failures from the internet also briefly lock that username for other internet clients, but never for LAN clients. Docker traffic on `/v2/` is not rate limited.
- **Rate limits.** The `/api/` routes allow 10 requests per second per client (bursts of 20) and 30 per second overall. Sign-in allows 10 attempts per minute per client.
- **Sessions.** Sessions live in memory, and only a hash of each session ID is stored. They end on sign-out, after the idle or maximum time, or when the container restarts. The cookie is `HttpOnly` and `SameSite=Strict`. Over HTTPS it is also `Secure` with a `__Host-` prefix.
- **CSRF.** Sign-in, sign-out and delete requests must carry an `X-Registreasy-Action` header. From a browser they must also send an `Origin` that matches this host.
- **Headers.** Every response sets a strict Content-Security-Policy, `X-Frame-Options: DENY` and `Referrer-Policy: no-referrer`. Responses over HTTPS also set HSTS. CORS is never allowed.
- **Backend isolation.** The internal registry listens only on loopback inside the container, and only Nginx can reach it.

Two things to keep in mind:

- Anyone with Docker admin access on the host can read the passwords by inspecting the container. Keep `.env` private and rotate the passwords if needed.
- `./data` holds the images and the registry's internal signing secret. Back it up and keep it private.

To report a vulnerability, see [SECURITY.md](SECURITY.md).

## HTTP API

| Route | What it does |
| --- | --- |
| `GET /` | Inventory page and sign-in form. The page is public but contains no data until you sign in. |
| `POST /api/session` | Sign in with `{"username": "…", "password": "…"}`. Sets the session cookie. |
| `GET /api/session` | Returns the current user, role and expiry times, or 401. |
| `DELETE /api/session` | Signs out and ends the session on the server. |
| `GET /api/inventory` | JSON list of repositories and tags. Needs a session or Basic auth. `can_delete` is true only for the publisher. |
| `POST /api/delete` | Deletes a tag or a whole repository. Publisher only. |
| `GET /healthz` | Health JSON, no auth needed. Returns 200 when healthy and 503 when degraded. |

Scripts can use HTTP Basic auth on `/api/inventory` and `/api/delete`. Send credentials in the `Authorization` header only. Credentials in the URL are refused with HTTP 400.

### Delete from a script

Deletes take two steps: preview, then confirm with the returned `plan_id`. Leave out `tag` to delete the whole repository.

```bash
# 1. Preview: shows the tags and manifests that would go, plus a plan_id
curl -u push:"$PUSH_PASSWORD" \
  -H 'Content-Type: application/json' -H 'X-Registreasy-Action: delete' \
  -d '{"repo":"myapp","tag":"1.0.0","preview":true}' \
  https://registry.example.com/api/delete

# 2. Delete: refused with HTTP 409 if anything changed since the preview
curl -u push:"$PUSH_PASSWORD" \
  -H 'Content-Type: application/json' -H 'X-Registreasy-Action: delete' \
  -d '{"repo":"myapp","tag":"1.0.0","plan_id":"<plan_id from step 1>"}' \
  https://registry.example.com/api/delete
```

## Releases

Publishing a GitHub release tagged `vMAJOR.MINOR.PATCH` runs the integration tests, then pushes multi-arch images to `ghcr.io/dellarb/registreasy`:

| Release | Image tags |
| --- | --- |
| `v0.1.0` | `0.1.0`, `0.1`, `latest` |
| `v1.2.3` | `1.2.3`, `1.2`, `1`, `latest` |
| `v0.2.0-rc.1` (pre-release) | `0.2.0-rc.1` |

The release workflow fails without publishing if the tag is in any other format.

## Development

The project is small:

| Path | What it is |
| --- | --- |
| `inventory.py` | Python service for sign-in, sessions, the inventory, deletes and health (standard library only) |
| `web/` | The inventory page (HTML, CSS, JS, no build step) |
| `nginx.conf`, `*-proxy.conf` | Routing, auth, rate limits and security headers |
| `registry.yml` | Distribution registry config |
| `entrypoint.sh` | Container startup: checks config, writes the password files, starts the processes |
| `tests/` | Unit tests, HTTP smoke tests and the test runner |

Run the tests:

```bash
bash tests/run-tests.sh                   # unit tests, no container needed
bash tests/run-tests.sh SessionStoreTest  # only tests whose id contains this text
```

The smoke tests check a running registry over HTTP, including both accounts' permissions. They are safe to run against a live registry.

```bash
export PUSH_PASSWORD=test-push PULL_PASSWORD=test-pull
docker compose up -d --build
SMOKE_ENDPOINT=http://127.0.0.1:5000 bash tests/run-tests.sh smoke
```

The runner prints a short summary and writes the full results to `tests/.test-runs/latest/`, including each failure with its `file:line` and the log of every test. Use `bash tests/run-tests.sh --last` to reprint the last summary, and `--full <test>` to print one test's log. If you change the runner itself, run `bash tests/harness/verify-runner.sh` first. See `tests/harness/README.md` for details.

CI runs the unit tests, builds the image, and tests real `docker login`, push, pull and delete for both accounts.

## Contributing

Bug reports and pull requests are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

Registreasy is licensed under the [GNU Affero General Public License v3.0](LICENSE).

If you run a modified version as a network service, the AGPL requires you to offer your users the source of your modified version. Running the unmodified image has no extra obligations.
