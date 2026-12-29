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

The tests in `network/` need the network and no cluster. They are the E2E command,
`bash scripts/run-network-tests.sh`.

- `test_terraform_init.py` needs terraform and its registry. It clones the last commit, so commit
  before running it.
- `test_llm_guard_long_chat.py` needs rootless podman. Its first run pulls the LLM Guard image
  (6.9 GB unpacked) and the scanner's model (0.7 GB). podman keeps the model in the volume
  `packt-llm-guard-models`, and a later run takes about 25 seconds. It also counts the
  classifier's threads, so the machine needs more CPUs than the scanner's limit of two for that
  count to prove anything.
- `test_llm_guard_first_start.py` needs rootless podman and the same image. It starts with an empty
  model directory, so every run downloads the model again. It takes about 30 seconds on a fast
  connection. It also checks that the loaded scanner stays within its memory request.
- `test_guard_fail_closed_body.py` needs rootless podman. It pulls the agentgateway image
  `components.yaml` pins (about 100 MB) and takes a few seconds.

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
