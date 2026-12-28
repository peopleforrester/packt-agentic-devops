#!/usr/bin/env bash
# ABOUTME: Builds a throwaway EKS cluster, installs the platform on it, checks that a gateway access-log
# ABOUTME: line opens its Tempo trace and back (scripts/trace_link_probe.py), and removes the cluster.
#
# One command, because the cluster must not outlive the check: whatever happens from the first
# Terraform call on, the exit handler tears the cluster down and then asks AWS whether anything is left.
# The Terraform state is deleted only once nothing is. If the process itself is killed, `down`
# finishes the job from that state. The cluster's KMS key is the one thing that lingers: AWS deletes
# it 30 days after the destroy, at no cost.
#
# The probe's screenshots and result go to a dated folder in LIVE_CHECK_EVIDENCE_DIR, which the
# teardown keeps, because a failure cannot be read from a cluster that is gone.
#
# It touches only the cluster it creates. The name is fixed, and a run refuses to start when a
# cluster of that name exists or when an earlier run's state is still there.
#
# About 75 minutes and under $1.50 on one t3.2xlarge. The VPC, the node shape and the add-ons are
# ../dev-cluster. The platform manifests are this checkout's own commit, which the Gitea seed job
# fetches from GitHub, so the commit has to be pushed but does not have to be on main.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../../.." && pwd)"
readonly SCRIPT_DIR REPO_ROOT
readonly CLUSTER_DIR="${REPO_ROOT}/scripts/provision/dev-cluster"
readonly VTT_APPLY="${REPO_ROOT}/scripts/provision/vtt/apply.sh"
readonly BOOTSTRAP="${REPO_ROOT}/solution/platform/0-bootstrap"
readonly WORK="${LIVE_CHECK_DIR:-${REPO_ROOT}/tmp/gateway-trace-link}"
readonly STATE="${WORK}/terraform.tfstate"
EVIDENCE="${LIVE_CHECK_EVIDENCE_DIR:-${REPO_ROOT}/tmp/gateway-trace-link-evidence}/$(date -u +%Y%m%dT%H%M%SZ)"
readonly EVIDENCE

readonly NAME="adwc-trace-link"
readonly PLAYWRIGHT="playwright==1.64.1"

# shellcheck source=scripts/provision/live-check/throwaway-cluster.sh
source "${SCRIPT_DIR}/throwaway-cluster.sh"
readonly TERRAFORM_VARS=(-var "name=${NAME}" -var "profile=${PROFILE}" -var "region=${REGION}")

usage() {
    cat >&2 <<EOF
Usage: ${0##*/} run|down

  run    build the cluster, run the check, remove the cluster (about 75 minutes)
  down   remove the cluster of a run that was killed, from the state it left in
         ${WORK}
EOF
    exit 2
}

probe_() {
    env KUBECONFIG_FILE="${KUBECONFIG_PATH}" EXPECTED_CONTEXT="${NAME}" \
        PLAYWRIGHT_BROWSERS_PATH="${WORK}/ms-playwright" \
        uv run --no-project --with requests --with "${PLAYWRIGHT}" python "$@"
}

preflight() {
    refuse_to_start_unless_clean uv
    log "checking the browser before anything is built"
    probe_ -m playwright install --only-shell chromium >"${WORK}/browser.log" 2>&1 \
        || { tail -20 "${WORK}/browser.log" >&2; die "could not download Chromium"; }
    probe_ "${REPO_ROOT}/scripts/trace_link_probe.py" --check-browser >&2 \
        || die "Chromium does not launch on this host"
}

install_argocd() {
    local commit seeded
    commit="$(git -C "${REPO_ROOT}" rev-parse HEAD)"
    log "2/5 load balancer controller, gp3, Gitea seeded from ${commit}"
    # shellcheck disable=SC2016 # expanded by the inner bash
    helm_env EXPECT_CONTEXT="${NAME}" PREBUILD_PLATFORM=true PLATFORM_COMMIT="${commit}" \
        bash -euo pipefail -c '
        source "$1"
        bootstrap_lb_controller
        kubectl apply -f "$2/gp3-storageclass.yaml"
        bootstrap_gitea' _ "${VTT_APPLY}" "${BOOTSTRAP}" >"${WORK}/bootstrap.log" 2>&1 \
        || { tail -30 "${WORK}/bootstrap.log" >&2; die "the bootstrap failed"; }
    # A check against any other manifests would answer for a commit nobody asked about.
    seeded="$(kubectl_ -n gitea logs job/gitea-seed-platform | sed -n 's/^ *seeding commit //p')"
    [[ "${seeded}" == "${commit}" ]] || die "Gitea was seeded from '${seeded}', not from ${commit}"

    log "3/5 Argo CD"
    install_argocd_chart "${REPO_ROOT}/components.yaml" "${BOOTSTRAP}/argocd-values.yaml"
}

install_platform() {
    log "4/5 foundation plane, then the AI plane (only what the link needs is waited for)"
    kubectl_ apply -n argocd -f "${BOOTSTRAP}/root-app.yaml" >&2
    wait_for_apps 40 cert-manager grafana-admin kube-prometheus-stack loki tempo opentelemetry-collector
    kubectl_ apply -n argocd -f "${BOOTSTRAP}/ai-plane-app.yaml" >&2
    wait_for_apps 40 gateway-api-crds agentgateway-crds agentgateway agentgateway-runtime
    kubectl_ -n agentgateway rollout status deploy/agentgateway-proxy --timeout=5m >&2
    # The probe logs in with the Secret as it is now, so the pod that answers must have started from it.
    kubectl_ -n observability rollout status deploy/kube-prometheus-stack-grafana --timeout=10m >&2
}

show_platform() {
    printf '\n== Applications\n'
    kubectl_ get applications -n argocd
    printf '\n== gateway-audit-log conditions\n'
    kubectl_ get agentgatewaypolicy gateway-audit-log -n agentgateway \
        -o jsonpath='{range .status.ancestors[*].conditions[*]}{.type}={.status} {.message}{"\n"}{end}'
    printf '\n== images on the path\n'
    kubectl_ get pods -n agentgateway -o jsonpath='{range .items[*].spec.containers[*]}{.image}{"\n"}{end}'
    kubectl_ get pods -n observability -o jsonpath='{range .items[*].spec.containers[*]}{.image}{"\n"}{end}' \
        | grep -E 'grafana|loki|tempo|collector'
}

check_link() {
    log "5/5 the trace link, in a browser"
    show_platform || log "    could not print the platform's state"
    probe_ "${REPO_ROOT}/scripts/trace_link_probe.py" --evidence-dir "${EVIDENCE}" \
        || die "the trace link does not hold; see ${EVIDENCE}"
    log "    screenshots and result: ${EVIDENCE}"
    log "PASSED: the access-log line opened its trace, and the trace opened the line"
}

diagnose() {
    [[ -s "${KUBECONFIG_PATH}" ]] || return 0
    log "state of the platform when it failed:"
    show_platform || true
    printf '\n== collector\n'
    kubectl_ logs -n observability daemonset/opentelemetry-collector-agent --tail=30 || true
    printf '\n== agentgateway-proxy\n'
    kubectl_ logs -n agentgateway deploy/agentgateway-proxy --tail=30 || true
    printf '\n== pods that are not running\n'
    kubectl_ get pods -A --field-selector=status.phase!=Running,status.phase!=Succeeded || true
}

case "${1:-}" in
    run)
        preflight
        log "1/5 EKS cluster ${NAME} in ${PROFILE} ${REGION} (about 15 minutes)"
        build_cluster
        install_argocd
        install_platform
        check_link
        ;;
    down)
        teardown
        ;;
    *) usage ;;
esac
