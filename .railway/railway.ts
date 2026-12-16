// ABOUTME: Railway Infrastructure as Code for the whole "ai-enhanced devops" project, which this repo owns.
// ABOUTME: Carries the settings of the per-service railway.json files; variables stay on Railway, unmanaged.

import { defineRailway, project, service, volume } from "railway/iac";

// One file for the whole project, so it exports no `partial`: this repo owns all three services
// (issue #49, and question 329 in railway-management for ai-enhanced-devops-website), and Railway
// does not mix a whole-project file with partials in one environment. A whole-project file deletes
// what it leaves out on apply, so every service, volume and custom domain that exists is declared
// here even where nothing about it changes. Nothing is applied before `railway config plan` reports
// zero changes; scripts/provision/railway-iac-migration.md holds the order of work.
export default defineRailway(() => {
  // The claim pool's SQLite database lives here (DATABASE_PATH=/data/pool.db).
  const provisioningVolume = volume("packt-provisioning-volume");

  // The router's live Caddyfile lives here; routes-reload.sh writes it and entrypoint.sh seeds it.
  const routerVolume = volume("packt-router-volume");

  // Deployed with `railway up` from scripts/provision/distribution, so the file declares no source.
  // Settings from scripts/provision/distribution/railway.json.
  const provisioning = service("packt-provisioning", {
    build: { builder: "RAILPACK" },
    deploy: {
      startCommand: "gunicorn app:app --bind 0.0.0.0:$PORT --workers 1 --threads 4",
      healthcheckPath: "/healthz",
      healthcheckTimeout: 30,
      restartPolicyType: "ON_FAILURE",
      restartPolicyMaxRetries: 5,
    },
    // gunicorn binds $PORT. 8080 is the SDK's default domain port; the plan shows whether the live
    // domain targets the same port.
    domains: [{ domain: "packt.ai-enhanced-devops.com", port: 8080 }],
    volumeMounts: { "/data": provisioningVolume },
  });

  // Deployed with `railway up` from scripts/provision/router, so the file declares no source.
  // Settings from scripts/provision/router/railway.json. The wildcard domain must never be removed
  // and re-added: a re-added domain needs fresh DNS validation for every student hostname.
  const router = service("packt-router", {
    build: { builder: "DOCKERFILE", dockerfilePath: "Dockerfile" },
    deploy: {
      restartPolicyType: "ON_FAILURE",
      restartPolicyMaxRetries: 10,
    },
    // Caddy listens on {$PORT:8080} (router/Caddyfile.tmpl).
    domains: [{ domain: "*.packt.ai-enhanced-devops.com", port: 8080 }],
    volumeMounts: { "/config": routerVolume },
  });

  // Kept on purpose although its last deploy failed (railway-management's keep list). Its
  // railway.json is in the archived ai-enhanced-devops-website repo and is carried here once read.
  const website = service("ai-enhanced-devops-website");

  return project("ai-enhanced devops", {
    // Variables are never read or written by this file (the fleet's `--variables=unmanaged`), so no
    // secret enters Git.
    variables: { managed: false },
    resources: [provisioning, router, website, provisioningVolume, routerVolume],
  });
});
