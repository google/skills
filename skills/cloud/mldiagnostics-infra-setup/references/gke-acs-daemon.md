# GKE and Self-Managed Kubernetes Daemon Setup

## Table of Contents

-   [1. Platform Requirements and Hard Limits](#1-platform-requirements-and-hard-limits) (lines 12–42)
-   [2. Deploy the Diagon DaemonSet (Preview)](#2-deploy-the-diagon-daemonset-preview) (lines 44–116)
-   [3. Verify Rollout and Control-Plane Heartbeats](#3-verify-rollout-and-control-plane-heartbeats) (lines 118–161)
-   [4. Managed ML Diagnostics Operator and Webhook (GKE Beta)](#4-managed-ml-diagnostics-operator-and-webhook-gke-beta) (lines 163–206)
-   [5. Manual Helm Installation (Earlier GKE Versions and Self-Managed Kubernetes)](#5-manual-helm-installation-earlier-gke-versions-and-self-managed-kubernetes) (lines 208–257)
-   [6. Teardown](#6-teardown) (lines 259–279)

## 1. Platform Requirements and Hard Limits

Verify these platform constraints before deploying on Kubernetes:

-   **Zero-setup GKE Workload Monitoring (`1.36.4-gke.1247000+`):** Automatic
    Workload Monitoring and system metrics for GKE `Job` and `JobSet` workloads
    are enabled by default on GKE `1.36.4-gke.1247000` and later. No DaemonSet,
    operator, or webhook setup is required unless you also need SDK metrics,
    programmatic profiling, on-demand/continuous profiling, or automatic profile
    capture.
-   **GKE Standard only (Autopilot unsupported):** The Preview DaemonSet
    requires `securityContext.privileged: true` and `hostNetwork: true` to
    collect host GPU/TPU diagnostics and profiling metrics. GKE Autopilot
    rejects privileged host-network DaemonSets.
-   **Same-project cluster:** Deploy the GKE cluster in the same Google Cloud
    project `{project_id}` where ML Diagnostics runs are recorded.
-   **Node pool SA vs. Workload Identity Federation (WIF) least privilege:**
    -   `diagon-daemon` runs with `hostNetwork: true` and needs only
        `--scopes=cloud-platform` on nodes to pull the container image. Do
        **not** grant the four workload write IAM roles to the GKE node pool SA
        solely for `diagon-daemon`.
    -   Grant `roles/hypercomputecluster.editor`, `roles/logging.logWriter`,
        `roles/storage.objectUser`, and `roles/storage.bucketViewer` to the
        **workload's WIF Google Service Account** (bound with
        `roles/iam.workloadIdentityUser`). Grant those roles to the GKE node
        pool's Compute Engine service account **only** if your **workload pods
        themselves** run with `hostNetwork: true` (since host-network pods
        bypass the GKE metadata server and use the node SA).
-   **Self-managed Kubernetes:** Supports on-demand and continuous profiling by
    using the DaemonSet, plus SDK metrics with a manually installed webhook.
    Automatic Workload Monitoring is GKE-only.

## 2. Deploy the Diagon DaemonSet (Preview)

This manifest follows the official
[GKE ML Diagnostics configuration guide](https://docs.cloud.google.com/tpu/docs/ml-diagnostics/gke.md.txt)
(`#deploy-daemonset`).

1.  **Create the `diagon` namespace and ServiceAccount** (only after user
    confirmation). If the cluster enforces Kubernetes Pod Security Standards
    (PSS), then label the namespace `privileged`:

    ```bash
    kubectl create namespace diagon --dry-run=client -o yaml | kubectl apply -f -
    kubectl create serviceaccount {service_account_name} -n diagon --dry-run=client -o yaml | kubectl apply -f -

    # Only when Pod Security Admission enforces restricted/baseline policies:
    kubectl label namespace diagon \
      pod-security.kubernetes.io/enforce=privileged --overwrite
    ```

2.  **Save `diagon-daemonset.yaml`** (replace `{service_account_name}`):

    ```yaml
    # diagon-daemonset.yaml
    apiVersion: apps/v1
    kind: DaemonSet
    metadata:
      name: diagon-daemon
      namespace: diagon
      labels:
        app.kubernetes.io/name: diagon-daemon
        app.kubernetes.io/part-of: diagon
    spec:
      selector:
        matchLabels:
          name: diagon-daemon
      template:
        metadata:
          labels:
            name: diagon-daemon
        spec:
          hostNetwork: true
          dnsPolicy: ClusterFirstWithHostNet
          serviceAccountName: {service_account_name}
          terminationGracePeriodSeconds: 30
          tolerations:
          - operator: Exists
            effect: NoSchedule
          - operator: Exists
            effect: NoExecute
          containers:
          - name: diagon-daemon
            image: us-central1-docker.pkg.dev/hypercomputediagon-release/daemon-docker/mldiagnostics-daemon:latest
            imagePullPolicy: Always
            command:
            - /mldiagnostics_extension_files/bin/mldiagnostics_extension
            - -standalone=true
            - -channel=hypercomputecluster.googleapis.com/diagnostics
            - -alsologtostderr=true
            securityContext:
              privileged: true
            resources:
              requests:
                cpu: 10m
                memory: 32Mi
              limits:
                memory: 256Mi  # No CPU limit.
    ```

3.  **Ask for explicit user confirmation before applying, and include Section 6 teardown commands in any GKE onboarding plan:**

    ```bash
    kubectl apply -f diagon-daemonset.yaml
    ```

## 3. Verify Rollout and Control-Plane Heartbeats

Confirm pods are scheduled across GPU/TPU worker nodes and actively sending
heartbeats (heartbeats repeat roughly every minute):

```bash
kubectl rollout status daemonset/diagon-daemon -n diagon
kubectl get pods -n diagon -l name=diagon-daemon -o wide
kubectl logs -n diagon -l name=diagon-daemon --timestamps --tail=50
```

Confirm logs show all three registration signatures and recurring
`Sending DaemonHeartbeatRequest` entries:

```text
Stream established.
Received successful DaemonRegistrationResponse from backend
Sending DaemonHeartbeatRequest
```

If pods show `ImagePullBackOff` (`403`), fail registration, or stop sending
heartbeats, then confirm the live `-channel` flag and node pool `cloud-platform`
scope:

```bash
# Confirm -channel=hypercomputecluster.googleapis.com/diagnostics is set
# (omitting -channel prevents production registration):
kubectl get daemonset diagon-daemon -n diagon \
  -o jsonpath='{.spec.template.spec.containers[0].command}{"\n"}'

# Confirm the node pool has https://www.googleapis.com/auth/cloud-platform:
CLOUDSDK_METRICS_REQUEST_ATTRIBUTION="agent-skills/1.0 (skill:mldiagnostics-infra-setup)" \
gcloud container node-pools describe {node_pool} \
  --cluster={cluster} \
  --location={cluster_location} \
  --project={project_id} \
  --format="value(config.oauthScopes)"
```

If `-channel` and `--scopes=cloud-platform` are valid, then verify node-level
`metadata.google.internal` reachability, outbound HTTPS (`443`) to
`{region}-agentcommunication.googleapis.com` over `private.googleapis.com`, and
VPC-SC audit logs for denied daemon registration requests (see
[APIs, IAM, and Observability Analytics](iam-log-analytics.md) Section 2).

## 4. Managed ML Diagnostics Operator and Webhook (GKE Beta)

On GKE Standard clusters running versions later than `1.35.0-gke.3065000`, you
can enable the managed ML Diagnostics operator and webhook with a single
command (after user confirmation):

```bash
# New GKE cluster:
CLOUDSDK_METRICS_REQUEST_ATTRIBUTION="agent-skills/1.0 (skill:mldiagnostics-infra-setup)" \
gcloud beta container clusters create {cluster} \
  --enable-managed-mldiagnostics \
  --location={cluster_location} \
  --project={project_id}

# Existing GKE cluster:
CLOUDSDK_METRICS_REQUEST_ATTRIBUTION="agent-skills/1.0 (skill:mldiagnostics-infra-setup)" \
gcloud beta container clusters update {cluster} \
  --enable-managed-mldiagnostics \
  --location={cluster_location} \
  --project={project_id}
```

*(Pass either the cluster's region or compute zone for `{cluster_location}`. For
Terraform-managed clusters, see the
[GKE configuration guide](https://docs.cloud.google.com/tpu/docs/ml-diagnostics/gke.md.txt#setup-gcloud)
for `managed_machine_learning_diagnostics_config` on `google-beta >= 7.28.0`.)*

-   **Coexistence:** Per the official GKE guide, you do **not** need to remove
    the operator and webhook when deploying the DaemonSet. The operator serves
    as a fallback path for on-demand capture, and the webhook remains required
    when workloads use the Python ML Diagnostics SDK.
-   **Namespace-level webhook activation:** To trigger `injection-webhook`
    metadata injection for all `JobSet`, `LeaderWorkerSet`, and `RayJob`
    workloads in a namespace without editing individual workload manifests,
    label the namespace (after user confirmation):

    ```bash
    kubectl label namespace {namespace} managed-mldiagnostics-gke=true
    ```

-   **SDK parameters and workload manifests:** Out of scope for infrastructure
    setup; refer users to the
    [ML Diagnostics SDK documentation](https://docs.cloud.google.com/tpu/docs/ml-diagnostics/sdk.md.txt)
    and [GKE configuration guide](https://docs.cloud.google.com/tpu/docs/ml-diagnostics/gke.md.txt).

## 5. Manual Helm Installation (Earlier GKE Versions and Self-Managed Kubernetes)

For GKE Standard clusters earlier than `1.35.0-gke.3065000` or self-managed
Kubernetes clusters, install `cert-manager`, `mldiagnostics-injection-webhook`,
and `mldiagnostics-connection-operator` manually with Helm (obtain explicit user
confirmation before installing):

1.  **Install `cert-manager` (prerequisite for `injection-webhook`):**

    ```bash
    helm repo add jetstack https://charts.jetstack.io
    helm repo update

    helm install cert-manager jetstack/cert-manager \
      --namespace cert-manager \
      --create-namespace \
      --version v1.13.0 \
      --set installCRDs=true \
      --set global.leaderElection.namespace=cert-manager \
      --timeout 10m
    ```

2.  **Install `mldiagnostics-injection-webhook` (SDK metadata injection):**

    ```bash
    helm upgrade --install mldiagnostics-injection-webhook \
      --namespace=gke-mldiagnostics \
      --create-namespace \
      --version 0.26.0 \
      oci://us-docker.pkg.dev/ai-on-gke/mldiagnostics-webhook-and-operator-helm/mldiagnostics-injection-webhook
    ```

3.  **Install `mldiagnostics-connection-operator` (on-demand profiling):**

    ```bash
    # For JAX 0.8.x (requires --disable-hostname-override controller arg):
    helm upgrade --install mldiagnostics-connection-operator \
      --namespace=gke-mldiagnostics \
      --create-namespace \
      --version 0.24.0 \
      oci://us-docker.pkg.dev/ai-on-gke/mldiagnostics-webhook-and-operator-helm/mldiagnostics-connection-operator \
      --set 'mldiagnosticsConnectionOperator.controller.args={--metrics-bind-address=:8443,--health-probe-bind-address=:8081,--sidecar-timeout=65m,--disable-hostname-override}'

    # For JAX 0.9.x+:
    helm upgrade --install mldiagnostics-connection-operator \
      --namespace=gke-mldiagnostics \
      --create-namespace \
      --version 0.24.0 \
      oci://us-docker.pkg.dev/ai-on-gke/mldiagnostics-webhook-and-operator-helm/mldiagnostics-connection-operator
    ```

## 6. Teardown

Obtain explicit user confirmation before removing cluster resources:

```bash
# Remove the Preview DaemonSet (and dedicated namespace if unused by other apps)
kubectl delete -f diagon-daemonset.yaml
kubectl delete namespace diagon

# Disable GKE Managed ML Diagnostics (only if enabled)
CLOUDSDK_METRICS_REQUEST_ATTRIBUTION="agent-skills/1.0 (skill:mldiagnostics-infra-setup)" \
gcloud beta container clusters update {cluster} \
  --no-enable-managed-mldiagnostics \
  --location={cluster_location} \
  --project={project_id}

# Remove manually installed Helm charts (only if installed in Section 5;
# keep cert-manager if other cluster workloads depend on it)
helm uninstall mldiagnostics-connection-operator -n gke-mldiagnostics
helm uninstall mldiagnostics-injection-webhook -n gke-mldiagnostics
```
