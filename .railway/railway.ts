import {defineRailway, preserve, project, service} from "railway/iac";

// Source/branch and domains are attached by the operator to existing services.
// Never adopt this graph in production or assign secrets as build arguments.
export default defineRailway((ctx) => {
  if (!ctx.isEnvironment("staging")) throw new Error("Plotize's Railway graph is staging only");
  const stage = {
    PLOTIZE_RUNTIME_MODE: "hosted",
    PLOTIZE_API_ENVIRONMENT: "staging",
    RAILWAY_DEPLOYMENT_DRAINING_SECONDS: "35",
  };
  const replicas = {"europe-west4-drams3a": 1};
  const deploy = {
    sleepApplication: false,
    restartPolicyType: "ON_FAILURE" as const,
    restartPolicyMaxRetries: 3,
  };
  const api = service("plotize-api", {
    replicas, deploy,
    start: "python deploy/api-entrypoint.py",
    healthcheck: "/v1/ready",
    healthcheckTimeout: 45,
    env: {
      ...stage, PORT: "8000", RAILWAY_RUN_UID: "10001",
      RAILWAY_DOCKERFILE_PATH: "Dockerfile.api",
      PLOTIZE_API_DOCS_ENABLED: "false",
      PLOTIZE_STAGING_USER_IDS: preserve(),
      PLOTIZE_DATABASE_URL: preserve(),
      PLOTIZE_HOSTED_RENDER_ENABLED: preserve(),
      PLOTIZE_RENDERER_VERSION: ctx.shared.PLOTIZE_RENDERER_VERSION,
      PLOTIZE_BILLING_ENABLED: preserve(),
      PLOTIZE_BILLING_MODE: "test",
      PLOTIZE_STRIPE_SECRET_KEY: preserve(),
      PLOTIZE_STRIPE_WEBHOOK_SECRET: preserve(),
    },
  });
  const web = service("plotize-web", {
    replicas, deploy,
    start: "node server.js",
    healthcheck: "/api/ready",
    healthcheckTimeout: 45,
    env: {
      ...stage, RAILWAY_RUN_UID: "1000",
      RAILWAY_DOCKERFILE_PATH: "apps/web/Dockerfile",
      PLOTIZE_API_URL: "http://plotize-api.railway.internal:8000",
      PLOTIZE_INDEX_PUBLIC: "false",
      PLOTIZE_STAGING_USER_IDS: preserve(),
      PLOTIZE_STRIPE_WEBHOOK_INGRESS: preserve(),
    },
  });
  const renderer = (lane: "preview" | "export") => service(`plotize-${lane}`, {
    replicas, deploy,
    start: `/usr/bin/tini -- python -m datareel.api.hosted_worker --lane ${lane}`,
    env: {
      ...stage, RAILWAY_RUN_UID: "10001",
      RAILWAY_DOCKERFILE_PATH: "apps/renderer/Dockerfile",
      RAILWAY_SHM_SIZE_BYTES: "268435456",
      PLOTIZE_RENDERER_VERSION: ctx.shared.PLOTIZE_RENDERER_VERSION,
      PLOTIZE_WORKER_DATABASE_URL: preserve(),
      PLOTIZE_STORAGE_SERVICE_KEY: preserve(),
    },
  });
  const billing = service("plotize-billing", {
    replicas, deploy,
    start: "python -m datareel.api.billing_worker run",
    env: {
      ...stage, RAILWAY_RUN_UID: "10001",
      RAILWAY_DOCKERFILE_PATH: "Dockerfile.api",
      PLOTIZE_BILLING_ENABLED: preserve(),
      PLOTIZE_BILLING_MODE: "test",
      PLOTIZE_BILLING_DATABASE_URL: preserve(),
      PLOTIZE_STRIPE_SECRET_KEY: preserve(),
    },
  });
  return project(ctx.projectName ?? "plotize", {resources: [
    web, api, renderer("preview"), renderer("export"), billing,
  ]});
});
