#!/usr/bin/env bash
# ABOUTME: Validates the full final platform state. Also the gate script for
# ABOUTME: rehearsals: components healthy plus one run of each key path.
set -euo pipefail

KUBECONFIG_FILE="${KUBECONFIG_FILE:-}"
EXPECTED_CONTEXT="${EXPECTED_CONTEXT:-}"
# Seconds an in-cluster curl pod may take to finish, image pull included.
CURL_POD_TIMEOUT="${CURL_POD_TIMEOUT:-120}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

FAILURES=0
log() { printf '%s\n' "$*" >&2; }
pass() { printf 'PASS  %s\n' "$*" >&2; }
fail() { printf 'FAIL  %s\n' "$*" >&2; FAILURES=$((FAILURES + 1)); }

usage() {
    cat >&2 <<EOF
Usage: KUBECONFIG_FILE=<path> EXPECTED_CONTEXT=<substr> ${0##*/}

Validates the final platform: all components healthy, plus one run of each key path
(golden path wired, Kyverno denial, guarded inference, Tempo AI spans). Uses an explicit
kubeconfig only. Exits nonzero on any failure.
EOF
    exit 2
}

kc() { kubectl --kubeconfig "${KUBECONFIG_FILE}" "$@"; }

guard_context() {
    local ctx; ctx="$(kc config current-context 2>/dev/null || true)"
    [[ "${ctx}" == *"${EXPECTED_CONTEXT}"* ]] || {
        log "ABORT: context '${ctx}' does not match expected '${EXPECTED_CONTEXT}'"; exit 1; }
}

# Run a one-shot curl inside the cluster and echo the pod's log: "<body>\n<http_code>".
# The pod runs detached and its log is read once it has finished. `kubectl run --rm -i` attaches to
# the pod instead, and a curl that finishes quickly races that attach and can lose its output.
# The body is a subshell, so the trap removes the pod however the request ends.
incluster_curl() (
    url="$1"; shift
    pod="smoke-curl-${RANDOM}-${RANDOM}"
    kc run "${pod}" --restart=Never --image=ghcr.io/peopleforrester/curl:8.11.0 \
        --command -- curl -sS -m 20 -o - -w '\n%{http_code}\n' "$@" "${url}" >/dev/null || exit 1
    trap 'kc delete pod "${pod}" --wait=false >/dev/null' EXIT

    log "WAIT  ${url} from pod ${pod}, up to ${CURL_POD_TIMEOUT}s"
    deadline=$((SECONDS + CURL_POD_TIMEOUT))
    phase=""
    until [[ "${phase}" == "Succeeded" || "${phase}" == "Failed" ]]; do
        if ((SECONDS > deadline)); then
            log "curl pod ${pod} was still ${phase:-unscheduled} after ${CURL_POD_TIMEOUT}s"
            exit 1
        fi
        sleep 1
        phase="$(kc get pod "${pod}" -o 'jsonpath={.status.phase}')" || exit 1
    done
    kc logs "${pod}"
)

check_components_healthy() {
    local out unhealthy
    out="$(kc get applications -n argocd \
        -o jsonpath='{range .items[*]}{.metadata.name}{" "}{.status.sync.status}{" "}{.status.health.status}{"\n"}{end}' 2>/dev/null || true)"
    [[ -n "${out}" ]] || { fail "components: no Applications found"; return 1; }
    unhealthy="$(printf '%s\n' "${out}" | awk 'NF==3 && ($2!="Synced" || $3!="Healthy") {print $1}')"
    [[ -z "${unhealthy}" ]] && pass "components: all Synced and Healthy" \
        || fail "components unhealthy: ${unhealthy//$'\n'/ }"
}

check_golden_path_wired() {
    local appset agent
    appset="$(kc get applicationset agent-services -n argocd -o name 2>/dev/null || true)"
    agent="$(kc get agents.kagent.dev -n kagent -o name 2>/dev/null || true)"
    [[ -n "${appset}" ]] || { fail "golden path: agent-services ApplicationSet missing"; return 1; }
    [[ -n "${agent}" ]] || { fail "golden path: no kagent Agent found in kagent ns"; return 1; }
    pass "golden path: ApplicationSet present and at least one Agent exists"
}

check_kyverno_denial() {
    # A non-compliant pod in the enrolled namespace must be denied at admission.
    if kc run smoke-bad --image=nginx -n demo-apps --dry-run=server >/dev/null 2>&1; then
        fail "kyverno denial: a non-compliant pod was admitted (should be denied)"
    else
        pass "kyverno denial: non-compliant pod rejected at admission"
    fi
}

check_guarded_inference() {
    # Send the injection fixture and the benign control through agentgateway's guarded /v1 route.
    # The injection must be refused by LLM Guard's verdict and the benign prompt answered; a status
    # of 400 or above alone proves nothing, because FailClosed, a missing route and a model error
    # all produce one. scripts/guard_verdict.py holds the requests and the judgement, shared with
    # the Phase 5 gate.
    local url kind resp reason
    url="$(python3 "${SCRIPT_DIR}/guard_verdict.py" url)"
    for kind in benign injection; do
        resp="$(incluster_curl "${url}" -X POST -H 'Content-Type: application/json' \
            --data "$(python3 "${SCRIPT_DIR}/guard_verdict.py" payload "${kind}")" || true)"
        if reason="$(printf '%s' "${resp}" | python3 "${SCRIPT_DIR}/guard_verdict.py" judge "${kind}")"; then
            pass "guarded inference (${kind}): ${reason}"
        else
            fail "guarded inference (${kind}): ${reason}"
        fi
    done
}

check_tempo_ai_spans() {
    # Tempo HTTP API on 3200. Look for a gen_ai span via TraceQL, by attribute: a span is named for
    # its operation and target (invoke_agent platform_helper), so none has a gen_ai name.
    local url='http://tempo.observability.svc:3200/api/search'
    local resp code
    resp="$(incluster_curl "${url}" --get --data-urlencode 'q={ span.gen_ai.operation.name != "" }' || true)"
    code="$(printf '%s' "${resp}" | tail -n1)"
    if [[ "${code}" == "200" && "${resp}" == *"traceID"* ]]; then
        pass "tempo: AI-plane (gen_ai) spans present"
    else
        fail "tempo: no gen_ai spans returned (code ${code:-n/a})"
    fi
}

main() {
    [[ -n "${KUBECONFIG_FILE}" && -n "${EXPECTED_CONTEXT}" ]] || usage
    [[ -f "${KUBECONFIG_FILE}" ]] || { log "kubeconfig not found: ${KUBECONFIG_FILE}"; exit 1; }
    command -v kubectl >/dev/null 2>&1 || { log "kubectl not found"; exit 1; }
    command -v python3 >/dev/null 2>&1 || { log "python3 not found"; exit 1; }
    guard_context

    log "== smoke test: ${EXPECTED_CONTEXT} =="
    check_components_healthy
    check_golden_path_wired
    check_kyverno_denial
    check_guarded_inference
    check_tempo_ai_spans

    if [[ "${FAILURES}" -gt 0 ]]; then
        log "== smoke test FAILED: ${FAILURES} check(s) =="
        exit 1
    fi
    log "== smoke test PASSED =="
}

main "$@"
