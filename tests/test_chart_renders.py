# ABOUTME: Renders every vendored chart an Application installs twice with that Application's values and
# ABOUTME: fails on any difference, because Argo CD applies each render over the one before it.
#
# A chart that generates a password or a certificate keeps it with Helm's `lookup`, and Argo CD
# renders without a cluster to look in. Grafana's login changed under the running pod that way on
# 2026-12-28, and the load balancer controller's webhook certificate had the same defect. `helm
# template` renders without a cluster too, so two runs of it show what Argo CD would keep replacing.
# These tests need helm on PATH and no network.
import configparser
import copy
import glob
import os
import re
import subprocess

import pytest
import yaml

from conftest import REPO_ROOT

PLATFORM = os.path.join(REPO_ROOT, "solution", "platform")
APPLY = os.path.join(REPO_ROOT, "scripts", "provision", "vtt", "apply.sh")
CONTROLLER = "aws-load-balancer-controller"


def _chart_applications():
    """Return {name: Application} for every Application that installs a Helm chart."""
    found = {}
    for path in glob.glob(os.path.join(PLATFORM, "**", "*.yaml"), recursive=True):
        with open(path, encoding="utf-8") as handle:
            for doc in yaml.safe_load_all(handle):
                if not isinstance(doc, dict) or doc.get("kind") != "Application":
                    continue
                spec = doc["spec"]
                assert "sources" not in spec, f"{path}: this check reads spec.source only"
                if spec["source"].get("chart"):
                    found[doc["metadata"]["name"]] = doc
    return found


APPLICATIONS = _chart_applications()


def _tarball(app):
    source = app["spec"]["source"]
    return os.path.join(REPO_ROOT, "charts-vendor", f"{source['chart']}-{source['targetRevision']}.tgz")


def _helm(*args, values=None):
    done = subprocess.run(["helm", *args], input=values, capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, f"helm {' '.join(args)}: {done.stderr}"
    return done.stdout


def _render(app):
    helm = app["spec"]["source"].get("helm") or {}
    # A field this does not pass to helm would make the render something Argo CD never applies.
    assert set(helm) <= {"valuesObject"}, f"spec.source.helm sets {sorted(helm)}; pass it to helm here"
    return _helm(
        "template", app["metadata"]["name"], _tarball(app), "--include-crds", "--values", "-",
        "--namespace", app["spec"]["destination"]["namespace"],
        values=yaml.safe_dump(helm.get("valuesObject") or {}),
    )


def _objects(manifest):
    return {(doc["kind"], doc["metadata"]["name"]): doc for doc in yaml.safe_load_all(manifest) if doc}


def _changed(first, second):
    """Name the template of each object two renders do not share, never the object, which can be a key.

    The renders are compared as text. A whole chart takes PyYAML seconds to read, and one of the
    Prometheus CRDs holds a value it refuses.
    """
    if first == second:
        return []
    one, two = (set(re.split(r"^---\n", render, flags=re.M)) for render in (first, second))
    sources = [re.match(r"# Source: (.*)", text) for text in one ^ two]
    templates = {source[1] if source else "an object with no source line" for source in sources}
    return sorted(templates) or ["the order of the objects"]


def test_the_applications_were_found():
    assert len(APPLICATIONS) >= 20


@pytest.mark.parametrize("name", sorted(APPLICATIONS))
def test_two_renders_are_identical(name):
    app = APPLICATIONS[name]
    first = _render(app)
    assert "\nkind: " in first, "the chart rendered nothing"
    changed = _changed(first, _render(app))
    assert not changed, f"{name} renders differently each time, so Argo CD keeps replacing {changed}"


def test_a_chart_that_generates_its_certificate_is_caught():
    app = copy.deepcopy(APPLICATIONS[CONTROLLER])
    app["spec"]["source"]["helm"]["valuesObject"]["enableCertManager"] = False
    assert _changed(_render(app), _render(app)) == [f"{CONTROLLER}/templates/webhook.yaml"]


def test_grafana_keeps_the_plugins_it_ships_with():
    """Grafana's own startup update cannot replace a bundled plugin on a read-only root filesystem.

    It stops the plugin, fails to delete the old copy and leaves it unregistered. On 2026-12-29 Loki,
    Tempo and Prometheus had no plugin 20 seconds after the pod started, and Argo CD showed Healthy.
    """
    app = APPLICATIONS["kube-prometheus-stack"]
    grafana = _objects(_helm(
        "template", "kube-prometheus-stack", _tarball(app), "--values", "-",
        "--show-only", "charts/grafana/templates/deployment.yaml",
        "--show-only", "charts/grafana/templates/configmap.yaml",
        values=yaml.safe_dump(app["spec"]["source"]["helm"]["valuesObject"]),
    ))
    (pod,) = [doc["spec"]["template"]["spec"] for (kind, _), doc in grafana.items() if kind == "Deployment"]
    (container,) = [c for c in pod["containers"] if c["name"] == "grafana"]
    assert container["securityContext"]["readOnlyRootFilesystem"] is True, (
        "the root filesystem is writable now, so read again whether the plugin update still has to be off"
    )
    ini = configparser.ConfigParser(interpolation=None)
    ini.read_string(grafana["ConfigMap", "kube-prometheus-stack-grafana"]["data"]["grafana.ini"])
    assert ini.get("plugins", "preinstall_auto_update", fallback="unset") == "false"


# --- The controller's certificate at provisioning, before cert-manager exists --------------------

@pytest.fixture
def provisioning_args(tmp_path):
    """The chart arguments apply.sh really passes: its own function runs, and helm records them."""
    recorders = {
        "helm": '[ "$1" != upgrade ] || printf "%s\\n" "$@" >"$RECORDED"',
        "kubectl": "echo arn:aws:eks:us-west-2:000000000000:cluster/recorded",
        "aws": "echo vpc-recorded",
    }
    for tool, body in recorders.items():
        (tmp_path / tool).write_text(f"#!/bin/sh\n{body}\n")
        (tmp_path / tool).chmod(0o755)
    recorded = tmp_path / "recorded"
    subprocess.run(
        ["bash", "-c", 'source "$1"; bootstrap_lb_controller', "bash", APPLY], check=True,
        capture_output=True, text=True, timeout=60,
        env={**os.environ, "PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}",
             "RECORDED": str(recorded), "KUBECONFIG": str(tmp_path / "kubeconfig"), "AWS_PROFILE": "recorded"},
    )
    return recorded.read_text().splitlines()


def test_provisioning_installs_a_certificate_without_cert_manager(provisioning_args):
    args = provisioning_args
    settings = [word for i, flag in enumerate(args) if flag == "--set" for word in (flag, args[i + 1])]
    app = APPLICATIONS[CONTROLLER]
    installed = _objects(_helm(
        "template", args[2], _tarball(app), "--namespace", args[args.index("--namespace") + 1], *settings))
    assert not [key for key, doc in installed.items() if doc["apiVersion"].startswith("cert-manager.io/")], (
        "cert-manager arrives in phase 1, so a chart that asks for its CRDs here fails to install"
    )
    secret = installed["Secret", "aws-load-balancer-tls"]
    for kind in ("MutatingWebhookConfiguration", "ValidatingWebhookConfiguration"):
        for hook in installed[kind, "aws-load-balancer-webhook"]["webhooks"]:
            assert hook["clientConfig"]["caBundle"] == secret["data"]["ca.crt"]

    # The Application takes over this release, so cert-manager has to write the Secret its pods mount.
    synced = _objects(_render(app))
    certificate = synced["Certificate", "aws-load-balancer-serving-cert"]
    assert certificate["spec"]["secretName"] == secret["metadata"]["name"]
    assert certificate["metadata"]["namespace"] == secret["metadata"]["namespace"]
    assert ("Secret", secret["metadata"]["name"]) not in synced


def test_provisioning_again_keeps_the_certificate_in_the_cluster(provisioning_args):
    # Helm has a cluster to look in, unlike Argo CD, and the chart looks only when this is set.
    # Without it a second run of apply.sh writes another certificate over the one in use.
    assert "keepTLSSecret=true" in provisioning_args


def _custom_kinds_matched_by_policies():
    """Every (group, kind) a ClusterPolicy matches by its full group/version/Kind name."""
    found = set()
    for path in glob.glob(os.path.join(PLATFORM, "*", "*", "manifests", "*.yaml")):
        with open(path, encoding="utf-8") as handle:
            for doc in yaml.safe_load_all(handle):
                if not isinstance(doc, dict) or doc.get("kind") != "ClusterPolicy":
                    continue
                for rule in doc["spec"]["rules"]:
                    for clause in rule["match"].get("any", []) + rule["match"].get("all", []):
                        for kind in clause["resources"].get("kinds", []):
                            if kind.count("/") == 2:
                                group, _version, name = kind.split("/")
                                found.add((group, name))
    return found


def test_kyverno_may_read_every_custom_kind_its_policies_match():
    """The reports controller writes no PolicyReport for a kind it may not list, and says so only in
    its own log. The chart lets it read what the built-in `view` role reads, and no chart here adds
    kagent's resources to that role.
    """
    matched = _custom_kinds_matched_by_policies()
    assert ("kagent.dev", "Agent") in matched, matched
    app = APPLICATIONS["kyverno"]
    roles = _objects(_helm(
        "template", "kyverno", _tarball(app), "--values", "-",
        "--show-only", "templates/reports-controller/clusterrole.yaml",
        values=yaml.safe_dump(app["spec"]["source"].get("helm", {}).get("valuesObject", {})),
    ))
    # The bound role holds no rules of its own: Kubernetes fills it from the roles its labels select.
    selectors = roles["ClusterRole", "kyverno:reports-controller"]["aggregationRule"]["clusterRoleSelectors"]
    rules = [
        rule for role in roles.values()
        if any(s["matchLabels"].items() <= role["metadata"]["labels"].items() for s in selectors)
        for rule in role.get("rules") or []
    ]
    readable = {
        (group, resource)
        for rule in rules if {"get", "list", "watch"} <= set(rule["verbs"])
        for group in rule["apiGroups"] for resource in rule["resources"]
    }
    missing = {(group, kind) for group, kind in matched if (group, f"{kind.lower()}s") not in readable}
    assert not missing, f"Kyverno cannot report on {missing}"


def test_the_documented_restarts_select_the_kyverno_controllers_that_write_reports():
    """Kyverno v1.19.0 stops writing reports without a log line (kyverno#17084), and a restart is the
    cure. A label the chart no longer sets would make the documented command delete nothing.
    """
    with open(os.path.join(PLATFORM, "1-foundation", "README.md"), encoding="utf-8") as handle:
        commands = re.findall(r"^kubectl -n (\S+) delete pod -l (\S+)=(\S+)$", handle.read(), re.M)
    app = APPLICATIONS["kyverno"]
    deployments = _objects(_helm(
        "template", "kyverno", _tarball(app), "--values", "-",
        "--namespace", app["spec"]["destination"]["namespace"],
        "--show-only", "templates/reports-controller/deployment.yaml",
        "--show-only", "templates/admission-controller/deployment.yaml",
        values=yaml.safe_dump(app["spec"]["source"]["helm"]["valuesObject"]),
    ))
    pods = {
        (obj["metadata"]["namespace"], *label): name
        for (_kind, name), obj in deployments.items()
        for label in obj["spec"]["template"]["metadata"]["labels"].items()
    }
    restarted = [pods.get(command) for command in commands]
    assert restarted == ["kyverno-reports-controller", "kyverno-admission-controller"], commands
