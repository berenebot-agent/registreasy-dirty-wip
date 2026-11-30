<div align="center">

<img src="docs/assets/logo.svg" alt="Registreasy logo" width="96">

# Registreasy

**A private Docker registry in a single container. One port, two passwords, nothing else to run.**

Registreasy gives you your own place to keep container images: build on one machine, push, and pull on any server you deploy to. It's one container with one data folder, no database and no extra services.

Give your build machine a **push** password and your servers a read-only **pull** password. Browse everything in a clean web page, and delete old images safely when you're done with them.

[Quick start](#quick-start) · [Web inventory](#web-inventory) · [HTTPS](#put-https-in-front) · [Configuration](#configuration) · [Security](#security)

**Pre-1.0** · Open source · Self-hosted

[![License: AGPL-3.0](https://img.shields.io/badge/License-AGPL--3.0-blue.svg)](LICENSE)

<img src="docs/assets/inventory.png" alt="The Registreasy web inventory, showing repositories, tags, image sizes, build dates and digests" width="900">

</div>

## What is Registreasy?

Docker images have to live somewhere. Docker Hub works, but it rate limits pulls, and your private images sit on someone else's servers. Running the official registry yourself fixes that, but you then have to work out passwords, permissions, a way to see what's in it, and how to clean it up.

Registreasy packages all of that into one container. Under the hood it runs the upstream [CNCF Distribution](https://distribution.github.io/distribution/) registry (v3) behind [Nginx](https://nginx.org/), and adds the parts you'd otherwise build yourself: account permissions, a web inventory, safe deletes and a health check.

It works with plain `docker login`, `docker push`, `docker pull` and Compose. There is nothing special to install on your machines.

## Why Registreasy?

### 1. One container, one port, one folder

Start it with a single `docker run`. Images are stored in one folder you mount at `/data`. Back that up and you've backed up everything.

### 2. Two accounts that match how you really work

- **`push`** can read, publish and delete. Use it on your build machine or in CI.
- **`pull`** can only read. Use it on every server that deploys your images.

If a deploy server is ever compromised, the password on it can't overwrite or delete your images. Any write attempt from `pull` gets HTTP 403.

### 3. See what you have

Open the registry's address in a browser to see every repository and tag, with image sizes, build dates and digests. Filter by name, and see at a glance whether the registry is healthy.

### 4. Preview image deletes

The inventory shows which tags and manifests a delete would affect before you confirm. Free the disk space afterwards with garbage collection.

### 5. Safe by default

Plain HTTP is accepted only from your LAN or VPN, sign-in attempts are rate limited, web sessions are kept on the server and CSRF checks are strict. See [Security](#security).

## Quick start

You need Docker. Generate two distinct passwords (for example, run `openssl rand -base64 24` twice), save them in your password manager, and set `PUSH_PASSWORD` and `PULL_PASSWORD` in your shell. The startup check rejects the published example passwords from older versions.

```bash
docker run -d --name registreasy --restart unless-stopped \
  -p 127.0.0.1:5000:5000 \
  -e PUSH_PASSWORD="${PUSH_PASSWORD:?Set the publisher password}" \
  -e PULL_PASSWORD="${PULL_PASSWORD:?Set the read-only password}" \
  -v registreasy-data:/data \
  ghcr.io/dellarb/registreasy:latest
```

That's the whole install. Check that it's up:

```bash
curl http://127.0.0.1:5000/healthz
```

The registry is now at `http://127.0.0.1:5000`, with images in the Docker volume `registreasy-data`. To keep them in a normal folder instead, use `-v "$PWD/data:/data"`.

### Make it reachable from other machines on your LAN

Publish the port on all interfaces. Plain HTTP only works from private addresses (see [Security](#security)), so this stays closed to the internet:

```bash
docker run -d --name registreasy --restart unless-stopped \
  -p 5000:5000 \
  -e PUSH_PASSWORD="${PUSH_PASSWORD:?Set the publisher password}" \
  -e PULL_PASSWORD="${PULL_PASSWORD:?Set the read-only password}" \
  -v registreasy-data:/data \
  ghcr.io/dellarb/registreasy:latest
```

> [!NOTE]
> Docker treats `localhost` registries as secure, so `localhost:5000` works out of the box. A LAN address over plain HTTP needs the registry listed in Docker's `insecure-registries` setting. Over [HTTPS](#put-https-in-front) you don't need that.

### Behind your own HTTPS domain

If a reverse proxy already terminates TLS on the same machine, keep the port on loopback, set `REQUIRE_HTTPS=1`, and point the proxy at `http://127.0.0.1:5000`:

```bash
docker run -d --name registreasy --restart unless-stopped \
  -p 127.0.0.1:5000:5000 \
  -e PUSH_PASSWORD="${PUSH_PASSWORD:?Set the publisher password}" \
  -e PULL_PASSWORD="${PULL_PASSWORD:?Set the read-only password}" \
  -e REQUIRE_HTTPS=1 \
  -v /srv/registreasy:/data \
  ghcr.io/dellarb/registreasy:latest
```

### Docker Compose

Set `PUSH_PASSWORD` and `PULL_PASSWORD` in your shell environment or in a private `.env` file beside the Compose file.

```yaml
services:
  registreasy:
    image: ghcr.io/dellarb/registreasy:latest
    restart: unless-stopped
    ports:
      - "127.0.0.1:5000:5000"
    environment:
      PUSH_PASSWORD: "${PUSH_PASSWORD:?Set the publisher password}"
      PULL_PASSWORD: "${PULL_PASSWORD:?Set the read-only password}"
    volumes:
      - ./data:/data
```

Images are published for `linux/amd64` and `linux/arm64`. Prefer a pinned version over `latest` in production, for example `ghcr.io/dellarb/registreasy:0.1`.

### Build it yourself

```bash
git clone https://github.com/dellarb/registreasy.git
cd registreasy
cp .env.example .env && chmod 600 .env   # then set PUSH_PASSWORD and PULL_PASSWORD
docker compose up -d --build
```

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

Docker remembers one login per hostname, so a machine logged in as `pull` can't push. Log in as `push` on machines that publish. The `push` account can pull too.

`scripts/publish.sh` is a helper for publishing from the registry host itself. It builds a Dockerfile, labels the image with the source Git revision, and pushes it as the publisher. Usage is in the comment at the top of the script.

There are no anonymous pulls. Docker only sends credentials reliably when the `/v2/` probe asks for them, so a single endpoint that serves both accounts has to require a login.

## Web inventory

Open the root URL (for example `https://registry.example.com/`) and sign in with either account.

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
- **Build date** comes from the image's OCI/Docker metadata. Some images don't have one.
- **Updated** is the modification time of the tag's file on disk. It is only an approximation of when the tag was last pushed.

The inventory is cached for up to 20 seconds and lists up to 2,000 repositories and tags.

## Deleting images

Sign in as `push`. Repositories with tags have a **Delete all tags** button, and each tag has a **Delete** button. Both show what will be removed, then ask you to confirm.

Deleting a tag deletes its manifest. Any other tag that points at the same digest is removed with it, and the preview lists those tags.

Pause pushes to the affected repository before opening the preview and resume them after the delete completes. The server checks the plan again at confirmation, but a push can still change tags while the plan is being checked or the delete is running.

After the last tag is deleted, the tagless repository can still appear in the inventory. Its storage directory is left in place.

### Reclaim disk space

A delete only removes references. Disk space is freed when you run garbage collection. GC must not run while pushes can happen, so stop the registry first. With the Docker volume from the quick start:

```bash
docker stop registreasy
docker run --rm \
  -v registreasy-data:/data \
  -v "$PWD/registry.yml:/etc/distribution/config.yml:ro" \
  registry:3 garbage-collect --delete-untagged /etc/distribution/config.yml
docker start registreasy
```

Run this from a checkout of this repository, which provides `registry.yml`. If you mounted a folder instead of a volume, replace `registreasy-data` with that path. Add `--dry-run` after `garbage-collect` to see what would be removed first.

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
| `PULL_PASSWORD` | **required** | Read-only password |
| `PULL_USERNAME` | `pull` | Read-only username |
| `REQUIRE_HTTPS` | `0` | Set to `1` to refuse plain HTTP from every address |
| `SESSION_IDLE_SECONDS` | `1800` | Web sign-in ends after this much inactivity |
| `SESSION_MAX_SECONDS` | `43200` | Web sign-in ends after this long, whatever the activity |

The container won't start unless both passwords are set. Usernames may contain letters, numbers, `.`, `_` and `-`, and the two must be different (case is ignored).

With the Compose file in this repository, `BIND_ADDRESS` and `PORT` in `.env` choose the host address and port the container is published on.

| Path in the container | What it holds |
| --- | --- |
| `/data` | All images and the registry's internal signing secret. Mount a volume or folder here, back it up and keep it private. |
| port `5000` | The registry, the web inventory and `/healthz` |

## Security

The security of the registry rests on the two passwords, so use long random ones.

**Plain HTTP only works on your LAN.** Passwords and session cookies can be read in transit over plain HTTP. Plain HTTP is therefore accepted only from private addresses: 10/8, 172.16/12, 192.168/16, 100.64/10 (CGNAT and Tailscale-style VPNs), loopback, and IPv6 ULA/link-local. Other clients get HTTP 403 unless they come in over HTTPS. `/healthz` is always open.

**Trusted proxies.** A reverse proxy on a private address is trusted to report the real client address (`X-Forwarded-For`) and whether the client used HTTPS (`X-Forwarded-Proto`). These headers are ignored when they come from public addresses, so internet clients can't forge them.

### Exposing it to the internet

1. Put a TLS-terminating proxy in front and point it at `http://registreasy:5000`. The proxy must send `X-Forwarded-For` and `X-Forwarded-Proto`. Caddy, Nginx Proxy Manager and Traefik do this by default.
2. Set `REQUIRE_HTTPS=1`. This matters when Docker's userland proxy is in use (rootless Docker, some IPv6 or Docker Desktop setups). There, every client appears to come from Docker's private gateway address, so without this setting an internet client could use plain HTTP.
3. Keep the port bound to `127.0.0.1`, or firewall it, so only the proxy can reach the container.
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

- Anyone with Docker admin access on the host can read the passwords by inspecting the container. Keep your passwords private and rotate them if needed.
- `/data` holds the images and the registry's internal signing secret. Back it up and keep it private.

To report a vulnerability, see [SECURITY.md](SECURITY.md).

## HTTP API

| Route | What it does |
| --- | --- |
| `GET /` | Inventory page and sign-in form. The page is public but contains no data until you sign in. |
| `POST /api/session` | Sign in with `{"username": "…", "password": "…"}`. Sets the session cookie. |
| `GET /api/session` | Returns the current user, role and expiry times, or 401. |
| `DELETE /api/session` | Signs out and ends the session on the server. |
| `GET /api/inventory` | JSON list of repositories and tags. Needs a session or Basic auth. `can_delete` is true only for the publisher. |
| `POST /api/delete` | Previews or deletes tagged manifests. Publisher only. |
| `GET /healthz` | Health JSON, no auth needed. Returns 200 when healthy and 503 when degraded. |

Scripts can use HTTP Basic auth on `/api/inventory` and `/api/delete`. Send credentials in the `Authorization` header only. Credentials in the URL are refused with HTTP 400.

### Delete from a script

Preview first, then confirm with the returned `plan_id`. A missing or malformed ID returns HTTP 400. A mismatch with the recomputed plan returns HTTP 409. Leave out `tag` to delete all tagged manifests in the repository. Pause pushes as described under [Deleting images](#deleting-images).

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

The release workflow fails without publishing if the tag is in any other format.

To update: `docker pull ghcr.io/dellarb/registreasy:latest`, then remove and re-run the container with the same command. Your images stay in `/data`.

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

The runner prints a short summary and writes the full results to `tests/.test-runs/latest/`, including each failure with its `file:line` and the log of every test. Use `bash tests/run-tests.sh --last` to reprint the last summary, and `--full <test>` to print one test's log. If you change the runner itself, run `bash tests/harness/verify-runner.sh` first. See `tests/harness/README.md` for details.

CI runs the unit tests, builds the image, and tests real `docker login`, push, pull and delete for both accounts.

## Contributing

Bug reports and pull requests are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

Registreasy is licensed under the [GNU Affero General Public License v3.0](LICENSE).

If you run a modified version as a network service, the AGPL requires you to offer your users the source of your modified version. Running the unmodified image has no extra obligations.
