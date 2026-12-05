"""Collect licence notices for the binaries actually shipped in the image.

Run at image build time only. Do not install build tools in the runtime image.
"""
import io
import pathlib
import re
import shutil
import subprocess
import tarfile
import urllib.request

DEST = pathlib.Path("/usr/share/doc/registreasy")
NOTICE = re.compile(r"^(?:licen[cs]e|notice|copying|copyright|authors|patents|unlicense)(?:[._-].*)?$", re.I)


def download(url):
    with urllib.request.urlopen(url, timeout=90) as response:
        return response.read()


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def version(command, pattern):
    output = subprocess.check_output(command, stderr=subprocess.STDOUT, text=True)
    match = re.search(pattern, output.strip())
    if not match:
        raise RuntimeError("Cannot identify upstream version: " + output)
    return match.group(1)


def collect_archive(url, target):
    """Keep upstream notice files with their relative paths, not executable code."""
    count = 0
    with tarfile.open(fileobj=io.BytesIO(download(url)), mode="r:gz") as archive:
        for member in archive:
            parts = pathlib.PurePosixPath(member.name).parts[1:]
            if (not member.isfile() or not parts or ".." in parts
                    or any(p.startswith("/") for p in parts)
                    or not NOTICE.fullmatch(parts[-1])):
                continue
            stream = archive.extractfile(member)
            if stream is not None:
                save(target.joinpath(*parts), stream.read())
                count += 1
        if not (target / "LICENSE").is_file():
            raise RuntimeError("Missing upstream LICENSE: " + url)
    return count


def main():
    distribution = version(["/usr/local/bin/registry", "--version"],
                           r"\s+v?(3\.\d+\.\d+)$")
    nginx = version(["nginx", "-v"], r"nginx/(\d+\.\d+\.\d+)$")
    distribution_url = f"https://github.com/distribution/distribution/archive/refs/tags/v{distribution}.tar.gz"
    # Includes notices from vendored Go dependencies; retain their original paths.
    collect_archive(distribution_url, DEST / "distribution")
    upstream_dockerfile = download(
        f"https://raw.githubusercontent.com/distribution/distribution/v{distribution}/Dockerfile"
    ).decode()
    go_match = re.search(r"^ARG GO_VERSION=(\d+\.\d+\.\d+)\s*$", upstream_dockerfile, re.M)
    if not go_match:
        raise RuntimeError("Cannot identify Distribution release Go version")
    go = go_match.group(1)
    go_url = f"https://github.com/golang/go/archive/refs/tags/go{go}.tar.gz"
    collect_archive(go_url, DEST / "go")
    nginx_url = f"https://github.com/nginx/nginx/archive/refs/tags/release-{nginx}.tar.gz"
    save(DEST / "nginx" / "LICENSE", download(
        f"https://raw.githubusercontent.com/nginx/nginx/release-{nginx}/LICENSE"))
    # Keep the image's package database, which records package versions, origins,
    # declared licences and source commit IDs (where supplied by the packager).
    shutil.copyfile("/lib/apk/db/installed", DEST / "apk-installed.txt")
    shutil.copyfile("/etc/apk/repositories", DEST / "apk-repositories.txt")
    (DEST / "upstream-sources.txt").write_text(
        f"Distribution {distribution}: {distribution_url}\n"
        f"Go {go} (Distribution release Dockerfile): {go_url}\n"
        f"Nginx {nginx}: {nginx_url}\n"
        "Alpine package recipes: https://gitlab.alpinelinux.org/alpine/aports\n"
        "Nginx package recipes: https://github.com/nginx/pkg-oss\n"
    )


if __name__ == "__main__":
    main()
