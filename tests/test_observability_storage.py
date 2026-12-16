# ABOUTME: Asserts Prometheus and Alertmanager each ask for a gp3 PVC in the kube-prometheus-stack
# ABOUTME: values, as phase 2 requires. Without one the operator backs the pod with an emptyDir.
import os

import yaml

from conftest import REPO_ROOT

STACK_APP = os.path.join(
    REPO_ROOT, "solution", "platform", "1-foundation", "kube-prometheus-stack", "application.yaml"
)
# Where the chart reads each storage block: prometheusSpec.storageSpec and
# alertmanagerSpec.storage. Both default to {}, which the operator turns into an emptyDir.
STORAGE_PATHS = {
    "prometheus": ("prometheus", "prometheusSpec", "storageSpec"),
    "alertmanager": ("alertmanager", "alertmanagerSpec", "storage"),
}
EXPECTED_SIZES = {"prometheus": "10Gi", "alertmanager": "2Gi"}


def _values():
    app = yaml.safe_load(open(STACK_APP))
    return app["spec"]["source"]["helm"]["valuesObject"]


def _claim_spec(component):
    node = _values()
    for key in STORAGE_PATHS[component]:
        node = (node or {}).get(key)
    assert node, (
        f"{component} has no storage block at {'.'.join(STORAGE_PATHS[component])}; the operator "
        "backs it with an emptyDir and its data is lost on every restart"
    )
    return node["volumeClaimTemplate"]["spec"]


def test_prometheus_and_alertmanager_each_claim_a_gp3_volume():
    for component, size in EXPECTED_SIZES.items():
        spec = _claim_spec(component)
        assert spec.get("storageClassName") == "gp3", f"{component} storage class is {spec}"
        assert spec.get("accessModes") == ["ReadWriteOnce"], f"{component} access modes are {spec}"
        requested = spec.get("resources", {}).get("requests", {}).get("storage")
        assert requested == size, f"{component} requests {requested}, expected {size}"
