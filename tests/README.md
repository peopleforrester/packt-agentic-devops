# Phase gate tests

One file per build phase. Each asserts the phase's spec test criteria against a live
cluster. Run them as the gate at the end of each phase.

## Running

All cluster access uses an explicit kubeconfig and verifies the context first (never the
shared default). Set both:

```bash
export KUBECONFIG_FILE=/tmp/<cluster>.kubeconfig
export EXPECTED_CONTEXT=<substring of the cluster context, e.g. adwc>
bash scripts/run-e2e-tests.sh
```

Without `KUBECONFIG_FILE`, the script refuses to start, and a phase gate run any other way
fails every cluster-dependent test instead of skipping it, so a run with no cluster can never
pass. If the current context does not contain `EXPECTED_CONTEXT`, the run aborts before
touching anything.

The cluster-free tests in this directory are the Test command, `bash scripts/run-tests.sh`,
which leaves every `test_phase_*.py` file and `network/` out of collection.
`test_chart_renders.py` runs `helm template` on the vendored charts, so helm has to be on PATH;
it needs no network.

The tests in `network/` need the Terraform registry and no cluster. They are the E2E command,
`bash scripts/run-network-tests.sh`. They clone the last commit, so commit before running them.

## Markers

Tests tagged `integration` need a fully built cluster and in-cluster traffic (a trace
reaching Tempo, an injection blocked at agentgateway, a golden-path run). Skip them for a
fast structural gate:

```bash
uv run --with pytest python -m pytest tests/ -m "not integration" -q
```

## Note

A few integration checks assume response contracts (the agentgateway audit log, the
agent route path, the Loki agent-identity label) that should be confirmed against the
live deployment before the freeze; they are marked and commented in place.
