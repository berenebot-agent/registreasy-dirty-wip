# Third-party software

Registreasy is built on open-source software. Our own code is licensed under
[AGPL-3.0](LICENSE). The components below retain their respective upstream
licences and copyright notices.

| Component | Licence | Source |
| --- | --- | --- |
| CNCF Distribution v3 (registry engine) | Apache-2.0 | [Distribution](https://github.com/distribution/distribution), [official container build](https://github.com/distribution/distribution-library-image) |
| Nginx (reverse proxy) | BSD-2-Clause | [Nginx](https://github.com/nginx/nginx), [official container build](https://github.com/nginx/docker-nginx) |
| Go runtime and standard library (in the registry binary) | BSD-3-Clause, with additional third-party notices | [Go](https://github.com/golang/go) |
| QuollCall Python SDK | MIT | [QuollCall](https://github.com/dellarb/quollcall), [vendored licence](quollcall/LICENSE), [revision](quollcall/VENDORED.txt) |
| Python | PSF-2.0 and accompanying notices | [CPython](https://github.com/python/cpython) |
| cryptography | Apache-2.0 OR BSD-3-Clause | [cryptography](https://github.com/pyca/cryptography) |
| Alpine Linux and other installed packages (including BusyBox, Bash, Tini, Apache HTTP Server utilities, CA certificates and tzdata) | Various, including GPL, LGPL, MIT, BSD, Apache-2.0 and public-domain material | [Alpine packages and build recipes](https://gitlab.alpinelinux.org/alpine/aports), [Alpine source mirrors](https://distfiles.alpinelinux.org/distfiles/) |

The registry engine is the unmodified executable from the official
`registry:3` image. Registreasy uses the official Nginx Alpine image and
adds its own configuration, web interface and maintenance tools.

## Notices and source in the container

New builds include `/usr/share/doc/registreasy/`, containing Registreasy's
licence, this document, Distribution's licence and vendored dependency
notices, Go notices, Nginx notices, the installed Alpine package metadata
and upstream source references. QuollCall's licence is also retained in
`/opt/registreasy/quollcall/LICENSE`. Existing base-image and package
licence files are left intact.

The package metadata records the exact installed versions and, where
provided, the licence identifiers, package origins and source commit IDs.
This allows the corresponding package build recipes and source to be located
in the Alpine or Nginx upstream repositories. The Distribution and Go notices
are collected from the release identified at build time, rather than from
an unrelated current branch.

Registreasy source and build instructions are available at
https://github.com/dellarb/registreasy. Published image revision labels
identify the source commit. For help obtaining corresponding source,
including upstream package source and build scripts, contact
registreasy@hgolabs.com with the image digest and architecture.

Thank you to the maintainers and contributors of these projects.
