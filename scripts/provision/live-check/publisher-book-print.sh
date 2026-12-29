#!/usr/bin/env bash
# ABOUTME: Builds a throwaway EKS cluster from the publisher's repository with the issue #65 patch series
# ABOUTME: applied, runs the book's phase gates and Chapter 9 on it, and removes the cluster.
#
# It answers one question: does the tree the series produces work on a cluster when a reader follows
# the book? It clones the publisher's main at PUBLISHER_SHA, applies the series in the order
# publisher-patches/README.md gives, and then takes the reader's path: the publisher's Terraform,
# their cluster-facts.sh, a local commit of platform/, Argo CD, and their seed-gitea.sh, which pushes
# that commit to the Gitea inside the cluster. Nothing is pushed anywhere else.
#
# A step that everything after it needs stops the run. A check does not: it is recorded, the rest
# still run, and the run fails at the end, so one cluster reports everything that is wrong. A skipped
# test counts as a failure, because the publisher's needs_cluster() skips when it has no kubeconfig.
#
# Phase 8 is left out except for its Loki test. The rest of it needs the policies set to Enforce.
#
# The cluster is removed whatever happens; throwaway-cluster.sh says how. The publisher's own
# provision/destroy.sh is not used: it waits on every load balancer in the region, and the AWS account
# is shared. Each check's output and test report go to a dated folder in LIVE_CHECK_EVIDENCE_DIR,
# which the teardown keeps.
#
# About 80 minutes, which is what the run of 2026-12-29 took, and under $4 at the rates in the
# publisher's provision/README.md: $0.55 an hour, plus about $1.35 to pull 30 GB of images through the
# NAT gateway.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../../.." && pwd)"
readonly SCRIPT_DIR REPO_ROOT
readonly PATCHES="${REPO_ROOT}/publisher-patches"
readonly WORK="${LIVE_CHECK_DIR:-${REPO_ROOT}/tmp/publisher-book-print}"
EVIDENCE="${LIVE_CHECK_EVIDENCE_DIR:-${REPO_ROOT}/tmp/publisher-book-print-evidence}/$(date -u +%Y%m%dT%H%M%SZ)"
readonly EVIDENCE
readonly WAIT_MINUTES="${LIVE_CHECK_WAIT_MINUTES:-40}"

readonly PUBLISHER="https://github.com/PacktPublishing/Agentic-DevOps-with-Claude-Code.git"
# The publisher's main that publisher-patches/README.md says the series applies to.
readonly PUBLISHER_SHA="1131e55eb8b4aed627fda4a7f6cfe6a0da581ee9"
readonly TREE="${WORK}/tree"
readonly CLUSTER_DIR="${TREE}/provision"
# Terraform's default place, because the publisher's cluster-facts.sh reads its outputs from there.
readonly STATE="${CLUSTER_DIR}/terraform.tfstate"

readonly NAME="adwc-book-print"
# The gates ask for Synced as well as Healthy.
readonly REQUIRE_SYNCED=true
# shellcheck source=scripts/provision/live-check/throwaway-cluster.sh
source "${SCRIPT_DIR}/throwaway-cluster.sh"
readonly TERRAFORM_VARS=(-var "name=${NAME}" -var "region=${REGION}")

# Local ends of the port-forwards. seed-gitea.sh fixes the first and page 195 prints the second.
readonly GITEA_PORT=3000
readonly GATEWAY_PORT=8080
readonly BACKSTAGE_PORT=47007
readonly LOKI_LOCAL_PORT=43100

readonly SERVICE="incident-triage"
readonly GATES=(
    tests/test_phase_1_foundation.py
    tests/test_phase_2_observability.py
    tests/test_phase_3_portal.py
    tests/test_phase_4_ai_gateway.py
    tests/test_phase_5_agent_runtime.py
    tests/test_phase_6_model_serving.py
    tests/test_phase_7_self_service.py
)
readonly GOLDEN_PATH_TEST="tests/test_golden_path.py"
readonly TRACE_TEST="tests/test_observability.py"
readonly AUDIT_TEST="tests/test_phase_8_governance.py::test_loki_has_attributable_agent_tool_invocations"

TESTED_TREE=""
PASSED=()
FAILED=()

usage() {
    cat >&2 <<EOF
Usage: ${0##*/} run|down

  run    build the cluster, run every check, remove the cluster (about 80 minutes)
  down   remove the cluster of a run that was killed, from the state it left in
         ${WORK}
EOF
    exit 2
}

# `timeout --foreground` below keeps a command in this script's process group, so Ctrl-C reaches it.
#
# Runs a command in the patched tree with this cluster's kubeconfig and profile. The operator's own
# Git configuration is left out, so no hook, signing key or ignore file of theirs reaches the clone.
tree_() {
    helm_env env -C "${TREE}" KUBECONFIG_FILE="${KUBECONFIG_PATH}" EXPECTED_CONTEXT="${NAME}" \
        GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_SYSTEM=/dev/null "$@"
}
pytest_() { tree_ uv run --group test python -m pytest "$@"; }

prepare_tree() {
    log "    cloning the publisher's main and applying the series"
    rm -rf "${TREE}"
    GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_SYSTEM=/dev/null \
        git clone --quiet --branch main --single-branch "${PUBLISHER}" "${TREE}" \
        || die "could not clone ${PUBLISHER}"
    local found patch count=0 series
    found="$(tree_ git rev-parse HEAD)"
    [[ "${found}" == "${PUBLISHER_SHA}" ]] \
        || die "the publisher's main is ${found}, and this script and the series are for ${PUBLISHER_SHA}"
    tree_ git config user.name "live check"
    tree_ git config user.email "live-check@example.invalid"
    # shellcheck disable=SC2016 # the backticks are the README's code fence
    series="$(sed -n '/^```series$/,/^```$/{/^```/!p}' "${PATCHES}/README.md")"
    [[ -n "${series}" ]] || die "${PATCHES}/README.md names no series"
    while read -r patch; do
        tree_ git am --quiet -3 "${PATCHES}/${patch}" </dev/null || die "${patch} does not apply"
        count=$(( count + 1 ))
    done <<<"${series}"
    TESTED_TREE="$(tree_ git rev-parse 'HEAD^{tree}')"
    log "    publisher sha: ${PUBLISHER_SHA}"
    log "    tested tree:   ${TESTED_TREE} (${count} patches)"
}

# Reads ss's lines and succeeds when one listens where kubectl port-forward binds: 127.0.0.1, ::1, or a
# wildcard, which ss prints as 0.0.0.0, * or [::]. A service on another address of this host is no conflict.
blocks_a_forward() {
    awk '$4 ~ /^(127\.|0\.0\.0\.0:|\*:|\[::1?\]:|\[::ffff:127\.)/ { found = 1 } END { exit !found }'
}

preflight() {
    refuse_to_start_unless_clean uv git curl ss timeout
    local port listeners
    for port in "${GITEA_PORT}" "${GATEWAY_PORT}" "${BACKSTAGE_PORT}" "${LOKI_LOCAL_PORT}"; do
        listeners="$(ss -Hltn "sport = :${port}")" || die "could not list the listeners on port ${port}"
        ! blocks_a_forward <<<"${listeners}" || die "port ${port} on this host is in use, and a check forwards it"
    done
    prepare_tree
    pytest_ --collect-only -q "${GATES[@]}" "${GOLDEN_PATH_TEST}" "${TRACE_TEST}" "${AUDIT_TEST}" \
        >"${WORK}/collect.log" 2>&1 \
        || { tail -20 "${WORK}/collect.log" >&2; die "the selected tests do not load"; }
    mkdir -p "${EVIDENCE}"
}

follow_the_reader() {
    log "2/8 platform/ working copy, cluster facts, local commit"
    mkdir -p "${TREE}/platform"
    tree_ cp -a solution/platform/. platform/
    tree_ provision/cluster-facts.sh >"${EVIDENCE}/cluster-facts.log" 2>&1 \
        || { tail -20 "${EVIDENCE}/cluster-facts.log" >&2; die "cluster-facts.sh failed"; }
    tree_ git add platform
    tree_ git commit --quiet -m "Platform working copy"

    log "3/8 Argo CD"
    install_argocd_chart "${TREE}/components.yaml" "${TREE}/platform/0-bootstrap/argocd-values.yaml"

    log "4/8 the publisher's seed-gitea.sh, which pushes the commit and applies the root Application"
    tree_ timeout --foreground 20m provision/seed-gitea.sh >"${EVIDENCE}/seed-gitea.log" 2>&1 \
        || { tail -20 "${EVIDENCE}/seed-gitea.log" >&2; die "seed-gitea.sh failed"; }
}

# Adds one call to the audit log through the publisher's own hook. What is shipped to Loki later is
# therefore a record of what this run did.
audit() {
    # $1 = exit code, then the command
    local rc="$1"
    shift
    jq -nc --arg command "$*" --arg cwd "${TREE}" --arg session "${EVIDENCE##*/}" --argjson rc "${rc}" \
        '{hook_event_name: "PostToolUse", session_id: $session, cwd: $cwd, tool_name: "Bash",
          tool_input: {command: $command}, tool_response: {exit_code: $rc}}' \
        | tree_ CLAUDE_AUDIT_LOG_DIR="${EVIDENCE}" CLAUDE_AGENT_IDENTITY=live-check .claude/hooks/audit.sh
}

# Runs one check, keeps its output as evidence, and records the result without stopping the run.
check() {
    # $1 = the check's name, then the command
    local name="$1" rc=0
    shift
    log "    checking: ${name}"
    "$@" >"${EVIDENCE}/${name}.log" 2>&1 || rc=$?
    audit "${rc}" "$@" || log "    could not add ${name} to the audit log"
    if (( rc == 0 )); then
        PASSED+=("${name}")
        log "    PASS ${name}"
    else
        FAILED+=("${name}")
        log "    FAIL ${name}, exit ${rc}:"
        tail -25 "${EVIDENCE}/${name}.log" >&2
    fi
}

# Runs test files and fails when any test is skipped, which pytest itself reports as success.
no_skips() {
    # $1 = the name for the report, then what to run
    local report="${EVIDENCE}/$1.xml"
    shift
    pytest_ -v -rs "--junitxml=${report}" "$@" || return 1
    python3 - "${report}" <<'PY'
import sys
import xml.etree.ElementTree as ET

cases = list(ET.parse(sys.argv[1]).iter("testcase"))
skipped = [case.get("name") for case in cases if case.find("skipped") is not None]
if skipped or not cases:
    sys.exit(f"{len(cases)} tests ran and these were skipped: {skipped}")
PY
}

gate() { check "$1" no_skips "$@"; }

wait_for_plane() {
    # $1 = the plane's directory under platform/, $2 = its App-of-Apps
    local apps
    mapfile -t apps < <(python3 -c '
import glob, sys, yaml
for path in sorted(glob.glob(sys.argv[1] + "/*/application.yaml")):
    print(yaml.safe_load(open(path))["metadata"]["name"])' "${TREE}/platform/$1")
    if wait_for_apps "${WAIT_MINUTES}" "$2" "${apps[@]}"; then
        PASSED+=("$2-applications")
    else
        FAILED+=("$2-applications")
        show_platform >"${EVIDENCE}/$2-applications.log" 2>&1 || true
    fi
}

# Forwards a local port to a Service while a command runs. The exit handler stops the forward when the
# run is interrupted here.
with_forward() {
    # $1 = namespace, $2 = service, $3 = local:remote, then the command
    local namespace="$1" service="$2" ports="$3" pid rc=0 tries=0
    shift 3
    KUBECONFIG="${KUBECONFIG_PATH}" AWS_PROFILE="${PROFILE}" \
        kubectl -n "${namespace}" port-forward "${service}" "${ports}" &
    pid=$!
    until curl -sS -m 2 -o /dev/null "http://127.0.0.1:${ports%%:*}/"; do
        tries=$(( tries + 1 ))
        if (( tries >= 30 )) || ! kill -0 "${pid}" 2>/dev/null; then
            printf 'the port-forward to %s in %s did not answer\n' "${service}" "${namespace}"
            kill "${pid}" 2>/dev/null
            return 1
        fi
        sleep 1
    done
    "$@" || rc=$?
    kill "${pid}" 2>/dev/null
    wait "${pid}" 2>/dev/null
    return "${rc}"
}

# Page 135, as printed. After Chapter 8 it answers with the model listing. `kubectl run -i` races the
# pod it starts and can return without what curl printed, which says nothing about the gateway, so a
# call with no output is made again. Any answer at all is judged as it stands.
route_check() {
    local answer tries
    for (( tries = 0; tries < 3; tries++ )); do
        answer="$(kubectl_ run route-check --rm -i --restart=Never \
            -n kagent --image=curlimages/curl:8.12.1 -- \
            sh -c 'curl -sS --max-time 5 http://agentgateway-proxy.agentgateway.svc/v1/models' </dev/null)" \
            || return 1
        [[ "${answer}" == 'pod "route-check" deleted'* || -z "${answer}" ]] || break
        printf 'kubectl returned nothing from the pod\n'
    done
    printf '%s\n' "${answer}"
    grep -Eq '"object": ?"list"' <<<"${answer}" && grep -Eq '"id": ?"qwen3-1.7b"' <<<"${answer}"
}

alertmanager_claim_is_gp3() {
    local claims
    claims="$(kubectl_ get pvc -n observability -o json)" || return 1
    jq -r '.items[] | "\(.metadata.name) \(.spec.storageClassName) \(.status.phase)"' <<<"${claims}"
    jq -e '[.items[] | select(.metadata.name | startswith("alertmanager-"))]
        | length > 0 and all(.spec.storageClassName == "gp3" and .status.phase == "Bound")' <<<"${claims}"
}

seed_job_completed_on_the_printed_curl() {
    local job
    job="$(kubectl_ get job gitea-seed -n gitea -o json)" || return 1
    jq -r '.status, .spec.template.spec.containers[].image' <<<"${job}"
    jq -e '(.status.succeeded // 0) >= 1
        and (.spec.template.spec.containers | all(.image | endswith("/curl:8.12.1")))' <<<"${job}"
}

# ParametersGenerated turns True only once the generator has called Gitea with the token.
applicationset_reads_gitea_token() {
    local appset
    appset="$(kubectl_ get applicationset agent-services -n argocd -o json)" || return 1
    jq '.spec.generators, .status.conditions' <<<"${appset}"
    jq -e '(.spec.generators[0].scmProvider.gitea.tokenRef == {secretName: "gitea-token", key: "token"})
        and ([.status.conditions[]? | select(.status == "True") | .type]
             | contains(["ParametersGenerated"]) and (contains(["ErrorOccurred"]) | not))' <<<"${appset}" \
        || return 1
    kubectl_ get secret gitea-token -n argocd -o json | jq -e '(.data.token // "") | length > 0'
}

# Submits Chapter 9's form through the scaffolder API that the portal's own page calls.
submit_golden_path() {
    local api="http://127.0.0.1:${BACKSTAGE_PORT}/api/scaffolder/v2/tasks"
    local body created id task status tries
    body="$(python3 - "${TREE}/tests/conftest.py" <<'PY'
import ast
import json
import sys

module = ast.parse(open(sys.argv[1], encoding="utf-8").read())
values = next(ast.literal_eval(node.value) for node in module.body
              if isinstance(node, ast.Assign) and node.targets[0].id == "GOLDEN_PATH_PARAMETERS")
values["repoUrl"] = f"gitea-http.gitea.svc:3000?owner=agents&repo={values['name']}"
print(json.dumps({"templateRef": "template:default/agent-service", "values": values}))
PY
)" || return 1
    [[ "$(jq -r .values.name <<<"${body}")" == "${SERVICE}" ]] \
        || { printf 'GOLDEN_PATH_PARAMETERS does not name %s\n' "${SERVICE}"; return 1; }
    created="$(curl -sS -m 30 -X POST -H 'Content-Type: application/json' -d "${body}" "${api}")" || return 1
    id="$(jq -r '.id // empty' <<<"${created}")" || return 1
    [[ -n "${id}" ]] || { printf 'Backstage refused the form: %s\n' "${created}"; return 1; }
    for (( tries = 0; tries < 60; tries++ )); do
        task="$(curl -sS -m 30 "${api}/${id}")" || return 1
        status="$(jq -r .status <<<"${task}")" || return 1
        case "${status}" in
            completed) printf 'task %s completed\n' "${id}"; return 0 ;;
            failed | cancelled | skipped) break ;;
        esac
        sleep "$(( POLL < 5 ? POLL : 5 ))"
    done
    printf 'task %s is %s\n' "${id}" "${status}"
    curl -sS -m 30 "${api}/${id}/events" | jq -r '.[].body.message' || true
    return 1
}

a_policy_report_names_the_agent() {
    local reports
    reports="$(kubectl_ get policyreport -n kagent -o json)" || return 1
    jq -e --arg name "${SERVICE}" 'any(.items[]; .scope.kind == "Agent" and .scope.name == $name)' \
        >/dev/null <<<"${reports}"
}

wait_for_a_policy_report() {
    local tries
    for (( tries = 0; tries < 36; tries++ )); do
        a_policy_report_names_the_agent && return 0
        sleep "$(( POLL < 5 ? POLL : 5 ))"
    done
    return 1
}

# What the publisher's 3-self-service/README.md tells a reader to do. Kyverno 1.18.1 drops every report
# for good once the API server ends the watch it counts them with, and its breaker metrics are the only
# sign of it. The log says which way this run went.
policy_reports() {
    if wait_for_a_policy_report; then
        printf 'a report names the agent, and nothing was restarted\n'
        return 0
    fi
    printf "no report names the agent, so restarting Kyverno's reports controller. Its breaker said:\n"
    kubectl_ get --raw /api/v1/namespaces/kyverno/services/kyverno-reports-controller-metrics:8000/proxy/metrics \
        | grep '^kyverno_breaker' || printf 'nothing that could be read\n'
    kubectl_ -n kyverno delete pod -l app.kubernetes.io/component=reports-controller || return 1
    wait_for_a_policy_report || { printf 'still no report names the agent\n'; return 1; }
    printf 'a report names the agent after the restart\n'
}

check_foundation() {
    log "5/8 foundation plane, phases 1 to 3"
    wait_for_plane 1-foundation platform-foundation
    gate phase-1 "${GATES[0]}"
    gate phase-2 "${GATES[1]}"
    gate phase-3 "${GATES[2]}"
    check alertmanager-claim alertmanager_claim_is_gp3
    check gitea-seed-job seed_job_completed_on_the_printed_curl
}

check_ai_plane() {
    log "6/8 AI plane, phases 4 to 6"
    kubectl_ apply -n argocd -f "${TREE}/platform/0-bootstrap/ai-plane-app.yaml" >&2
    wait_for_plane 2-ai-plane platform-ai-plane
    gate phase-4 "${GATES[3]}"
    gate phase-5 "${GATES[4]}"
    gate phase-6 "${GATES[5]}"
    check page-135-route route_check
}

check_golden_path() {
    log "7/8 golden path, Chapter 9 and phase 7"
    kubectl_ apply -n argocd -f "${TREE}/platform/0-bootstrap/self-service-app.yaml" >&2
    wait_for_plane 3-self-service platform-self-service
    check applicationset-token applicationset_reads_gitea_token
    check golden-path-form with_forward backstage svc/backstage "${BACKSTAGE_PORT}:7007" submit_golden_path
    gate golden-path "${GOLDEN_PATH_TEST}"
    # Page 195's port-forward, and the invocation the script's own header gives.
    check invoke-agent with_forward agentgateway svc/agentgateway-proxy "${GATEWAY_PORT}:80" \
        tree_ AGENTGATEWAY_HOST="localhost:${GATEWAY_PORT}" timeout --foreground 15m bash tests/invoke_agent.sh
    check policy-reports policy_reports
    gate request-trace "${TRACE_TEST}"
    # After the form, because it asks for an Application the ApplicationSet generated.
    gate phase-7 "${GATES[6]}"
}

check_audit_trail() {
    log "8/8 the audit trail in Loki"
    check ship-audit tree_ CLAUDE_AUDIT_FILE="${EVIDENCE}/tool-invocations.jsonl" \
        LOCAL_PORT="${LOKI_LOCAL_PORT}" scripts/ship-audit-to-loki.sh
    gate phase-8-audit "${AUDIT_TEST}"
}

report() {
    {
        printf 'publisher sha: %s\n' "${PUBLISHER_SHA}"
        printf 'tested tree:   %s\n' "${TESTED_TREE}"
        (( ${#PASSED[@]} == 0 )) || printf 'PASS %s\n' "${PASSED[@]}"
        (( ${#FAILED[@]} == 0 )) || printf 'FAIL %s\n' "${FAILED[@]}"
    } | tee "${EVIDENCE}/result.txt"
    log "    output of each check: ${EVIDENCE}"
    (( ${#FAILED[@]} == 0 )) || die "${#FAILED[@]} of $(( ${#PASSED[@]} + ${#FAILED[@]} )) checks failed: ${FAILED[*]}"
    log "PASSED: all ${#PASSED[@]} checks, on tree ${TESTED_TREE}"
}

show_platform() {
    printf '\n== Applications\n'
    kubectl_ get applications -n argocd
    printf '\n== pods that are not running\n'
    kubectl_ get pods -A --field-selector=status.phase!=Running,status.phase!=Succeeded
    printf '\n== recent warnings\n'
    kubectl_ get events -A --field-selector=type=Warning --sort-by=.lastTimestamp | tail -40
}

diagnose() {
    [[ -s "${KUBECONFIG_PATH}" ]] || return 0
    log "state of the platform when it failed:"
    show_platform 2>&1 | tee "${EVIDENCE}/platform.log"
}

case "${1:-}" in
    run)
        preflight
        log "1/8 EKS cluster ${NAME} in ${PROFILE} ${REGION} (about 15 minutes)"
        build_cluster
        follow_the_reader
        check_foundation
        check_ai_plane
        check_golden_path
        check_audit_trail
        report
        ;;
    down)
        teardown
        ;;
    *) usage ;;
esac
