# 1-foundation: the cloud-native foundation plane

Built in Module 1. One directory per component, each with an ArgoCD `application.yaml` (Helm- or manifest-sourced, pinned) and any raw manifests under `manifests/`.

What lands here: Backstage, the Argo stack (Workflows, Events, Rollouts), the observability plane (OpenTelemetry, Prometheus, Grafana, Loki, Tempo), cert-manager, Kyverno, External Secrets with OpenBao, KEDA, the AWS Load Balancer Controller, and the AWS EBS CSI driver.

Applied via the foundation App-of-Apps at `../0-bootstrap/root-app.yaml`. ArgoCD sync-wave annotations order the rollout: cert-manager first, Backstage last.

## If Kyverno's policy reports stop

Kyverno v1.19.0, the version pinned here, can stop writing policy reports and log nothing. Each controller that writes them keeps a watch open to count them. When the Kubernetes API server ends that watch for good, the controller drops every report until it restarts ([kyverno#17084](https://github.com/kyverno/kyverno/issues/17084)). Admission is not affected: a policy set to Enforce still denies.

The fix is in v1.20.0 and in the v1.19.3 release candidates, and not in v1.19.2. Stay off v1.20 until the policies here are migrated: it no longer runs a `ClusterPolicy`, and it denies creating one ([Kyverno's chart README](https://github.com/kyverno/kyverno/blob/v1.20.0/charts/kyverno/README.md#legacy-policy-resources-gate)).

List what the reports in a namespace cover, here `kagent`:

```bash
kubectl get policyreport -n kagent -o json | jq -r '.items[].scope | "\(.kind) \(.name)"'
```

If a resource that has been there for several minutes is missing, restart the reports controller. It scans everything again when it starts:

```bash
kubectl -n kyverno delete pod -l app.kubernetes.io/component=reports-controller
```

The `block-argocd-drift` policy is checked only at admission, so the admission controller writes its reports and has a watch of its own. If a direct change to an Argo CD resource leaves no report, restart that one too:

```bash
kubectl -n kyverno delete pod -l app.kubernetes.io/component=admission-controller
```

It runs one replica here, and requests its webhooks cover can be refused for the seconds it takes to come back. Changes made while its reports were stopped stay unreported.

Both commands act on the cluster directly. They change nothing Git declares, because the Deployment makes the pod again, but the GitOps rules in `AGENTS.md` do not list them as an exception. An agent asks the operator before running either. Point `kubectl` at the platform's cluster first, with `KUBECONFIG` set on the command.
