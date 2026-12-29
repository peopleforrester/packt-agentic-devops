# Bootstrap

How the cluster goes from empty to `checkpoint/module-0-start` (ArgoCD installed, nothing else synced), then to the foundation plane.

## 1. Install ArgoCD (the one allowed direct install)

ArgoCD is installed via its Helm chart, pinned to the version in `versions.lock.md`. This is the bootstrap exception to the GitOps rule: everything after this flows through ArgoCD.

```bash
helm install argo-cd argo-cd \
  --repo https://argoproj.github.io/argo-helm \
  --version 10.8.4 \
  --namespace argocd --create-namespace \
  --values argocd-values.yaml \
  --set crds.install=true
```

`argocd-values.yaml` (in this directory) adds a health check for the KServe
InferenceService so a serving model reads Healthy rather than Progressing (see the file for
why). Run this from the bootstrap directory, or point `--values` at the file's full path.

The chart and ArgoCD CRDs install cleanly client-side at this size. For the ApplicationSet and Argo Workflows CRDs later, use server-side apply.

## 2. Apply the plane App-of-Apps (one per module)

The platform is a plane-of-apps: one App-of-Apps per plane, applied at the start of its
module, so each module shows GitOps doing the work.

- `root-app.yaml` (`platform-foundation`): the foundation plane, applied in Module 1.
- `ai-plane-app.yaml` (`platform-ai-plane`): the AI plane, applied in Module 2.
- `self-service-app.yaml` (`platform-self-service`): the self-service ApplicationSet, applied in Module 3.

Each points ArgoCD at its plane directory and recurses for the per-component Application
manifests. All require the repo reachable by ArgoCD over Git (the `repoURL`, set to the
public repo). Until the repo is public, use the dev path below.

If, after applying `ai-plane-app.yaml`, some Applications sit at sync status `Unknown` with a
condition reading `unable to resolve parseableType for GroupVersionKind`, the application
controller is still diffing against a schema cache built before the AI plane's CRDs existed. A hard
refresh does not clear it. Restart the controller to rebuild the cache.

```bash
kubectl -n argocd rollout restart statefulset/argo-cd-argocd-application-controller
```

On a fresh cluster this hit `InferenceService`, `Agent` and `AgentgatewayBackend` and cleared within
a minute of the restart. That cluster ran the publisher's repository, which pins Argo CD v3.4.4. The
v3.5.2 pinned here raises the same error and reloads the schema on a CRD change the same way.

Two paths.

Production path (App-of-Apps from Git): apply the plane app for the module, e.g.
`kubectl apply -n argocd -f platform/0-bootstrap/root-app.yaml` for Module 1.

Dev validation path (no Git remote needed): the per-component Applications under `platform/1-foundation/<name>/application.yaml` are Helm-sourced, so each pulls its chart straight from the upstream Helm repo. Apply them directly into the `argocd` namespace:

```bash
kubectl apply -n argocd -f platform/1-foundation/cert-manager/application.yaml
# ...and the rest, or: kubectl apply -n argocd --recursive -f platform/1-foundation/
```

ArgoCD then syncs each component from its pinned Helm chart. Sync waves order the rollout.

## Sync waves

- Wave 0: cert-manager (issues webhook certs others depend on).
- Wave 1: secrets and policy tooling (external-secrets, openbao, kyverno), and the AWS Load Balancer
  Controller, whose webhook certificate cert-manager issues.
- Wave 2: scaling and delivery extensions (keda, argo-rollouts), then observability.
- Later waves: Backstage last.

## Checkpoint

After ArgoCD is installed and before any foundation sync, tag `checkpoint/module-0-start`.
