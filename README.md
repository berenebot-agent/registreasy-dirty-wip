<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/readme-banner-dark.png">
  <img src="docs/assets/readme-banner.png" alt="Registreasy — Push it. Stack it. Pull it.">
</picture>

# Registreasy

**A self-hosted Docker image registry. One container, two simple accounts.**

[![License: AGPL-3.0](https://img.shields.io/badge/License-AGPL--3.0-blue.svg)](LICENSE)

</div>

| | Account | Can do |
| --- | --- | --- |
| 🔑 | **Push user** | Read, publish and delete images |
| 👀 | **Pull user** | Read images only. Optional: skip it and allow unauthenticated pulls |

<div align="center">

<img src="docs/assets/inventory.png" alt="The Registreasy web inventory, showing repositories, tags, sizes and build dates" width="900">

</div>

## Why Registreasy?

- **One container, one port, one folder.** Everything lives in `./data`. Back it up and you're done.
- **Simple users that match how you work.** Push reads, publishes and deletes. Pull can only read.
- **See what you have.** A web page lists every repository and tag, and previews deletes before you confirm.
- **Safe by default.** Plain HTTP only from your LAN or VPN, rate-limited sign-in.

Built on the [CNCF Distribution](https://distribution.github.io/distribution/) registry behind Nginx. Works with plain `docker login`, `push`, `pull` and Compose.

## Quick start

`docker-compose.yml`:

```yaml
services:
  registreasy:
    image: ghcr.io/dellarb/registreasy:latest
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

Open `http://localhost:5000` for the web page. Pin a version such as `:0.1.0` instead of `:latest` for production.

## Push and pull

```bash
# Build machine: push user
docker login registry.example.com -u push
docker tag myapp registry.example.com/myapp:1.0.0
docker push registry.example.com/myapp:1.0.0

# Deploy machine: pull user (omit docker login when PULL_PASSWORD is unset)
docker login registry.example.com -u pull
docker pull registry.example.com/myapp:1.0.0
```

Docker keeps one login per hostname, so log in as `push` on machines that publish.

## Web page and deleting

Sign in with either account. Pull sees a read-only list of repositories and tags with size, build date and digest. Push also gets **Delete** buttons that show what will go before you confirm. Deletes leave the registry online. The push user can schedule offline garbage collection or run it manually from **Garbage collection settings**. Pause pushes to a repository while you delete from it. Details: [docs/maintenance.md](docs/maintenance.md).

## Advanced

**HTTPS.** Follow the [Caddy deployment](docs/security.md#deploy-behind-caddy) to terminate TLS on the same host and keep the registry backend isolated.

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
| `SESSION_IDLE_SECONDS` / `SESSION_MAX_SECONDS` | `1800` / `43200` | Web sign-in limits |

`/data` holds images, maintenance settings and the registry's signing secret; keep it private and backed up.

**Update.** `docker compose pull && docker compose up -d`. Registreasy is pre-1.0, so read the release notes first.

**Build from source.** `git clone https://github.com/dellarb/registreasy.git`, set `PUSH_PASSWORD` in `.env` and optionally `PULL_PASSWORD` to require authenticated pulls, then `docker compose up -d --build`.

**More:** [Security](docs/security.md) · [HTTP API and scripted deletes](docs/api.md) · [Garbage collection and logs](docs/maintenance.md) · [Releases and image tags](docs/releases.md) · [Development and tests](CONTRIBUTING.md)

## Contributing and license

Pull requests welcome; see [CONTRIBUTING.md](CONTRIBUTING.md). Report vulnerabilities via [SECURITY.md](SECURITY.md). Licensed under the [AGPL-3.0](LICENSE); running the unmodified image has no extra obligations.
