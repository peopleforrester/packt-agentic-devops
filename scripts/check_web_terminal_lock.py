#!/usr/bin/env python3
# ABOUTME: Fails when the digest GHCR serves for the web-terminal tag differs from its images.lock row,
# ABOUTME: so a build that moves the tag cannot leave the lock naming an image the tag no longer serves.
"""Compare the web-terminal tag on GHCR with its row in images.lock.

The package is public, so an anonymous pull token is enough. Exit codes: 0 the digests match, 1 the row
is stale, missing or has no digest, 2 GHCR could not be read.

Usage:
    python scripts/check_web_terminal_lock.py
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

LOCK = Path(__file__).resolve().parent.parent / "images.lock"
REPOSITORY = "peopleforrester/packt-agentic-devops"
TAG = "web-terminal"
IMAGE = f"ghcr.io/{REPOSITORY}:{TAG}"
DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
# Without the manifest types GHCR answers 404 for an OCI image.
MANIFEST_TYPES = ", ".join([
    "application/vnd.oci.image.index.v1+json",
    "application/vnd.oci.image.manifest.v1+json",
    "application/vnd.docker.distribution.manifest.list.v2+json",
    "application/vnd.docker.distribution.manifest.v2+json",
])


def locked_digest(lock: Path) -> str:
    rows = [line.split() for line in lock.read_text(encoding="utf-8").splitlines()
            if line.split()[:1] == [IMAGE]]
    if len(rows) != 1:
        raise ValueError(f"{lock} has {len(rows)} rows for {IMAGE}, expected 1")
    digest = rows[0][1] if len(rows[0]) > 1 else ""
    if not DIGEST.fullmatch(digest):
        raise ValueError(f"{lock} has no digest for {IMAGE}: {digest!r}")
    return digest


def served_digest() -> str:
    token_url = f"https://ghcr.io/token?scope=repository:{REPOSITORY}:pull"
    with urllib.request.urlopen(token_url, timeout=30) as response:
        token = json.load(response)["token"]
    request = urllib.request.Request(
        f"https://ghcr.io/v2/{REPOSITORY}/manifests/{TAG}", method="HEAD",
        headers={"Authorization": f"Bearer {token}", "Accept": MANIFEST_TYPES})
    with urllib.request.urlopen(request, timeout=30) as response:
        digest = response.headers.get("Docker-Content-Digest", "")
    if not DIGEST.fullmatch(digest):
        raise ValueError(f"GHCR sent no digest for {IMAGE}: {digest!r}")
    return digest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--lock", type=Path, default=LOCK, help="the lock file to check")
    args = parser.parse_args()

    try:
        locked = locked_digest(args.lock)
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1
    try:
        served = served_digest()
    except (OSError, ValueError, KeyError) as error:
        print(f"could not read {IMAGE} from GHCR: {error}", file=sys.stderr)
        return 2

    if served != locked:
        print(f"{IMAGE} has moved away from images.lock\n"
              f"  images.lock: {locked}\n"
              f"  GHCR serves: {served}\n"
              "Put the served digest in the row, and set its saved column to - until a tarball of "
              "that image is in the image archive.", file=sys.stderr)
        return 1
    print(f"{IMAGE} serves the digest in images.lock: {served}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
