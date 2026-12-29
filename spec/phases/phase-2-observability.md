# Phase 2: Observability plane (Module 1, budget 20 min)

**Goal:** The observability stack synced and collecting: metrics, logs, traces, and the OpenTelemetry pipeline.

**Inputs:** Phase 1 complete (ArgoCD, cert-manager, gp3 StorageClass). cert-manager is required before the OpenTelemetry Operator webhooks.

**Outputs:**
- kube-prometheus-stack (chart 90.0.0, app operator v0.93.1) synced with the Prometheus, Grafana and Alertmanager versions the chart bundles, Prometheus and Alertmanager on gp3 PVCs
- Loki (chart 18.12.1, app 3.7.7) in monolithic mode, from the grafana-community repo
- Tempo (single-binary chart 1.25.0, app 2.9.0) on port 3200
- OpenTelemetry Collector (chart 0.172.1, app 0.159.0) as a daemonset plus a deployment gateway, and the OpenTelemetry Operator (chart 0.122.0, app 0.158.0)

**Test criteria (tests/test_phase_2_observability.py):**
- The observability Applications are Synced and Healthy
- Prometheus and Alertmanager PVCs are Bound
- Grafana is reachable, has Loki and Tempo datasources (Tempo on 3200), and can query both
- The OpenTelemetry Collector daemonset has a pod Ready on each node
- A test trace sent via OTLP appears in Tempo

**Completion promise:** `<promise>PHASE2_DONE</promise>`

**Key decisions:**
- Use the grafana-community Helm repo for Loki and Tempo; the old grafana repo charts are frozen for Enterprise.
- Apply kube-prometheus-stack operator CRDs server-side before the release; Helm does not upgrade these CRDs and they exceed the client-side annotation limit.
- Disable the kubeScheduler, kubeControllerManager, and kubeEtcd scrape targets; the EKS control plane is managed and not scrapable.
- Give Grafana's admin login its own Secret, generated once by External Secrets (`grafana-admin`), and name it in `grafana.admin.existingSecret`. Left to itself the chart generates a password on every Argo CD render, which rewrites the login and restarts Grafana.
- Set `grafana.grafana.ini.plugins.preinstall_auto_update` to `false`. Grafana updates its bundled plugins at startup, the chart gives it a read-only root filesystem, and the failed update leaves Loki, Tempo and Prometheus with no plugin while the pod stays Ready.
- The OpenTelemetry Collector chart has no default mode or image repository; set both explicitly. OpenTelemetry is CNCF Graduated (May 2026).
- Loki monolithic for the demo; Simple Scalable is deprecated. Object storage (S3), not the bundled MinIO.

**Stop here.** Output the completion promise and wait. The presenter walks the trace landing in Tempo.
