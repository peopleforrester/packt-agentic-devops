# shellcheck shell=bash
# ABOUTME: What every live check shares: build one throwaway EKS cluster, install Argo CD on it, wait for
# ABOUTME: Applications, and remove the cluster until AWS lists nothing. Sourced by the scripts beside it.
#
# The sourcing script sets these first, then calls build_cluster, which installs the exit handler:
#   REPO_ROOT       this checkout
#   NAME            the cluster's name. It starts with adwc-, the prefix by which
#                   scripts/provision/fleet/cleanup-log-groups.sh recognises our clusters
#   CLUSTER_DIR     the Terraform root that declares it, with the EKS module named "eks"
#   TERRAFORM_VARS  an array of -var options for that root
#   WORK            a directory that belongs to one run and is deleted once nothing is left in AWS
#   STATE           the Terraform state file, inside WORK
#   diagnose        a function that prints what a failed run leaves to read, while the cluster is up
# With REQUIRE_SYNCED=true, wait_for_apps also waits for each Application's sync status.

readonly KUBECONFIG_PATH="${WORK}/kubeconfig"
readonly POLL="${LIVE_CHECK_POLL_SECONDS:-30}"
readonly PROFILE="accen-dev"
readonly REGION="us-west-2"
readonly OWNED_TAG="kubernetes.io/cluster/${NAME}"
readonly LOG_GROUP="/aws/eks/${NAME}/cluster"

STARTED="$(date +%s)"
readonly STARTED

log() { printf '%s +%3dm %s\n' "$(date -u +%H:%M:%S)" "$(( ($(date +%s) - STARTED) / 60 ))" "$*" >&2; }
die() { log "FATAL: $*"; exit 1; }

# The host is shared: every call names its own kubeconfig, profile and Helm directories.
aws_() { aws --profile "${PROFILE}" --region "${REGION}" "$@"; }
kubectl_() { KUBECONFIG="${KUBECONFIG_PATH}" AWS_PROFILE="${PROFILE}" kubectl "$@"; }
helm_env() {
    env KUBECONFIG="${KUBECONFIG_PATH}" AWS_PROFILE="${PROFILE}" AWS_REGION="${REGION}" \
        HELM_CONFIG_HOME="${WORK}/helm/config" HELM_CACHE_HOME="${WORK}/helm/cache" \
        HELM_DATA_HOME="${WORK}/helm/data" "$@"
}
terraform_() {
    # $1 = apply|destroy, then any further options
    local action="$1"
    shift
    AWS_PROFILE="${PROFILE}" terraform -chdir="${CLUSTER_DIR}" "${action}" "$@" \
        -auto-approve -no-color -input=false -state="${STATE}" "${TERRAFORM_VARS[@]}"
}
cluster_exists() {
    local found
    found="$(aws_ eks list-clusters --query "clusters[?@=='${NAME}']" --output text)" \
        || die "could not list EKS clusters as ${PROFILE}"
    [[ -n "${found}" ]]
}

# Stops before anything is built when a tool is missing, an earlier run has not been cleaned up, or
# the cluster name is taken. Arguments: the tools the sourcing script needs besides these.
refuse_to_start_unless_clean() {
    local tool
    for tool in aws terraform helm kubectl python3 jq "$@"; do
        command -v "${tool}" >/dev/null || die "${tool} is not on PATH"
    done
    python3 -c 'import yaml' || die "python3 has no yaml module"
    [[ ! -e "${STATE}" ]] || die "an earlier run left ${STATE}; finish it with: ${0##*/} down"
    ! cluster_exists || die "cluster ${NAME} already exists in ${PROFILE} and this run did not create it"
    mkdir -p "${WORK}"
}

build_cluster() {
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

# $1 = the components.yaml that pins the chart, $2 = the values file
install_argocd_chart() {
    local chart_version
    chart_version="$(python3 -c '
import sys, yaml
components = yaml.safe_load(open(sys.argv[1]))["components"]
print(next(c["chart_version"] for c in components if c["name"] == "argo-cd"))' "$1")"
    log "    chart ${chart_version}"
    # Helm 4 waits on hooks with its watcher by default, which spent six minutes on this chart's
    # first hook on 2026-12-28. Helm 3 has the one strategy and takes a bare --wait.
    local wait_flag="--wait=legacy"
    [[ "$(helm_env helm version --short)" == v3* ]] && wait_flag="--wait"
    helm_env helm upgrade --install argo-cd argo-cd \
        --repo https://argoproj.github.io/argo-helm --version "${chart_version}" \
        --namespace argocd --create-namespace --values "$2" \
        --set crds.install=true "${wait_flag}" --timeout 10m >"${WORK}/argocd.log" 2>&1 \
        || { tail -20 "${WORK}/argocd.log" >&2; die "Argo CD did not install"; }
}

# Argo CD keeps a schema cache built before a plane's CRDs existed, and an Application it cannot diff
# stays at Unknown until the controller restarts. publisher-patches/argo-cd-controller-restart-note.patch
# gives readers this command.
restart_argocd_controller() {
    log "    $1 is stuck on a stale schema cache; restarting the Argo CD controller"
    kubectl_ -n argocd rollout restart statefulset/argo-cd-argocd-application-controller >&2
}

# Waits until each named Application has synced and is Healthy, and prints what it waits for. A sync
# whose retries ran out before a CRD or a webhook was ready is started again; Argo CD does not retry
# a failed revision by itself. Returns 1 when the minutes in $1 run out.
wait_for_apps() {
    local minutes="$1" app json phase health sync deadline restarted=""
    shift
    deadline=$(( $(date +%s) + minutes * 60 ))
    while :; do
        local waiting=()
        for app in "$@"; do
            json="$(kubectl_ get application "${app}" -n argocd -o json 2>/dev/null || printf '{}')"
            read -r phase health sync < <(jq -r '[.status.operationState.phase, .status.health.status,
                .status.sync.status] | map(. // "none") | join(" ")' <<<"${json}")
            [[ "${phase}" == Succeeded && "${health}" == Healthy ]] \
                && [[ "${REQUIRE_SYNCED:-false}" != true || "${sync}" == Synced ]] && continue
            waiting+=("${app}=${phase}/${health}/${sync}")
            if [[ "${phase}" == Failed || "${phase}" == Error ]]; then
                kubectl_ patch application "${app}" -n argocd --type merge -p "$(jq -c \
                    '{operation: {initiatedBy: {username: "live-check"}, sync: {syncOptions: (.spec.syncPolicy.syncOptions // [])}}}' \
                    <<<"${json}")" >/dev/null || log "    could not start ${app}'s sync again"
            fi
            if [[ -z "${restarted}" && "${sync}" == Unknown ]] \
                && grep -q 'unable to resolve parseableType' <<<"${json}"; then
                restarted=yes
                restart_argocd_controller "${app}" || log "    could not restart the controller"
            fi
        done
        (( ${#waiting[@]} )) || return 0
        (( $(date +%s) < deadline )) \
            || { log "not ready after ${minutes} minutes: ${waiting[*]}"; return 1; }
        log "    $(( $# - ${#waiting[@]} ))/$# ready, $(( (deadline - $(date +%s)) / 60 ))m left: ${waiting[*]}"
        sleep "${POLL}"
    done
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
    # A port-forward that a check started and an interrupt left behind.
    jobs -p | xargs -r kill 2>/dev/null
    (( rc == 0 )) || diagnose
    teardown || rc=1
    exit "${rc}"
}
