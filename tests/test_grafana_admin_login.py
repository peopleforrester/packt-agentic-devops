# ABOUTME: Asserts Grafana's admin password is generated once in the cluster, never by the chart on each
# ABOUTME: render, and that everything reading the login finds the Secret that holds it.
#
# On 2026-12-28 the chart generated a password on every ArgoCD render. The Secret was rewritten and
# Grafana restarted again and again, and the login in the Secret was not the one the pod had started
# with. kube-prometheus-stack still reported Healthy between restarts.
import glob
import os

import yaml

from conftest import REPO_ROOT

FOUNDATION = os.path.join(REPO_ROOT, "solution", "platform", "1-foundation")
# How these three find the login: the label they select on, and the key they read.
READERS = {
    "tests/test_phase_2_observability.py", "scripts/trace_link_probe.py",
    "scripts/provision/vtt/web/links.html",
}
LABEL, KEY = "app.kubernetes.io/name", "admin-password"


def _load(*parts):
    with open(os.path.join(FOUNDATION, *parts), encoding="utf-8") as f:
        return [doc for doc in yaml.safe_load_all(f) if doc]


def _login():
    docs = {}
    for path in glob.glob(os.path.join(FOUNDATION, "grafana-admin", "manifests", "*.yaml")):
        docs.update({doc["kind"]: doc for doc in _load(path)})
    return docs["Password"], docs["ExternalSecret"]


def test_grafana_reads_a_secret_the_chart_does_not_generate():
    (stack,) = _load("kube-prometheus-stack", "application.yaml")
    grafana = stack["spec"]["source"]["helm"]["valuesObject"]["grafana"]
    _, secret = _login()
    assert (grafana.get("admin") or {}).get("existingSecret") == secret["spec"]["target"]["name"], (
        "without admin.existingSecret the chart writes a different password on every ArgoCD render"
    )
    assert secret["metadata"]["namespace"] == stack["spec"]["destination"]["namespace"]


def test_the_password_is_generated_once():
    password, secret = _login()
    assert secret["spec"]["refreshPolicy"] == "CreatedOnce", (
        "any other policy generates another password when the ExternalSecret refreshes or changes"
    )
    (source,) = secret["spec"]["dataFrom"]
    ref = source["sourceRef"]["generatorRef"]
    assert (ref["kind"], ref["name"]) == (password["kind"], password["metadata"]["name"])
    assert password["metadata"]["namespace"] == secret["metadata"]["namespace"]


def test_no_password_is_written_in_the_manifest():
    _, secret = _login()
    assert secret["spec"]["target"]["template"]["data"] == {
        "admin-user": "admin", KEY: "{{ .password }}",
    }


def test_every_reader_of_the_login_finds_this_secret():
    _, secret = _login()
    assert secret["spec"]["target"]["template"]["metadata"]["labels"][LABEL] == "grafana"
    for reader in READERS:
        with open(os.path.join(REPO_ROOT, reader), encoding="utf-8") as f:
            text = f.read()
        assert f"{LABEL}=grafana" in text and KEY in text, f"{reader} looks somewhere else"
