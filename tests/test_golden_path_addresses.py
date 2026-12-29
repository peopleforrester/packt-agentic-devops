# ABOUTME: Holds the addresses that carry a generated service from Gitea to Argo CD and Backstage,
# ABOUTME: because a wrong one stops the golden path after the form has already published the repo.
import fnmatch
import os

import yaml

from conftest import REPO_ROOT

SELF_SERVICE = os.path.join(REPO_ROOT, "solution", "platform", "3-self-service")


def _load(*parts):
    with open(os.path.join(SELF_SERVICE, *parts), encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def test_a_generated_application_reads_an_address_its_project_allows():
    """Argo CD v3.5.2 fills `url` with Gitea's SSH address unless cloneProtocol is https, and then with
    the repository's page, which has no .git suffix. The project has to allow the organization the
    generator scans, or every generated Application stops at InvalidSpecError.
    """
    appset = _load("applicationset.yaml")
    (generator,) = appset["spec"]["generators"]
    assert generator["scmProvider"].get("cloneProtocol") == "https"
    template = appset["spec"]["template"]["spec"]
    assert template["source"]["repoURL"] == "{{ .url }}.git"

    gitea = generator["scmProvider"]["gitea"]
    generated = f"{gitea['api']}/{gitea['owner']}/incident-triage.git"
    project = _load("appproject.yaml")
    assert project["metadata"]["name"] == template["project"]
    allowed = project["spec"]["sourceRepos"]
    assert any(fnmatch.fnmatchcase(generated, pattern) for pattern in allowed), (
        f"{generated} matches none of {allowed}"
    )


def test_the_catalog_path_keeps_the_branch():
    """Backstage resolves the path against publish:gitea's <repo>/src/branch/main/ address.

    A leading slash means the repository's root, so the branch was dropped and the registration step
    failed with 400 after the repository had been published.
    """
    template = _load("agent-service", "template.yaml")
    (register,) = [s for s in template["spec"]["steps"] if s["action"] == "catalog:register"]
    assert register["input"]["catalogInfoPath"] == "catalog-info.yaml"
