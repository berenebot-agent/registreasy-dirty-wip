# Web inventory, deleting and maintenance

## Web inventory

Open the root URL and sign in with either account. The page always requires a sign-in, even when `ANONYMOUS_PULL` lets Docker pull without one.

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

The inventory is cached for up to 20 seconds and lists up to 2,000 repositories and tags.

## Deleting images

Sign in as the push user. Repositories with tags have **Delete all tags**, and each tag has **Delete**. Both show what will be removed, then ask you to confirm.

Deleting a tag deletes its manifest. Any other tag pointing at the same digest is removed with it, and the preview lists those tags.

Pause pushes to the affected repository before opening the preview and resume after the delete completes. The server checks the plan again at confirmation, but a push can still change tags while the delete is running.

After the last tag is deleted, the tagless repository can still appear. Use **Delete repository** to remove its metadata, including untagged manifests. Nested repositories are preserved. An in-progress upload prevents deletion.

## Reclaim disk space

A confirmed delete queues garbage collection. The registry briefly stops accepting connections, finishes requests already underway, stops, collects unused data, and starts again. A push interrupted between requests can fail and need a retry, and pulls may also be interrupted. If collection fails it is retried; a pending collection survives container restarts. Untagged manifests are kept because multi-platform images can refer to them.

Events go to the container log (`docker compose logs registreasy`) and to syslog when `/dev/log` is available. To forward to host syslog, configure Docker's syslog logging driver for the service.

To collect manually, stop the registry first, from the folder holding your compose file:

```bash
docker compose stop
docker compose run --rm --no-deps --entrypoint registry registreasy \
  garbage-collect /etc/distribution/config.yml
docker compose start
```

Add `--dry-run` after `garbage-collect` to preview.

## Compose in this repository

The repository's `docker-compose.yml` builds locally; `BIND_ADDRESS` and `PORT` in `.env` choose the host address and port.
