<div align="center">

<img src="docs/assets/logo.svg" alt="Registreasy logo" width="96">

# Registreasy

**A self-hosted Docker image registry. One container, one folder, two passwords.**

Registreasy keeps the images you build and serves them to the machines you deploy to. It's one container with one data folder: no database, no extra services, no third-party account.

One password can **push, update and delete** images. A second password can only **pull** them, so a compromised deploy server can't overwrite or delete anything you published.

[Quick start](#quick-start) · [Web inventory](#web-inventory) · [HTTPS](#put-https-in-front) · [Configuration](#configuration) · [Security](#security)

**Pre-1.0** · Open source · Self-hosted

[![License: AGPL-3.0](https://img.shields.io/badge/License-AGPL--3.0-blue.svg)](LICENSE)

<img src="docs/assets/inventory.png" alt="The Registreasy web inventory, showing repositories, tags, image sizes, build dates and digests" width="900">

</div>

## Why Registreasy?

- **One container, one port, one folder.** Images live in `./data`. Back that up and you've backed up everything.
- **Two passwords that match how you work.** `push` reads, publishes and deletes. `pull` can only read, and gets HTTP 403 on any write.
- **See what you have.** A web page lists every repository and tag with size, build date and digest, and previews a delete before you confirm.
- **Safe by default.** Plain HTTP is accepted only from your LAN or VPN, sign-in is rate limited, and sessions live on the server. See [Security](#security).

Under the hood it runs the upstream [CNCF Distribution](https://distribution.github.io/distribution/) registry (v3) behind [Nginx](https://nginx.org/), and adds the account permissions, inventory, safe deletes and health check. Everything works with plain `docker login`, `push`, `pull` and Compose.

## Quick start

Run Registreasy with **one Docker Compose file**. No repository checkout required.

**1. Create a folder and its compose file:**

```bash
mkdir registreasy && cd registreasy
```

```yaml
services:
  registreasy:
    image: ghcr.io/dellarb/registreasy:latest
    restart: unless-stopped
    ports:
      - "127.0.0.1:5000:5000"
    environment:
      PUSH_PASSWORD: "replace-with-a-long-random-push-password"
      PULL_PASSWORD: "replace-with-a-long-random-pull-password"
    volumes:
      - ./data:/data
```

Use `openssl rand -hex 32` for each password, and keep them in your password manager. The `push` password publishes and deletes; the `pull` password only reads. They must differ.

**2. Start it:**

```bash
docker compose up -d
```

Images are stored in `./data` next to the compose file. The registry is now at `http://localhost:5000`, and its web page is at the same address. Check that it's healthy:

```bash
curl http://localhost:5000/healthz
```

`:latest` tracks the newest stable release. To pin a version use `:0.1.0` (exact) or `:0.1` (newest `0.1.x` patch).

> [!NOTE]
> Docker treats `localhost` registries as secure, so `localhost:5000` works out of the box. For a LAN address over plain HTTP, list the registry in Docker's `insecure-registries` setting. Over [HTTPS](#put-https-in-front) you don't need that.

### Make it reachable from other machines

Change the port binding to publish on all interfaces:

```yaml
    ports:
      - "5000:5000"
```

Plain HTTP only works from private addresses (see [Security](#security)), so this stays closed to the internet.

### Behind your own HTTPS domain

Keep the port on loopback, set `REQUIRE_HTTPS=1`, and point a TLS-terminating proxy at `http://127.0.0.1:5000`:

```yaml
    environment:
      REQUIRE_HTTPS: "1"
```

### Pull without a password (optional)

Set `ANONYMOUS_PULL: "true"` to let anyone who can reach the port pull images with no credentials at all. You can then leave `PULL_PASSWORD` empty:

```yaml
    environment:
      PUSH_PASSWORD: "replace-with-a-long-random-push-password"
      ANONYMOUS_PULL: "true"
```

The publisher password still guards every write, and **the web page always requires a sign-in**. Turn this on only on a LAN or VPN: anyone who reaches the port can read every image you have.

### Build it yourself

```bash
git clone https://github.com/dellarb/registreasy.git
cd registreasy
cp .env.example .env && chmod 600 .env   # then set PUSH_PASSWORD and PULL_PASSWORD
docker compose up -d --build
```

The repository's `docker-compose.yml` builds locally instead of pulling an image; everything else is identical to the prebuilt option above.

## Publish and pull images

Publish from a build machine with the `push` account:

```bash
docker login registry.example.com -u push
docker tag myapp:latest registry.example.com/myapp:1.0.0
docker push registry.example.com/myapp:1.0.0
```

Pull on deploy machines with the read-only `pull` account, or with no account at all when `ANONYMOUS_PULL` is on:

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

Docker remembers one login per hostname, so a machine logged in as `pull` can't push. Log in as `push` on machines that publish. The `push` account can pull too.

`scripts/publish.sh` is a helper for publishing from the registry host itself. It builds a Dockerfile, labels the image with the source Git revision, and pushes it as the publisher. Usage is in the comment at the top of the script.

There are no anonymous pulls unless you set `ANONYMOUS_PULL=1`. Docker only sends credentials reliably when the `/v2/` probe asks for them, so a single endpoint that serves both accounts has to challenge. With anonymous pulls on, reads go through without a challenge and anyone who can reach the port can pull.

## Web inventory

Open the root URL (for example `https://registry.example.com/`) and sign in with either account. The web page always requires a sign-in, even when `ANONYMOUS_PULL` lets Docker pull without one.

<div align="center">
<img src="docs/assets/signin.png" alt="The Registreasy sign-in page" width="420">
</div>

- The page lists each repository's tags grouped by manifest digest, with image size, build date and approximate last-update date. You can filter by repository or tag name.
- Signed in as `pull`, the page is read-only. Signed in as `push`, it also shows **Delete** buttons.
- It follows your system's light or dark setting.
- Your password is sent once at sign-in and never stored by the page. The browser only keeps a session cookie that page scripts can't read.

<div align="center">
<img src="docs/assets/inventory-dark.png" alt="The Registreasy web inventory in dark mode" width="900">
</div>

What the columns mean:

- **Size** is the compressed size of the layers plus config for one platform. It is not the disk space the image uses on the server.
- **Platforms** lists the operating systems and architectures advertised by the image. The size and build date refer to the platform shown under Size.
- **Build date** comes from the image's OCI/Docker metadata. Some images don't have one.
- **Updated** is the modification time of the tag's file on disk. It is only an approximation of when the tag was last pushed.

The inventory is cached for up to 20 seconds and lists up to 2,000 repositories and tags.

## Deleting images

Sign in as `push`. Repositories with tags have a **Delete all tags** button, and each tag has a **Delete** button. Both show what will be removed, then ask you to confirm.

Deleting a tag deletes its manifest. Any other tag that points at the same digest is removed with it, and the preview lists those tags.

Pause pushes to the affected repository before opening the preview and resume them after the delete completes. The server checks the plan again at confirmation, but a push can still change tags while the plan is being checked or the delete is running.

After the last tag is deleted, the tagless repository can still appear in the inventory. Use **Delete repository** to remove its repository metadata, including any untagged manifests. Nested repositories are preserved. Pause pushes to the affected repository before previewing and until deletion completes; an in-progress upload prevents deletion.

### Reclaim disk space

A confirmed delete queues garbage collection. The registry briefly stops accepting connections, finishes requests already underway, stops, collects unused data, and starts again. A push interrupted between requests can fail and need to be retried. Pulls and other requests may also be interrupted while the registry is unavailable. If collection fails, it is retried; a pending collection survives container restarts. Untagged manifests are kept because multi-platform images can refer to them.

Collection events are written to the container log (`docker compose logs registreasy`) and to syslog when `/dev/log` is available in the container. To forward container logs to host syslog, configure Docker's syslog logging driver for the service.

To collect manually, stop the registry first. From the folder holding your compose file:

```bash
docker compose stop
docker compose run --rm --no-deps --entrypoint registry registreasy \
  garbage-collect /etc/distribution/config.yml
docker compose start
```

Add `--dry-run` after `garbage-collect` to see what would be removed first. This runs the registry bundled in the Registreasy image, with its own config and your `./data` folder, so nothing else is needed.

## Put HTTPS in front

Docker sends your password with every request, so other machines must reach the registry over HTTPS. Put any TLS-terminating reverse proxy in front of it (Caddy, Nginx Proxy Manager, Traefik, …) and point that proxy at the container:

```
registry.example.com  ->  http://registreasy:5000
```

The port is bound to `127.0.0.1` in the examples above, so only a proxy on the same host can reach it.

- **Proxy in Docker on the same host:** attach the proxy container to the registry's network and point it at `http://registreasy:5000`.

  ```bash
  docker network connect <network-name> <proxy-container-name>
  ```

  With Compose, the network is usually called `<project>_default`. Check with `docker network ls`.

- **Proxy on another host:** publish the port on this server's LAN IP (for example `-p 192.168.1.10:5000:5000`), and use a firewall so only the proxy can connect.

If the registry is reachable from the internet, also read [Exposing it to the internet](#exposing-it-to-the-internet).

## Configuration

Pass these as environment variables (`-e`, or `environment:` in Compose):

| Variable | Default | Meaning |
| --- | --- | --- |
| `PUSH_PASSWORD` | **required** | Publisher password |
| `PUSH_USERNAME` | `push` | Publisher username |
| `PULL_PASSWORD` | **required** | Read-only password; optional when `ANONYMOUS_PULL=1` |
| `PULL_USERNAME` | `pull` | Read-only username |
| `ANONYMOUS_PULL` | `0` | Set to `true` to let anyone reach the port pull without credentials |
| `REQUIRE_HTTPS` | `0` | Set to `1` to refuse plain HTTP from every address |
| `SESSION_IDLE_SECONDS` | `1800` | Web sign-in ends after this much inactivity |
| `SESSION_MAX_SECONDS` | `43200` | Web sign-in ends after this long, whatever the activity |

The container won't start unless `PUSH_PASSWORD` is set, and unless `PULL_PASSWORD` is set or `ANONYMOUS_PULL=1`. Usernames may contain letters, numbers, `.`, `_` and `-`, and the two must be different (case is ignored) when both accounts exist.

With the Compose file in this repository, `BIND_ADDRESS` and `PORT` in `.env` choose the host address and port the container is published on.

| Path in the container | What it holds |
| --- | --- |
| `/data` | All images and the registry's internal signing secret. Mount a volume or folder here, back it up and keep it private. |
| port `5000` | The registry, the web inventory and `/healthz` |

## Security

The security of the registry rests on the passwords, so use long random ones.

**Anonymous pulls are opt-in and visible.** With `ANONYMOUS_PULL=1` anyone who can reach the port reads every image without a password. Writes still need the publisher password, and the web page still needs a sign-in. Use it only on a LAN or VPN.

**Plain HTTP only works on your LAN.** Passwords and session cookies can be read in transit over plain HTTP. Plain HTTP is therefore accepted only from private addresses: 10/8, 172.16/12, 192.168/16, 100.64/10 (CGNAT and Tailscale-style VPNs), loopback, and IPv6 ULA/link-local. Other clients get HTTP 403 unless they come in over HTTPS. `/healthz` is always open.

**Trusted proxies.** A reverse proxy on a private address is trusted to report the real client address (`X-Forwarded-For`) and whether the client used HTTPS (`X-Forwarded-Proto`). These headers are ignored when they come from public addresses, so internet clients can't forge them.

### Exposing it to the internet

1. Put a TLS-terminating proxy in front and point it at `http://registreasy:5000`. The proxy must send `X-Forwarded-For` and `X-Forwarded-Proto`. Caddy, Nginx Proxy Manager and Traefik do this by default.
2. Set `REQUIRE_HTTPS=1`. This matters when Docker's userland proxy is in use (rootless Docker, some IPv6 or Docker Desktop setups). There, every client appears to come from Docker's private gateway address, so without this setting an internet client could use plain HTTP.
3. Keep the port bound to `127.0.0.1`, or firewall it, so only the proxy can reach the container.
4. Watch the logs for `registreasy: authentication failed client=… user=…` lines. You can feed them to a tool such as fail2ban.

### What is enforced

- **Writes.** Nginx refuses any `/v2/` write (anything other than GET or HEAD) unless the request authenticated as the publisher. The publisher's password is still checked on every request.
- **Deletes.** Only the publisher can delete. The `pull` account gets HTTP 403 from `/api/delete` and never sees delete controls.
- **Anonymous reads.** When `ANONYMOUS_PULL=1`, unauthenticated GET and HEAD on `/v2/` are passed through without a challenge. Nothing else changes: `/v2/` writes, the web page and every API route still require an account.
- **Sign-in throttling.** After 10 failed passwords in 15 minutes, a client must wait (HTTP 429 with `Retry-After`). Repeated failures from the internet also briefly lock that username for other internet clients, but never for LAN clients. Docker traffic on `/v2/` is not rate limited.
- **Rate limits.** The `/api/` routes allow 10 requests per second per client (bursts of 20) and 30 per second overall. Sign-in allows 10 attempts per minute per client.
- **Sessions.** Sessions live in memory, and only a hash of each session ID is stored. They end on sign-out, after the idle or maximum time, or when the container restarts. The cookie is `HttpOnly` and `SameSite=Strict`. Over HTTPS it is also `Secure` with a `__Host-` prefix.
- **CSRF.** Sign-in, sign-out and delete requests must carry an `X-Registreasy-Action` header. From a browser they must also send an `Origin` that matches this host.
- **Headers.** Every response from the web page and `/api/` sets a strict Content-Security-Policy, `X-Frame-Options: DENY` and `Referrer-Policy: no-referrer`. Responses over HTTPS also set HSTS. CORS is never allowed. `/v2/` is the registry's own API for Docker clients and does not carry these headers.
- **Backend isolation.** The internal registry listens only on loopback inside the container, and only Nginx can reach it.

Two things to keep in mind:

- Anyone with Docker admin access on the host can read the passwords by inspecting the container. Keep your passwords private and rotate them if needed.
- `/data` holds the images and the registry's internal signing secret. Back it up and keep it private.

To report a vulnerability, see [SECURITY.md](SECURITY.md).

## HTTP API

| Route | What it does |
| --- | --- |
| `GET /` | Inventory page and sign-in form. The page is public but contains no data until you sign in. |
| `POST /api/session` | Sign in with `{"username": "…", "password": "…"}`. Sets the session cookie. Needs the `X-Registreasy-Action: signin` header and an `Origin` matching the host, as in the example below. |
| `GET /api/session` | Returns the current user, role and expiry times, or 401. |
| `DELETE /api/session` | Signs out and ends the session on the server. |
| `GET /api/inventory` | JSON list of repositories and tags. Needs a session or Basic auth. `can_delete` is true only for the publisher. |
| `POST /api/delete` | Previews or deletes tagged manifests. Publisher only. |
| `GET /healthz` | Health JSON, no auth needed. Returns 200 when healthy and 503 when degraded. |

For example, to sign in from a script:

```bash
curl -c cookies.txt -H 'Origin: http://127.0.0.1:5000' -H 'X-Registreasy-Action: signin' \
  -H 'Content-Type: application/json' \
  -d '{"username":"push","password":"..."}' http://127.0.0.1:5000/api/session
```

Scripts can use HTTP Basic auth on `/api/inventory` and `/api/delete`. Send credentials in the `Authorization` header only. Credentials in the query string (such as `?password=`) are refused with HTTP 400. A `user:pass@host` URL is turned into an `Authorization` header by curl and browsers, so the server cannot tell it apart.

### Delete from a script

Preview first, then confirm with the returned `plan_id`. A missing or malformed ID returns HTTP 400. A mismatch with the recomputed plan returns HTTP 409. Leave out `tag` to delete all tagged manifests in the repository, or its metadata if it has no tags. Pause pushes as described under [Deleting images](#deleting-images).

```bash
# 1. Preview: shows the tags and manifests that would go, plus a plan_id
curl -u push:"$PUSH_PASSWORD" \
  -H 'Content-Type: application/json' -H 'X-Registreasy-Action: delete' \
  -d '{"repo":"myapp","tag":"1.0.0","preview":true}' \
  https://registry.example.com/api/delete

# 2. Confirm the delete with the plan_id from the preview
curl -u push:"$PUSH_PASSWORD" \
  -H 'Content-Type: application/json' -H 'X-Registreasy-Action: delete' \
  -d '{"repo":"myapp","tag":"1.0.0","plan_id":"<plan_id from step 1>"}' \
  https://registry.example.com/api/delete
```

## Releases

Registreasy is pre-1.0, so configuration and endpoints may still change between releases. Read the release notes before you upgrade, and pin a version tag in production.

Publishing a GitHub release tagged `vMAJOR.MINOR.PATCH` runs the integration tests, then pushes multi-arch images to `ghcr.io/dellarb/registreasy`:

| Release | Image tags |
| --- | --- |
| `v0.1.0` | `0.1.0`, `0.1`, `latest` |
| `v1.2.3` | `1.2.3`, `1.2`, `1`, `latest` |
| `v0.2.0-rc.1` (pre-release) | `0.2.0-rc.1` |
| `v0.1.0-beta.2` (pre-release) | `0.1.0-beta.2` |

A pre-release gets only its full version as an image tag, so it never moves `latest`
or the `major.minor` tag. Install one by pinning its image in your compose file:

```yaml
services:
  registreasy:
    image: ghcr.io/dellarb/registreasy:0.1.0-beta.2
```

The release workflow fails without publishing if the tag is in any other format.

To update, `docker compose pull` and then `docker compose up -d`. Your images stay in `./data`.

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
# Export the same passwords set for the registry under test.
export PUSH_PASSWORD PULL_PASSWORD
docker compose up -d --build
SMOKE_ENDPOINT=http://127.0.0.1:5000 bash tests/run-tests.sh smoke
```

Against a registry running with `ANONYMOUS_PULL=1`, set `ANONYMOUS_PULL=1` for the tests too and leave `PULL_PASSWORD` unset. The suite then checks that anonymous reads succeed while writes and the inventory still need an account, and skips the checks that only apply to a pull account.

The runner prints a short summary and writes the full results to `tests/.test-runs/latest/`, including each failure with its `file:line` and the log of every test. Use `bash tests/run-tests.sh --last` to reprint the last summary, and `--full <test>` to print one test's log. If you change the runner itself, run `bash tests/harness/verify-runner.sh` first. See `tests/harness/README.md` for details.

CI runs the unit tests, builds the image, and tests real `docker login`, push, pull and delete for both accounts.

## Contributing

Bug reports and pull requests are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

Registreasy is licensed under the [GNU Affero General Public License v3.0](LICENSE).

If you run a modified version as a network service, the AGPL requires you to offer your users the source of your modified version. Running the unmodified image has no extra obligations.
