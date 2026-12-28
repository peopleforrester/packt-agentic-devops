# Phase 3: Developer portal (Module 1, budget 15 min)

**Goal:** Backstage up with a populated catalog, plus the scaling and delivery extensions. End of Module 1: a working IDP.

**Inputs:** Phases 1 and 2 complete. A pre-built Backstage image (Backstage is never built from source live).

**Outputs:**
- Backstage (chart 2.10.0, app 1.51.2) deployed from the pre-built image, catalog populated, TechDocs rendering, the ArgoCD plugin showing live sync state
- KEDA (chart 2.20.2, app 2.20.2) for event-driven pod autoscaling
- Argo Workflows (chart 2.0.4, app v4.1.2), Argo Events (chart 2.4.27, app v1.9.11), Argo Rollouts (chart 2.43.0, app v1.10.0)
- Backstage backed by PostgreSQL

**Test criteria (tests/test_phase_3_portal.py):**
- The backstage, keda, argo-workflows, argo-events, argo-rollouts Applications are Synced and Healthy
- Backstage answers on its service and the catalog returns at least one entity
- The ArgoCD plugin in Backstage returns live Application status
- KEDA, Argo Workflows, Argo Events, and Argo Rollouts CRDs are established

**Completion promise:** `<promise>PHASE3_DONE</promise>`

**Key decisions:**
- Backstage uses the New Frontend System (default since v1.49.0) and the new backend system; deploy a custom pre-built image, not the chart's demo image.
- Scaffolder templates are `scaffolder.backstage.io/v1beta3` with Nunjucks; the GitHub auth backend module is `@backstage/plugin-auth-backend-module-github-provider`. Presenter cluster uses real GitHub OAuth; attendee clusters use guest auth with the OAuth wiring present but commented.
- Argo Workflows full CRDs install server-side (they exceed the client-side annotation limit). Argo Events needs an explicit JetStream EventBus, not the deprecated STAN.
- KEDA is pod autoscaling, distinct from node provisioning.

**Stop here.** Output the completion promise and wait. The presenter shows the working IDP: portal, catalog, live ArgoCD state.
