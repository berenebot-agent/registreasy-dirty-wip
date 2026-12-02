# Web inventory, deleting and maintenance

## Web inventory

Open the root URL and sign in with either account. The page always requires a sign-in, even when no `PULL_PASSWORD` lets Docker pull without one.

<img src="assets/signin.png" alt="The Registreasy sign-in page" width="420">

- Tags are grouped by manifest digest, with image size, build date and approximate last-update date. Filter by repository or tag name.
- Signed in as the pull user, the page is read-only. As the push user, it also shows **Delete** buttons.
- It follows your system's light or dark setting.
- Your password is sent once at sign-in and never stored by the page. The browser keeps only a session cookie that page scripts can't read.

<img src="assets/inventory-dark.png" alt="The inventory in dark mode" width="900">

Columns:

- **Size** is the compressed size of the layers plus config for one platform. It is not the disk space used on the server.
- **Platforms** lists the operating systems and architectures advertised by the image. Size and build date refer to the platform shown under Size.
- **Build date** comes from the image's OCI/Docker metadata. Some images don't have one.
- **Updated** is the modification time of the tag's file on disk, only an approximation of the last push.

The inventory is cached for up to 20 seconds. It explains when the registry exceeds its limit of 2,000 repositories or 2,000 tags. Docker access continues to work.

## Deleting images

Sign in as the push user. Repositories with tags have **Delete all tags**, and each tag has **Delete**. Both show what will be removed, then ask you to confirm.

A single-tag delete is refused if other tags point at the same digest. **Delete all tags** includes those aliases in the preview. Retained manifests, including untagged indexes, protect the manifests they reference. The service inspects up to 2,000 manifest revisions in a repository before deleting.

Pause pushes to the affected repository before previewing and resume after the delete finishes. Confirmation checks the current tags and dependencies again. The result lists which digests were deleted, refused, unknown, or unattempted. Review a fresh preview after a partial or unknown outcome. Empty repository entries can remain visible after the last tag is deleted.

## Reclaim disk space

Normal deletes leave the registry online. As the push user, open **Settings** to change or disable the daily garbage collection window and select its time zone. It defaults to **03:00** in the `TZ` environment variable (UTC by default), and runs when cleanup is pending. A time zone saved in Settings takes precedence over `TZ` and persists across restarts. A missed window waits until the next day. A repeated clock time runs at most once per day.

**Run now** starts an offline collection even when the schedule is disabled. During collection, registry access is briefly unavailable and pushes or pulls may need to be retried. Collection retains untagged manifests. After a failure the registry comes back online and pending work can run at the next window or on demand. The panel records the last result across restarts.

Events go to the container log (`docker compose logs registreasy`) and to syslog when `/dev/log` is available. To forward to host syslog, configure Docker's syslog logging driver for the service.

For offline CLI maintenance, first stop the registry from the directory holding the Compose file.

```bash
docker compose stop
docker compose run --rm --no-deps --entrypoint registry registreasy \
  garbage-collect /etc/distribution/config.yml
docker compose start
```

Add `--dry-run` after `garbage-collect` to preview.

## Cold backup and restore

Stop the registry with `docker compose stop` and back up the entire mounted `./data` directory, including hidden files. Store the Compose configuration and credentials securely as well. Start the source again when the copy finishes.

To restore, keep the target stopped and extract the backup into an empty `./data` directory, preserving permissions. Start the same pinned image with the saved configuration and verify health and pulls by digest. Test this on a separate instance before relying on a backup.

## Compose in this repository

The repository's `docker-compose.yml` builds locally; `BIND_ADDRESS` and `PORT` in `.env` choose the host address and port.
