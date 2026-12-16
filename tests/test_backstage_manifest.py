# ABOUTME: Checks the Backstage Application starts Node the way the scaffolder backend requires,
# ABOUTME: because a missing flag leaves Backstage Synced and Healthy while every template run fails.
#
# On the 2026-11-15 cluster run the scaffolder refused every task: "When using Node.js version 20 or
# newer, the scaffolder backend plugin requires that it be started with the --no-node-snapshot
# option". The pod ran Node v24 with NODE_OPTIONS empty, because the chart's `node packages/backend`
# command replaces the image's own start command and any flag it carried. Only the golden path
# showed it; ArgoCD read the Application as Synced and Healthy.
import os

import yaml

from conftest import REPO_ROOT

APPLICATION = os.path.join(
    REPO_ROOT, "solution", "platform", "1-foundation", "backstage", "application.yaml"
)


def _backstage_values():
    with open(APPLICATION, encoding="utf-8") as handle:
        app = yaml.safe_load(handle)
    return app["spec"]["source"]["helm"]["valuesObject"]["backstage"]


def test_backstage_starts_node_without_snapshot():
    env = {e["name"]: e.get("value") for e in _backstage_values().get("extraEnvVars", [])}
    assert "NODE_OPTIONS" in env, (
        "the Backstage Application sets no NODE_OPTIONS, so the scaffolder backend refuses every "
        "task on Node 20 or newer"
    )
    assert "--no-node-snapshot" in env["NODE_OPTIONS"].split(), (
        f"NODE_OPTIONS is {env['NODE_OPTIONS']!r}; the scaffolder backend needs --no-node-snapshot"
    )
