<div align="center">

<img src="docs/assets/readme-banner-2.png" alt="Registreasy — self-hosted Docker image registry with push and pull users">

</div>

| | Account | Can do |
| --- | --- | --- |
| 🔑 | **Push user** | Read, publish and delete images |
| 👀 | **Pull user** | Read images only. Optional: skip it and allow unauthenticated pulls |

## Why Registreasy?

- **One container, one port, one data folder.** Back up `./data` and keep your deployment configuration and credentials with it.
- **Simple users that match how you work.** Push reads, publishes and deletes. Pull can only read.
- **See what you have.** A web page lists every repository and tag, and previews deletes before you confirm.
- **Safe by default.** Plain HTTP only from your LAN or VPN, rate-limited sign-in.

Built on the [CNCF Distribution](https://distribution.github.io/distribution/) registry behind Nginx. Works with plain `docker login`, `push`, `pull` and Compose.

## Quick start

`docker-compose.yml`:

```yaml
services:
  registreasy:
    image: ghcr.io/dellarb/registreasy:0.1.0-beta.3
    restart: unless-stopped
    ports:
      - "127.0.0.1:5000:5000"
    environment:
      PUSH_PASSWORD: "replace-with-a-long-random-push-password"
      PULL_PASSWORD: "replace-with-a-long-random-pull-password"   # omit for anonymous pulls
    volumes:
      - ./data:/data
```

Replace each example password with a different random secret. Generate them with `openssl rand -hex 32`.

```bash
docker compose up -d
curl http://localhost:5000/healthz
```

Open [the web inventory](http://localhost:5000) and sign in with the push password. The example pins a published prerelease. To try changes from this branch, use the source build below.

## Push and pull

```bash
docker pull alpine:3.22
docker tag alpine:3.22 localhost:5000/example/alpine:demo
docker login localhost:5000 -u push
docker push localhost:5000/example/alpine:demo
docker logout localhost:5000
docker image rm localhost:5000/example/alpine:demo

# Omit this login when PULL_PASSWORD is unset.
docker login localhost:5000 -u pull
docker pull localhost:5000/example/alpine:demo
```

Docker keeps one login per hostname. Sign back in as `push` before publishing again.

## Web Administration

Open the web inventory and sign in. The pull account provides a read-only view when configured. The push account can preview and confirm tagged-image deletes.

Pause pushes to the affected repository **before previewing**. Wait for any in-flight pushes to finish and resume only after the result appears. Confirmation checks tags and dependencies again. Aliases share one manifest, so use **Delete all tags** to remove them together. Retained manifests protect their dependencies. After a partial or unknown result, review a fresh preview before retrying.

Routine deletes leave the registry online. In **Settings**, the push user can run offline garbage collection on demand or enable a daily window. See [maintenance and recovery](docs/maintenance.md) for downtime, backups, and rollback. Use **Measure** in the registry-size card to refresh the on-disk total independently of the tag list.

<div align="center">

<img src="docs/assets/inventory.png" alt="The Registreasy web inventory, showing repositories, tags, sizes and build dates" width="900">

</div>

## Advanced

**HTTPS.** Keep plain HTTP on a trusted LAN or VPN. For public deployments, use the [isolated Caddy configuration](docs/https.md).

**Pull without a password.** Leave `PULL_PASSWORD` unset or empty. Anyone who reaches the port can pull every image. Writes and the web page still need a sign-in. Use it only on a LAN or VPN, or behind HTTPS with appropriate access controls.

**Configuration.**

| Variable | Default | Meaning |
| --- | --- | --- |
| `PUSH_PASSWORD` | required | Push user password |
| `PULL_PASSWORD` | unset (anonymous pulls) | Pull user password; set it to require authenticated pulls |
| `PUSH_USERNAME` / `PULL_USERNAME` | `push` / `pull` | Account names (must differ) |
| `REQUIRE_HTTPS` | `0` | Require HTTPS except for health checks |
| `TRUSTED_PROXY` | unset | IP address of the TLS proxy |
| `TZ` | `UTC` | Default IANA timezone for scheduled garbage collection; a timezone saved in Settings takes precedence |
| `GC_DRAIN_SECONDS` / `GC_TIMEOUT_SECONDS` | `30` / `900` | Seconds allowed for each drain wait and for collection, respectively |
| `SESSION_IDLE_SECONDS` / `SESSION_MAX_SECONDS` | `1800` / `43200` | Web sign-in limits |

**Build from source.** `git clone https://github.com/dellarb/registreasy.git`, set `PUSH_PASSWORD` in `.env` and optionally `PULL_PASSWORD` to require authenticated pulls, then `docker compose up -d --build`.

## Contributing and license

Pull requests welcome; see [CONTRIBUTING.md](CONTRIBUTING.md). Report vulnerabilities via [SECURITY.md](SECURITY.md). Licensed under the [AGPL-3.0](LICENSE); running the unmodified image has no extra obligations.
