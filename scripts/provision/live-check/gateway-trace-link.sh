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
readonly KUBECONFIG_PATH="${WORK}/kubeconfig"
EVIDENCE="${LIVE_CHECK_EVIDENCE_DIR:-${REPO_ROOT}/tmp/gateway-trace-link-evidence}/$(date -u +%Y%m%dT%H%M%SZ)"
readonly EVIDENCE
readonly POLL="${LIVE_CHECK_POLL_SECONDS:-30}"

# scripts/provision/fleet/cleanup-log-groups.sh recognises our clusters by the adwc- prefix.
readonly NAME="adwc-trace-link"
readonly PROFILE="accen-dev"
readonly REGION="us-west-2"
readonly OWNED_TAG="kubernetes.io/cluster/${NAME}"
readonly LOG_GROUP="/aws/eks/${NAME}/cluster"
readonly PLAYWRIGHT="playwright==1.64.1"

STARTED="$(date +%s)"
readonly STARTED

log() { printf '%s +%3dm %s\n' "$(date -u +%H:%M:%S)" "$(( ($(date +%s) - STARTED) / 60 ))" "$*" >&2; }
die() { log "FATAL: $*"; exit 1; }

usage() {
    cat >&2 <<EOF
Usage: ${0##*/} run|down

  run    build the cluster, run the check, remove the cluster (about 75 minutes)
  down   remove the cluster of a run that was killed, from the state it left in
         ${WORK}
EOF
    exit 2
}

# The host is shared: every call names its own kubeconfig, profile and Helm directories.
aws_() { aws --profile "${PROFILE}" --region "${REGION}" "$@"; }
kubectl_() { KUBECONFIG="${KUBECONFIG_PATH}" AWS_PROFILE="${PROFILE}" kubectl "$@"; }
helm_env() {
    env KUBECONFIG="${KUBECONFIG_PATH}" AWS_PROFILE="${PROFILE}" AWS_REGION="${REGION}" \
        HELM_CONFIG_HOME="${WORK}/helm/config" HELM_CACHE_HOME="${WORK}/helm/cache" \
        HELM_DATA_HOME="${WORK}/helm/data" "$@"
}
probe_() {
    env KUBECONFIG_FILE="${KUBECONFIG_PATH}" EXPECTED_CONTEXT="${NAME}" \
        PLAYWRIGHT_BROWSERS_PATH="${WORK}/ms-playwright" \
        uv run --no-project --with requests --with "${PLAYWRIGHT}" python "$@"
}
terraform_() {
    # $1 = apply|destroy, then any further options
    local action="$1"
    shift
    terraform -chdir="${CLUSTER_DIR}" "${action}" "$@" -auto-approve -no-color -input=false \
        -state="${STATE}" -var "name=${NAME}" -var "profile=${PROFILE}" -var "region=${REGION}"
}
cluster_exists() {
    local found
    found="$(aws_ eks list-clusters --query "clusters[?@=='${NAME}']" --output text)" \
        || die "could not list EKS clusters as ${PROFILE}"
    [[ -n "${found}" ]]
}

preflight() {
    local tool
    for tool in aws terraform helm kubectl uv python3 jq; do
        command -v "${tool}" >/dev/null || die "${tool} is not on PATH"
    done
    python3 -c 'import yaml' || die "python3 has no yaml module, which ${VTT_APPLY} needs"
    [[ ! -e "${STATE}" ]] || die "an earlier run left ${STATE}; finish it with: ${0##*/} down"
    ! cluster_exists || die "cluster ${NAME} already exists in ${PROFILE} and this run did not create it"
    mkdir -p "${WORK}"
    log "checking the browser before anything is built"
    probe_ -m playwright install --only-shell chromium >"${WORK}/browser.log" 2>&1 \
        || { tail -20 "${WORK}/browser.log" >&2; die "could not download Chromium"; }
    probe_ "${REPO_ROOT}/scripts/trace_link_probe.py" --check-browser >&2 \
        || die "Chromium does not launch on this host"
}

build_cluster() {
    log "1/5 EKS cluster ${NAME} in ${PROFILE} ${REGION} (about 15 minutes)"
    trap finish EXIT
    trap 'exit 130' INT TERM HUP
    terraform -chdir="${CLUSTER_DIR}" init -input=false -no-color >"${WORK}/init.log" 2>&1 \
        || { tail -20 "${WORK}/init.log" >&2; die "terraform init failed"; }
    terraform_ apply >"${WORK}/apply.log" 2>&1 \
        || { tail -30 "${WORK}/apply.log" >&2; die "terraform apply failed"; }
    aws_ eks describe-cluster --name "${NAME}" \
        --query cluster.resourcesVpcConfig.vpcId --output text >"${WORK}/vpc-id"

    aws_ eks update-kubeconfig --name "${NAME}" --kubeconfig "${KUBECONFIG_PATH}" >/dev/null
    local server expect
    server="$(kubectl_ config view --minify -o jsonpath='{.clusters[0].cluster.server}')"
    expect="$(aws_ eks describe-cluster --name "${NAME}" --query cluster.endpoint --output text)"
    [[ -n "${server}" && "${server}" == "${expect}" ]] || die "the kubeconfig does not point at ${NAME}"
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

    local chart_version
    chart_version="$(python3 -c '
import sys, yaml
components = yaml.safe_load(open(sys.argv[1]))["components"]
print(next(c["chart_version"] for c in components if c["name"] == "argo-cd"))' "${REPO_ROOT}/components.yaml")"
    log "3/5 Argo CD ${chart_version}"
    # Helm 4 waits on hooks with its watcher by default, which spent six minutes on this chart's
    # first hook on 2026-12-28. Helm 3 has the one strategy and takes a bare --wait.
    local wait_flag="--wait=legacy"
    [[ "$(helm version --short)" == v3* ]] && wait_flag="--wait"
    helm_env helm upgrade --install argo-cd argo-cd \
        --repo https://argoproj.github.io/argo-helm --version "${chart_version}" \
        --namespace argocd --create-namespace --values "${BOOTSTRAP}/argocd-values.yaml" \
        --set crds.install=true "${wait_flag}" --timeout 10m >"${WORK}/argocd.log" 2>&1 \
        || { tail -20 "${WORK}/argocd.log" >&2; die "Argo CD did not install"; }
}

# Waits until each named Application has synced and is Healthy, and prints what it waits for. A sync
# whose retries ran out before a CRD or a webhook was ready is started again; Argo CD does not retry
# a failed revision by itself.
wait_for_apps() {
    local minutes="$1" app json phase health deadline
    shift
    deadline=$(( $(date +%s) + minutes * 60 ))
    while :; do
        local waiting=()
        for app in "$@"; do
            json="$(kubectl_ get application "${app}" -n argocd -o json 2>/dev/null || printf '{}')"
            phase="$(jq -r '.status.operationState.phase // "none"' <<<"${json}")"
            health="$(jq -r '.status.health.status // "none"' <<<"${json}")"
            [[ "${phase}" == Succeeded && "${health}" == Healthy ]] && continue
            waiting+=("${app}=${phase}/${health}")
            if [[ "${phase}" == Failed || "${phase}" == Error ]]; then
                kubectl_ patch application "${app}" -n argocd --type merge -p "$(jq -c \
                    '{operation: {initiatedBy: {username: "live-check"}, sync: {syncOptions: (.spec.syncPolicy.syncOptions // [])}}}' \
                    <<<"${json}")" >/dev/null || log "    could not start ${app}'s sync again"
            fi
        done
        (( ${#waiting[@]} )) || return 0
        (( $(date +%s) < deadline )) || die "not ready after ${minutes} minutes: ${waiting[*]}"
        log "    $(( $# - ${#waiting[@]} ))/$# ready, $(( (deadline - $(date +%s)) / 60 ))m left: ${waiting[*]}"
        sleep "${POLL}"
    done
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

load_balancers() {
    aws_ elbv2 describe-load-balancers --output text \
        --query "LoadBalancers[?VpcId=='$1'].LoadBalancerArn"
}

# The load balancer controller made these, so Terraform does not know them, and they hold the VPC.
# Argo CD is stopped first or it would put the Gateways straight back.
release_load_balancers() {
    local vpc="$1" arns i
    if [[ -s "${KUBECONFIG_PATH}" ]]; then
        kubectl_ -n argocd scale statefulset --replicas=0 \
            -l app.kubernetes.io/component=application-controller || true
        kubectl_ delete gateways.gateway.networking.k8s.io -A --all --timeout=2m || true
        kubectl_ delete ingress -A --all --timeout=2m || true
    fi
    for (( i = 0; i < 20; i++ )); do
        arns="$(load_balancers "${vpc}")" || return 1
        [[ -n "${arns}" ]] || return 0
        log "    waiting for the controller to remove $(wc -w <<<"${arns}") load balancer(s)"
        sleep "${POLL}"
    done
    local arn
    for arn in ${arns}; do
        aws_ elbv2 delete-load-balancer --load-balancer-arn "${arn}" || true
    done
}

# Security groups the controller made in this cluster's own VPC, which block its deletion. They can
# go only after the nodes and the node group's rules that refer to them.
delete_controller_groups() {
    local vpc="$1" group
    for group in $(aws_ ec2 describe-security-groups --output text \
        --filters "Name=vpc-id,Values=${vpc}" "Name=tag:elbv2.k8s.aws/cluster,Values=${NAME}" \
        --query 'SecurityGroups[].GroupId'); do
        aws_ ec2 delete-security-group --group-id "${group}" || true
    done
}

owned_volumes() {
    aws_ ec2 describe-volumes --filters "Name=tag:${OWNED_TAG},Values=owned" \
        --query 'Volumes[].VolumeId' --output text
}

log_group() {
    aws_ logs describe-log-groups --log-group-name-prefix "${LOG_GROUP}" \
        --query "logGroups[?logGroupName=='${LOG_GROUP}'].logGroupName" --output text
}

# Prints what is left. An AWS call that fails is a failure here, never an empty answer.
leftovers() {
    local clusters volumes groups resources lbs=""
    clusters="$(aws_ eks list-clusters --query "clusters[?@=='${NAME}']" --output text)" || return 1
    volumes="$(owned_volumes)" || return 1
    groups="$(log_group)" || return 1
    resources="$(terraform -chdir="${CLUSTER_DIR}" state list -state="${STATE}")" || return 1
    [[ ! -s "${WORK}/vpc-id" ]] || lbs="$(load_balancers "$(<"${WORK}/vpc-id")")" || return 1
    printf '%s\n' "${clusters}" "${volumes}" "${groups}" "${resources}" "${lbs}" | sed '/^$/d'
}

teardown() {
    [[ -e "${STATE}" ]] || { log "no Terraform state in ${WORK}: nothing was created"; rm -rf "${WORK}"; return 0; }
    log "removing ${NAME} (about 15 minutes)"
    local vpc="" volume left
    [[ ! -s "${WORK}/vpc-id" ]] || vpc="$(<"${WORK}/vpc-id")"
    [[ -z "${vpc}" ]] || release_load_balancers "${vpc}" || log "    could not list the load balancers"
    # The cluster goes first, then the controller's security groups, then the rest. In one destroy the
    # groups held the VPC on 2026-12-28, and Terraform retried it for 20 minutes before it gave up.
    if [[ -n "${vpc}" ]]; then
        terraform_ destroy -target=module.eks >"${WORK}/destroy.log" 2>&1 \
            || log "    the cluster's own destroy stopped; the full destroy tries again"
        delete_controller_groups "${vpc}"
    fi
    if ! terraform_ destroy >>"${WORK}/destroy.log" 2>&1; then
        log "    the full destroy stopped; clearing the controller's security groups and trying again"
        [[ -z "${vpc}" ]] || delete_controller_groups "${vpc}"
        terraform_ destroy >>"${WORK}/destroy.log" 2>&1 || tail -20 "${WORK}/destroy.log" >&2
    fi
    # Volumes of the PersistentVolumeClaims, and the control-plane log group, outlive the cluster.
    if ! cluster_exists; then
        for volume in $(owned_volumes); do
            log "    deleting volume ${volume}"
            aws_ ec2 delete-volume --volume-id "${volume}" || true
        done
        if [[ -n "$(log_group)" ]]; then
            log "    deleting log group ${LOG_GROUP}"
            aws_ logs delete-log-group --log-group-name "${LOG_GROUP}" || true
        fi
    fi
    left="$(leftovers)" || { log "STILL THERE? AWS did not answer. Run: $0 down"; return 1; }
    if [[ -n "${left}" ]]; then
        log "STILL THERE, run: $0 down"
        printf '%s\n' "${left}" >&2
        return 1
    fi
    log "REMOVED: AWS lists no cluster, load balancer, volume or log group, and the state is empty"
    rm -rf "${WORK}"
}

finish() {
    local rc=$?
    trap - EXIT
    trap '' INT TERM HUP
    set +e
    (( rc == 0 )) || diagnose
    teardown || rc=1
    exit "${rc}"
}

case "${1:-}" in
    run)
        preflight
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
