# ABOUTME: Checks images.lock records a digest and a source for every image an Application's Helm values
# ABOUTME: name by tag, every base a build here pulls, and every image a manifest here deploys.
#
# The Backstage Application splits its image into registry, repository and tag. The sweep skips an
# `image:` key whose value is a map, so the lock had no row for it (packt-agentic-devops#115). A map
# with no tag leaves the version to the chart and is not checked here.
#
# The sweep does read a Dockerfile's FROM and a manifest's one-line `image:`, but it runs from another
# repository, so a base moved to a GHCR mirror went unrecorded here (packt-agentic-devops#114).
import glob
import os
import re

import yaml

from conftest import REPO_ROOT
from test_podman_only import _bases, _container_files, _provisioned_images

LOCK = os.path.join(REPO_ROOT, "images.lock")
APPLICATIONS = os.path.join(REPO_ROOT, "solution", "platform", "**", "application.yaml")
DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
SOURCE = re.compile(r"(repo|upstream):\S+")


def _split_images(node):
    if isinstance(node, dict):
        if node.get("repository") and node.get("tag"):
            yield "/".join(filter(None, [node.get("registry"), f"{node['repository']}:{node['tag']}"]))
        for value in node.values():
            yield from _split_images(value)
    elif isinstance(node, list):
        for value in node:
            yield from _split_images(value)


def _pulled_images():
    images = set()
    for path in glob.glob(APPLICATIONS, recursive=True):
        with open(path, encoding="utf-8") as handle:
            for document in yaml.safe_load_all(handle):
                images.update(_split_images(document))
    return images


def _lock_rows():
    with open(LOCK, encoding="utf-8") as handle:
        rows = [line.split() for line in handle if line.strip() and not line.startswith("#")]
    return {row[0]: row[1:] for row in rows}


def _assert_locked(images):
    rows = _lock_rows()
    missing = sorted(images - rows.keys())
    assert not missing, f"images.lock has no row for {missing}"
    for image in sorted(images):
        digest, source = rows[image][:2]
        assert DIGEST.fullmatch(digest), f"{image} has digest {digest!r} in images.lock"
        assert SOURCE.fullmatch(source), f"{image} has source {source!r} in images.lock"


def test_split_image_references_are_locked():
    images = _pulled_images()
    assert any(image.startswith("ghcr.io/peopleforrester/backstage:") for image in images), (
        f"the Backstage Application's image was not found among {sorted(images)}"
    )
    _assert_locked(images)


def test_build_bases_and_deployed_images_are_locked():
    images = {base for path in _container_files() for base in _bases(path)}
    images |= {image for _, image in _provisioned_images()}
    mirrors = {
        "ghcr.io/peopleforrester/vllm-openai-cpu:v0.23.0-x86_64",
        "ghcr.io/peopleforrester/packt-agentic-devops:debian-bookworm-slim",
        "ghcr.io/peopleforrester/packt-agentic-devops:caddy-2-alpine",
        "ghcr.io/peopleforrester/packt-agentic-devops:nginx-unprivileged-1.27-alpine",
    }
    assert mirrors <= images, f"the scan missed {sorted(mirrors - images)}"
    _assert_locked(images)
