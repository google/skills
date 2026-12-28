# Slurm and Compute Engine / Custom VM Daemon Setup

## Table of Contents

-   [1. Slurm Clusters (Cluster Director and Self-Managed)](#1-slurm-clusters-cluster-director-and-self-managed) (lines 9–234)
-   [2. Compute Engine and Custom Orchestrators](#2-compute-engine-and-custom-orchestrators) (lines 236–403)
-   [3. Teardown](#3-teardown) (lines 405–483)

## 1. Slurm Clusters (Cluster Director and Self-Managed)

### Platform Requirements and Operational Warnings

-   **Architecture & OS limit:** The Artifact Registry `.deb` package
    (`mldiagnostics-daemon`) targets `amd64` Ubuntu LTS compute nodes.
-   **Node service account & scope:** Ensure compute node VMs use a service
    account with the IAM roles in
    [APIs, IAM, and Observability Analytics](iam-log-analytics.md) and
    `--scopes=cloud-platform`.
-   **Use cluster `Prolog=` with `PrologFlags=Alloc` (NEVER `TaskProlog=`):**
    `Prolog=` runs as `root` once per allocated node before the job starts;
    `TaskProlog=` runs unprivileged per task and cannot install packages or
    manage `systemd`.
-   **Node-drain hazard:** If a Slurm prolog exits non-zero, then Slurm marks
    the allocated compute node **`DRAIN`** and blocks future jobs on that node.
    Always keep the idempotent early-exit check at the top of the script and
    validate the script on a single test node before rolling out cluster-wide.
-   **Non-retroactive:** Adding or editing a Slurm prolog affects only newly
    allocated jobs; already running jobs do not run the new prolog.
-   **Workload Monitoring:** Not supported on Slurm; Slurm supports SDK metrics,
    programmatic profiling, and on-demand and continuous profiling with the
    daemon.

### Prolog Script (`https://` + Metadata OAuth + `signed-by` Keyring)

Do **not** use bare `ar+https://` without installing
`apt-transport-artifact-registry` first (APT fails with an unsupported method
error), and do **not** use `[trusted=yes]` in production. Use standard
`https://` authenticated by using the node's metadata OAuth token and verified
with the Artifact Registry GPG signing key:

```bash
#!/bin/bash
set -euo pipefail

# Fast path: exit immediately if the daemon is already running on this node.
if systemctl is-active --quiet diagon-daemon.service; then
  exit 0
fi

# Serialize concurrent PrologFlags=Alloc executions on shared nodes using a
# root-only /run directory (avoid /var/lock -> /run/lock 1777 mode clobber and
# fs.protected_regular=2 EACCES races).
install -d -m 700 /run/mldiagnostics
exec 9>/run/mldiagnostics/prolog.lock
flock -w 120 9

# Re-check after acquiring the lock in case a concurrent allocation just finished.
if systemctl is-active --quiet diagon-daemon.service; then
  exit 0
fi

install -d -m 755 /etc/apt/auth.conf.d /usr/share/keyrings

AUTH_CONF="/etc/apt/auth.conf.d/mldiagnostics.conf"
AUTH_TMP=""
SOURCES_LIST="/etc/apt/sources.list.d/mldiagnostics-daemon.list"
KEYRING_PATH="/usr/share/keyrings/mldiagnostics-ar.gpg"
KEYRING_TMP=""
cleanup() {
  # Remove both the ephemeral OAuth token and the temporary APT source list so
  # subsequent host `apt-get update` runs do not fail with 401 Unauthorized.
  rm -f "${AUTH_CONF}" "${SOURCES_LIST}" \
    ${AUTH_TMP:+"${AUTH_TMP}"} ${KEYRING_TMP:+"${KEYRING_TMP}"}
}
trap cleanup EXIT

# Authenticate Artifact Registry APT requests using the VM service account token.
TOKEN="$(curl -fsS -H "Metadata-Flavor: Google" \
  "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token" \
  | sed -n 's/.*"access_token":"\([^"]*\)".*/\1/p')"
if [[ -z "${TOKEN}" ]]; then
  echo "Failed to fetch metadata OAuth token for Artifact Registry." >&2
  exit 1
fi

# Stage inside /etc/apt/auth.conf.d/ (mktemp creates mode 0600 without altering
# the script umask) and rename atomically on the same filesystem.
AUTH_TMP="$(mktemp /etc/apt/auth.conf.d/.mldiagnostics.conf.XXXXXX)"
printf 'machine us-central1-apt.pkg.dev login oauth2accesstoken password %s\n' "${TOKEN}" \
  > "${AUTH_TMP}"
mv -f "${AUTH_TMP}" "${AUTH_CONF}"
AUTH_TMP=""

# Atomically install the Artifact Registry APT GPG keyring on the same filesystem.
if [[ ! -s "${KEYRING_PATH}" ]]; then
  KEYRING_TMP="$(mktemp /usr/share/keyrings/.mldiagnostics-ar.gpg.XXXXXX)"
  curl -fsSL https://us-central1-apt.pkg.dev/doc/repo-signing-key.gpg \
    | gpg --batch --yes --dearmor -o "${KEYRING_TMP}"
  if [[ ! -s "${KEYRING_TMP}" ]]; then
    echo "Downloaded Artifact Registry GPG keyring is empty." >&2
    exit 1
  fi
  chmod 644 "${KEYRING_TMP}"
  mv -f "${KEYRING_TMP}" "${KEYRING_PATH}"
  KEYRING_TMP=""
fi

echo "deb [signed-by=/usr/share/keyrings/mldiagnostics-ar.gpg] https://us-central1-apt.pkg.dev/projects/hypercomputediagon-release daemon-apt main" \
  > "${SOURCES_LIST}"

# Update only the ML Diagnostics repository without wiping cached host APT
# lists, using a dpkg lock timeout and non-interactive frontend.
apt-get -o DPkg::Lock::Timeout=60 \
  -o Dir::Etc::sourcelist="sources.list.d/mldiagnostics-daemon.list" \
  -o Dir::Etc::sourceparts="-" \
  -o APT::Get::List-Cleanup="0" update
DEBIAN_FRONTEND=noninteractive apt-get -o DPkg::Lock::Timeout=60 \
  -o Dir::Etc::sourcelist="sources.list.d/mldiagnostics-daemon.list" \
  -o Dir::Etc::sourceparts="-" install -y mldiagnostics-daemon

# Create systemd unit (.deb installs binary at /usr/bin/mldiagnostics_extension).
cat << 'EOF' > /etc/systemd/system/diagon-daemon.service
[Unit]
Description=Google Cloud ML Diagnostics Daemon
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
Restart=always
RestartSec=5
ExecStart=/usr/bin/mldiagnostics_extension \
  -standalone=true \
  -channel=hypercomputecluster.googleapis.com/diagnostics \
  -alsologtostderr=true

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable --now diagon-daemon.service
# Optional (single-tenant clusters only -- disclose and confirm with the operator
# before enabling): uncommenting below makes all host systemd journals
# world-readable so non-root Slurm users can read daemon logs without sudo. On
# multi-tenant clusters, keep this commented and use `systemd-journal` group
# access or `sudo journalctl -u diagon-daemon.service` instead.
# chmod -R a+rX /var/log/journal /run/log/journal 2>/dev/null || true
```

*(Alternate transport: if nodes already have `apt-transport-artifact-registry`
installed, then you can keep a persistent
`/etc/apt/sources.list.d/mldiagnostics-daemon.list` using
`ar+https://us-central1-apt.pkg.dev/projects/hypercomputediagon-release` with
`[signed-by=/usr/share/keyrings/mldiagnostics-ar.gpg]` instead of ephemeral
OAuth credentials in `/etc/apt/auth.conf.d/mldiagnostics.conf`.)*

### Attach Prolog and Verify (After User Confirmation)

-   **Cluster Director Slurm cluster (CLI, preferred for automation):** Save the
    script above as `diagon_prolog.sh` and append it to
    `orchestrator.slurm.prologBashScripts` by using the GA `gcloud` command
    (after user confirmation; requires `roles/hypercomputecluster.editor` and is
    non-disruptive, so existing nodes stay up and new or queued jobs pick up the
    prolog). Use a custom `gcloud` list delimiter (`^@@@^`) so commas inside the
    script do not split the flag into multiple scripts (`gcloud` fetches and
    preserves existing `prologBashScripts` automatically):

    ```bash
    CLOUDSDK_METRICS_REQUEST_ATTRIBUTION="agent-skills/1.0 (skill:mldiagnostics-infra-setup)" \
    gcloud cluster-director clusters update {cluster} \
      --location={region} \
      --project={project_id} \
      --add-slurm-prolog-scripts="^@@@^$(cat diagon_prolog.sh)"
    ```

    *(Alternatives: in Cloud Console go to **Cluster Director > Clusters >
    `{cluster}` > Edit > Orchestration > Advanced orchestration settings >
    Prolog scripts (`prologBashScripts`)**, add the script, and click **Save**;
    or call `PATCH /v1/projects/{project_id}/locations/{region}/clusters/{cluster}?updateMask=orchestrator.slurm.prolog_bash_scripts`
    after a `GET` to preserve existing `prologBashScripts[]` entries.)*
-   **5,000-character prolog limit (Cluster Director):** Cluster Director
    enforces a 5,000-character limit per `prologBashScripts` entry. The bundled
    prolog script above is ~4,182 characters (leaving ~818 characters of
    headroom), so keep any custom additions compact.
-   **Self-managed Slurm cluster:** Place the script on shared storage (for
    example, `/home/slurm/diagon_prolog.sh` with `chmod 755`), add to
    `/etc/slurm/slurm.conf` on the controller:
    ```text
    Prolog=/home/slurm/diagon_prolog.sh
    PrologFlags=Alloc
    ```
    Then reload with `sudo scontrol reconfigure`.
-   **Verify with `srun` and `journalctl`:**
    ```bash
    # Confirm active service state and live -channel flag on an allocated compute node:
    srun -N 1 systemctl status diagon-daemon.service --no-pager
    srun -N 1 systemctl cat diagon-daemon.service --no-pager | grep -- -channel=

    # Inspect timestamped daemon logs on an allocated compute node (when in the
    # systemd-journal group or if the optional single-tenant journal chmod
    # above was explicitly enabled):
    srun -N 1 journalctl -u diagon-daemon.service --no-pager -n 50

    # Or run privileged journal inspection on an allocated compute node
    # (interactive --pty or ssh {compute_node}; non-interactive srun sudo
    # requires passwordless sudo on compute nodes):
    srun -N 1 --pty sudo journalctl -u diagon-daemon.service --no-pager -n 50

    # Confirm metadata.google.internal reachability and cloud-platform scope on a node:
    srun -N 1 curl -fsS -H "Metadata-Flavor: Google" \
      http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/scopes
    ```
    Confirm `systemctl status` reports `active (running)`, `systemctl cat`
    shows `-channel=hypercomputecluster.googleapis.com/diagnostics`,
    `journalctl` contains `Stream established.`,
    `Received successful DaemonRegistrationResponse from backend`, and
    recurring `Sending DaemonHeartbeatRequest` entries, metadata scopes
    include `https://www.googleapis.com/auth/cloud-platform`, and job shells
    expose `SLURM_CLUSTER_NAME`, `SLURM_JOB_ID`, `SLURM_NODELIST`, and
    `SLURM_JOB_START_TIME`.
-   **Zero-SSH, zero-sudo serial console fallback (Cluster Director OS Login):**
    On default OS Login Cluster Director Slurm nodes where `journalctl` denies
    permission (`No journal files were opened due to insufficient permissions`)
    and non-interactive `sudo` requires a password, verify daemon logs from the
    operator workstation by reading serial port output:
    ```bash
    CLOUDSDK_METRICS_REQUEST_ATTRIBUTION="agent-skills/1.0 (skill:mldiagnostics-infra-setup)" \
    gcloud compute instances get-serial-port-output {compute_node} \
      --zone={zone} --project={project_id}
    ```
    Confirm the output contains `Stream established.`,
    `Received successful DaemonRegistrationResponse from backend`, and recurring
    `Sending DaemonHeartbeatRequest` entries.

## 2. Compute Engine and Custom Orchestrators

### Access Scope and `HTTP 403 Forbidden` Troubleshooting

Every VM pulling `mldiagnostics-daemon` MUST be created with
`--scopes=cloud-platform`. Legacy default Compute Engine scopes (such as
`devstorage.read_only`) cause `HTTP 403 Forbidden` when pulling from Artifact
Registry even though the public release repositories do not require a custom
Artifact Registry IAM role.

If `HTTP 403` or connection errors persist after confirming
`--scopes=cloud-platform`, then check the following:
1.  Check VPC Service Controls audit logs: confirm
    `agentcommunication.googleapis.com` is **not** in the VPC-SC restricted
    services list (route it over `private.googleapis.com`, not
    `restricted.googleapis.com`), and verify Artifact Registry egress
    (`artifactregistry.googleapis.com`) is permitted if restricted.
2.  Check outbound HTTPS proxy settings and firewall rules for
    `us-central1-docker.pkg.dev`, `us-central1-apt.pkg.dev`, and
    `{region}-agentcommunication.googleapis.com:443`.
3.  Confirm the VM's attached service account is not disabled and holds the
    roles in [APIs, IAM, and Observability Analytics](iam-log-analytics.md).

### Recommended Default: VM Startup Script

Use an instance startup script by default to avoid VM Manager OS Policy billing,
and always link the official
[VM Manager pricing](https://cloud.google.com/compute/vm-manager/pricing) page
rather than hardcoding dollar rates.

**Container startup script (Container-Optimized OS and Linux with Docker):**
Container-Optimized OS (COS) does **not** ship the `gcloud` CLI. The script
below authenticates Docker using `docker-credential-gcr` or a metadata OAuth
token on COS, falling back to `gcloud` when installed:

```bash
#!/bin/bash
set -euo pipefail

# Container-Optimized OS mounts /root read-only; store Docker credentials under
# a writable root-only directory (or an ephemeral dir for raw OAuth tokens).
DOCKER_CFG_DIR="/var/lib/mldiagnostics-docker"
EPHEMERAL_DOCKER_CFG=""
cleanup() {
  if [[ -n "${EPHEMERAL_DOCKER_CFG}" ]]; then
    rm -rf "${EPHEMERAL_DOCKER_CFG}"
  fi
}
trap cleanup EXIT

if command -v docker-credential-gcr >/dev/null 2>&1; then
  install -d -m 700 "${DOCKER_CFG_DIR}" "${DOCKER_CFG_DIR}/.docker"
  export HOME="${DOCKER_CFG_DIR}"
  export DOCKER_CONFIG="${DOCKER_CFG_DIR}/.docker"
  docker-credential-gcr configure-docker --registries=us-central1-docker.pkg.dev
elif command -v gcloud >/dev/null 2>&1; then
  install -d -m 700 "${DOCKER_CFG_DIR}" "${DOCKER_CFG_DIR}/.docker"
  export DOCKER_CONFIG="${DOCKER_CFG_DIR}/.docker"
  gcloud auth configure-docker us-central1-docker.pkg.dev --quiet
else
  install -d -m 700 /run/mldiagnostics
  EPHEMERAL_DOCKER_CFG="$(mktemp -d /run/mldiagnostics/docker-cfg.XXXXXX)"
  chmod 700 "${EPHEMERAL_DOCKER_CFG}"
  export DOCKER_CONFIG="${EPHEMERAL_DOCKER_CFG}"
  TOKEN="$(curl -fsS -H "Metadata-Flavor: Google" \
    "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token" \
    | sed -n 's/.*"access_token":"\([^"]*\)".*/\1/p')"
  if [[ -z "${TOKEN}" ]]; then
    echo "Failed to fetch metadata OAuth token for Artifact Registry." >&2
    exit 1
  fi
  printf '%s' "${TOKEN}" | docker login -u oauth2accesstoken --password-stdin \
    https://us-central1-docker.pkg.dev
fi

docker rm -f diagon-daemon 2>/dev/null || true
docker run -d \
  --name diagon-daemon \
  --restart=always \
  --net=host \
  us-central1-docker.pkg.dev/hypercomputediagon-release/daemon-docker/mldiagnostics-daemon:latest \
  /mldiagnostics_extension_files/bin/mldiagnostics_extension \
    -standalone=true \
    -channel=hypercomputecluster.googleapis.com/diagnostics \
    -alsologtostderr=true
```

*(For Ubuntu `amd64` VMs without Docker, reuse the `https://` + metadata OAuth
token + `signed-by` `.deb` script from Section 1 as `startup-script.sh`.)*

Create a VM with the startup script (after user confirmation):

```bash
CLOUDSDK_METRICS_REQUEST_ATTRIBUTION="agent-skills/1.0 (skill:mldiagnostics-infra-setup)" \
gcloud compute instances create {vm_name} \
  --zone={zone} \
  --project={project_id} \
  --scopes=cloud-platform \
  --metadata-from-file=startup-script=startup-script.sh
```

Verify over SSH (and confirm VM OAuth scopes from an operator workstation):
```bash
# On the Compute Engine VM (confirm container health, -channel flag, all 3
# registration signatures, and recurring Sending DaemonHeartbeatRequest entries):
docker ps --filter "name=diagon-daemon"
docker inspect diagon-daemon --format '{{.Path}} {{join .Args " "}}'
docker logs -t --tail=50 diagon-daemon

# From workstation (confirm https://www.googleapis.com/auth/cloud-platform):
CLOUDSDK_METRICS_REQUEST_ATTRIBUTION="agent-skills/1.0 (skill:mldiagnostics-infra-setup)" \
gcloud compute instances describe {vm_name} \
  --zone={zone} \
  --project={project_id} \
  --format="value(serviceAccounts[0].scopes)"
```
Confirm logs contain `Stream established.`,
`Received successful DaemonRegistrationResponse from backend`, and recurring
`Sending DaemonHeartbeatRequest` entries, and `docker inspect` shows
`-channel=hypercomputecluster.googleapis.com/diagnostics`.

**Cloud TPU VM verification nuances:**

-   Cloud TPU VM SSH with IAP requires the `alpha` track:
    ```bash
    CLOUDSDK_METRICS_REQUEST_ATTRIBUTION="agent-skills/1.0 (skill:mldiagnostics-infra-setup)" \
    gcloud alpha compute tpus tpu-vm ssh {tpu_vm_name} \
      --zone={zone} \
      --project={project_id} \
      --tunnel-through-iap
    ```
-   On OS Login Cloud TPU VMs, `docker` commands typically require `sudo`
    (`sudo docker ps`, `sudo docker inspect`, `sudo docker logs`), and
    `journalctl` for `google-startup-scripts.service` may deny non-root access;
    check startup logs via Cloud Logging (`serial_port_1_output`) or serial
    console output instead.

### Escape Hatches (Non-Default Deployments)

-   **Compute Engine OS Policy Assignment:** Requires `osconfig.googleapis.com`
    and zonal policy management; incurs VM Manager charges beyond the free tier.
    Check
    [VM Manager pricing](https://cloud.google.com/compute/vm-manager/pricing)
    before enabling.
-   **Workload pod sidecar:** Use **only** when strictly **one workload pod runs
    per node** with `hostNetwork: true`. Avoid sidecars on isolated pod networks
    (for example, KubeRay with `CUSTOM` orchestrator), where pods cannot reach
    the host VM identity metadata or share node-scoped profiling ports cleanly.

### Multi-Host Run Grouping and Non-SDK Registration Context

-   **Daemon scope and non-SDK registration:** The ML Diagnostics node daemon
    (`diagon-daemon`) handles daemon registration, heartbeats, and XProf
    profiling RPCs only—it does **not** auto-discover workloads. On **Cluster
    Director Slurm** clusters, the control plane automatically creates `SLURM`
    runs for running GPU and TPU jobs when listing runs
    (`machine-learning-run list`). Workloads without the ML Diagnostics SDK on
    **Compute Engine / Custom VMs**, **self-managed Slurm**, or **CPU-only
    Cluster Director Slurm jobs** must register runs explicitly via
    `gcloud alpha mldiagnostics machine-learning-run create {run_id}
    --location={region} --project={project_id} --orchestrator=custom
    --workload-targets=...` (for `--orchestrator=slurm`, also pass required
    `--slurm-cluster-name={cluster_resource_name}` and
    `--slurm-job-id={slurm_job_id}`).
-   **Multi-host grouping:** Export a shared `RUN_WORKLOAD_ID` environment
    variable across workers when grouping multi-host VM runs; for Python SDK
    parameters, refer to the
    [ML Diagnostics SDK documentation](https://docs.cloud.google.com/tpu/docs/ml-diagnostics/sdk.md).

## 3. Teardown

Obtain explicit user confirmation before running cleanup commands. Run each
block on its labeled host:

### Slurm Controller (Cluster Director or Self-Managed)

-   **Cluster Director Slurm cluster:** Remove the prolog script by using
    `gcloud` (exact-string match against the uploaded `diagon_prolog.sh`, or
    remove it from `prologBashScripts` in Cloud Console):

    ```bash
    CLOUDSDK_METRICS_REQUEST_ATTRIBUTION="agent-skills/1.0 (skill:mldiagnostics-infra-setup)" \
    gcloud cluster-director clusters update {cluster} \
      --location={region} \
      --project={project_id} \
      --remove-slurm-prolog-scripts="^@@@^$(cat diagon_prolog.sh)"
    ```

-   **Self-managed Slurm cluster:** Remove `Prolog=` from
    `/etc/slurm/slurm.conf` and reload Slurm on the controller:

    ```bash
    sudo scontrol reconfigure
    ```

### Each Slurm Compute Node (and Ubuntu `.deb` Compute Engine VMs)

Run on each provisioned compute node (for example, by using
`ssh {compute_node}`, `pdsh`, or privileged `srun`):

```bash
sudo systemctl disable --now diagon-daemon.service
sudo rm -f /etc/systemd/system/diagon-daemon.service \
  /etc/apt/auth.conf.d/mldiagnostics.conf \
  /etc/apt/sources.list.d/mldiagnostics-daemon.list \
  /usr/share/keyrings/mldiagnostics-ar.gpg
sudo dpkg --purge mldiagnostics-daemon
sudo systemctl daemon-reload
```

### Compute Engine Container VM (Over SSH)

Run on the Compute Engine VM (for example, over SSH; Ubuntu VMs using the `.deb`
startup script should run the compute-node cleanup block above instead):

```bash
docker rm -f diagon-daemon
```

Alternatively, dispatch container removal from an operator workstation:

```bash
CLOUDSDK_METRICS_REQUEST_ATTRIBUTION="agent-skills/1.0 (skill:mldiagnostics-infra-setup)" \
gcloud compute ssh {vm_name} \
  --zone={zone} \
  --project={project_id} \
  --command="docker rm -f diagon-daemon"
```

### Operator Workstation (Compute Engine Metadata and OS Policy)

Run from an operator workstation with `gcloud` installed (Container-Optimized
OS VMs do not ship `gcloud`):

```bash
# Remove startup-script metadata:
CLOUDSDK_METRICS_REQUEST_ATTRIBUTION="agent-skills/1.0 (skill:mldiagnostics-infra-setup)" \
gcloud compute instances remove-metadata {vm_name} \
  --zone={zone} \
  --project={project_id} \
  --keys=startup-script

# Only if OS Policy Assignment was deployed:
CLOUDSDK_METRICS_REQUEST_ATTRIBUTION="agent-skills/1.0 (skill:mldiagnostics-infra-setup)" \
gcloud compute os-config os-policy-assignments delete {policy_assignment_id} \
  --location={zone} \
  --project={project_id}
```
