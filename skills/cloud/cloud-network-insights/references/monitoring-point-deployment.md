# Monitoring Point Deployment and Troubleshooting Reference

Cloud Network Insights supports 7 distinct Monitoring Point deployment types
across container, Kubernetes, cloud virtual appliances, and on-premises
hypervisors (`container`, `helm`, `gce-vm`, `aws-ec2`, `azure-vm`, `vmware`, and
`kvm`).

## Contents

-   [1. Download the Bundle](#1-download-the-bundle): Lines 27-72
-   [2. Platform Summary](#2-platform-summary): Lines 76-86
-   [3. Container (c50) Monitoring Point](#3-container-c50-monitoring-point): Lines 90-254
    -   [Path A: Existing Host](#path-a-existing-host): Lines 100-145
    -   [Path B: New Compute Engine VM, No SSH](#path-b-new-compute-engine-vm-no-ssh): Lines 147-226
    -   [Container Notes](#container-notes): Lines 228-254
-   [4. Compute Engine Appliance](#4-compute-engine-appliance): Lines 258-474
    -   [Step 1: gcloud](#step-1-gcloud): Lines 277-355
    -   [Step 2: Terraform Bundle](#step-2-terraform-bundle): Lines 357-414
    -   [Step 3: Google Cloud Marketplace](#step-3-google-cloud-marketplace): Lines 416-446
    -   [Appliance Notes](#appliance-notes): Lines 448-474
-   [5. AWS and Azure](#5-aws-and-azure): Lines 478-666
    -   [Terraform](#terraform): Lines 518-666
-   [6. Registration and Status](#6-registration-and-status): Lines 670-686
-   [7. Host Cleanup](#7-host-cleanup): Lines 690-745
-   [8. Recreate an Offline Monitoring Point](#8-recreate-an-offline-monitoring-point): Lines 749-860

## 1. Download the Bundle

1.  **Inspect Download CLI Flags**: Run `--help` to check required and optional
    flags for the target platform:

    ```bash
    gcloud network-management network-monitoring-providers monitoring-points download-install-script --help
    ```

    -   All types require `--network-monitoring-provider=PROVIDER_ID` (where
        `PROVIDER_ID` is `external` when enabled via the Google Cloud console,
        or a custom provider ID), `--location=global`,
        `--monitoring-point-type=MONITORING_POINT_TYPE`,
        `--hostname=HOSTNAME`, `--output-file=OUTPUT_FILE`, and
        `--project=PROJECT_ID`.
    -   On-premises hypervisors (`vmware`, `kvm`) additionally require
        `--password` (prefer passing it via `--flags-file=-` formatted as JSON,
        such as `printf '%s' "$PW" | jq -Rs '{"--password": .}'`, or a `0600`
        file in `WORK_DIR` removed afterwards so special characters parse safely
        and the password stays out of process arguments and shell history),
        `--time-zone`, and either `--use-dhcp` or static IP flags
        (`--static-ip-address`, `--netmask`, `--gateway-address`,
        `--dns-server-address`).
    -   `aws-ec2` and `azure-vm` also take `--cloud-deployment-type=terraform`
        (`gcloud` 595.0.0 or later) for a Terraform package instead of the
        CloudFormation or Bicep template (Section 5).
    -   `gce-vm` (only) takes `--enable-private-connectivity` (`gcloud` 597.0.0
        or later) for a Terraform package that connects through Private Service
        Connect instead of the public internet (`container` and `helm` bundles
        already include `.private.env` and `values.appneta.private.yaml`, so
        `gcloud` rejects that flag for them). Private Service Connect is
        supported only for `gce-vm`, `container`, and `helm` Monitoring Points
        inside Google Cloud VPCs (not `vmware`, `kvm`, `aws-ec2`, or
        `azure-vm`); see
        [Broadcom Private Service Connect](https://techdocs.broadcom.com/us/en/ca-enterprise-software/it-operations-management/appneta-for-google-cloud-network-insights/GA/appliance-overview/managing-monitoring-points/appliance-private-connections.html).

2.  **Keep the Bundle Private**: Save it in `WORK_DIR` (a private directory from
    `mktemp -d`). It contains the Monitoring Point's keys, so never print it or
    paste it into a command.

3.  **Inspect Extracted Bundle and Official Documentation**: After extracting
    the archive (`.tar.gz` or `.zip`), read the files inside it (`README.md`,
    `./setup.sh --help`, `template.yaml`, `main.bicep`, or `variables.tf`) and
    the setup guide for the type in Section 2. Never print `terraform.tfvars`,
    `appneta-parameters.json`, or `appneta.bicepparam`, not even to fill in
    their values: they hold the device key.

--------------------------------------------------------------------------------

## 2. Platform Summary

| `--monitoring-point-type` | Target Platform | Bundle Contents and Deployment | Official Setup and Troubleshooting Documentation |
| :--- | :--- | :--- | :--- |
| `container` | Docker / Podman (`c50-Docker/Podman`) | `compose.HOSTNAME.tar.gz` (extracts to `HOSTNAME/`; lock permissions on `.env`/`.private.env` to `0600`) → `cd HOSTNAME && ./setup.sh install -y -z -n host` on dedicated Monitoring Point hosts (on shared hosts, prefer `-n bridge` to avoid port collisions unless `-n host` is explicitly approved, and reinstall with `-n host` if it fails to appear in Cloud Network Insights), or a startup script on a new Compute Engine VM (see [Container (c50) Monitoring Point](#3-container-c50-monitoring-point)); check status via `./setup.sh status` or `docker ps` / `sudo podman ps` | • [Google Cloud: Deploy Container MPs](https://docs.cloud.google.com/network-intelligence-center/docs/cloud-network-insights/deploy-container-monitoring-points.md)<br>• [Broadcom: c50-Docker/Podman Setup](https://techdocs.broadcom.com/us/en/ca-enterprise-software/it-operations-management/appneta-for-google-cloud-network-insights/GA/appliance-overview/docker-mp-intro/docker-setup/docker-mp-setup-cmp.html)<br>• [Broadcom: c50-Docker/Podman Troubleshooting](https://techdocs.broadcom.com/us/en/ca-enterprise-software/it-operations-management/appneta-for-google-cloud-network-insights/GA/appliance-overview/docker-mp-intro/docker-setup/docker-mp-troubleshooting-connectivity-to-appneta.html)<br>• [Broadcom: c50-Docker/Podman View Status](https://techdocs.broadcom.com/us/en/ca-enterprise-software/it-operations-management/appneta-for-google-cloud-network-insights/GA/appliance-overview/docker-mp-intro/docker-access/docker-mp-view-monitoring-point-status.html) |
| `helm` | Kubernetes / GKE / EKS / AKS (`c50-Kubernetes (Helm)`) | `helm.HOSTNAME.tar.gz` (extracts to `HOSTNAME/` with `values.appneta.yaml`, `values.appneta.private.yaml`, and chart files; lock `values.appneta*.yaml` to `0600` since they hold `deviceKey`) → `cd HOSTNAME`, inspect `README.md` for the chart path (typically `.`), and run `helm install RELEASE_NAME . -f values.appneta.yaml --namespace NAMESPACE --create-namespace` (use `-f values.appneta.private.yaml` for Private Service Connect; set `RELEASE_NAME` to a unique per-MP lowercase DNS-1123 name of at most 53 characters, such as `HOSTNAME` when it fits—never reuse a shared release name with `helm upgrade --install`, which overwrites an existing Monitoring Point); locate namespace/workload via `kubectl get statefulsets -A -l app=c50` and inspect `statefulsets` / `pods` | • [Google Cloud: Deploy Container MPs](https://docs.cloud.google.com/network-intelligence-center/docs/cloud-network-insights/deploy-container-monitoring-points.md)<br>• [Broadcom: c50-Kubernetes (Helm) Setup](https://techdocs.broadcom.com/us/en/ca-enterprise-software/it-operations-management/appneta-for-google-cloud-network-insights/GA/appliance-overview/kubernetes-mp-intro/kubernetes-setup/kubernetes-mp-setup-cmp.html)<br>• [Broadcom: c50-Kubernetes (Helm) Troubleshooting](https://techdocs.broadcom.com/us/en/ca-enterprise-software/it-operations-management/appneta-for-google-cloud-network-insights/GA/appliance-overview/kubernetes-mp-intro/kubernetes-setup/kubernetes-mp-troubleshooting-connectivity-to-appneta.html)<br>• [Broadcom: c50-Kubernetes (Helm) View Status](https://techdocs.broadcom.com/us/en/ca-enterprise-software/it-operations-management/appneta-for-google-cloud-network-insights/GA/appliance-overview/kubernetes-mp-intro/kubernetes-access/kubernetes-mp-view-monitoring-point-status.html) |
| `gce-vm` | Compute Engine Appliance (`Google CE`) | `gcloud` with the appliance image and a generated `mp-config` (default); Terraform with `terraform.HOSTNAME.zip`, if the user wants it ([Step 2: Terraform Bundle](#step-2-terraform-bundle)); or Google Cloud Marketplace, only on request (see [Compute Engine Appliance](#4-compute-engine-appliance)) | • [Google Cloud: Deploy GCE MPs](https://docs.cloud.google.com/network-intelligence-center/docs/cloud-network-insights/deploy-gce-monitoring-points.md)<br>• [Broadcom: GCE Terraform Setup](https://techdocs.broadcom.com/us/en/ca-enterprise-software/it-operations-management/appneta-for-google-cloud-network-insights/GA/appliance-overview/gce-mp-intro/gce-setup/gce-mp-setup-cloud-mp.html#mp-setup-cmp_deploy-terraform)<br>• [Broadcom: GCE Marketplace Setup](https://techdocs.broadcom.com/us/en/ca-enterprise-software/it-operations-management/appneta-for-google-cloud-network-insights/GA/appliance-overview/gce-mp-intro/gce-setup/gce-mp-setup-cloud-mp.html#mp-setup-cmp_deploy-marketplace)<br>• [Broadcom: Google CE Troubleshooting](https://techdocs.broadcom.com/us/en/ca-enterprise-software/it-operations-management/appneta-for-google-cloud-network-insights/GA/appliance-overview/gce-mp-intro/gce-setup/gce-mp-troubleshooting-connectivity-to-appneta.html) |
| `aws-ec2` | AWS EC2 (`AWS EC2`) | AWS CloudFormation (default): `cloudformation.HOSTNAME.zip` (`template.yaml` + `appneta-parameters.json`) → `aws cloudformation create-stack --region REGION --stack-name STACK_NAME --template-body file://template.yaml --parameters file://appneta-parameters.json --capabilities CAPABILITY_IAM` (or AWS Quick-Create Link); or Terraform (`--cloud-deployment-type=terraform`): `terraform.HOSTNAME.zip` → `terraform init` and `terraform apply` (see [AWS and Azure](#5-aws-and-azure)) | • [Google Cloud: Deploy AWS MPs](https://docs.cloud.google.com/network-intelligence-center/docs/cloud-network-insights/deploy-aws-monitoring-points.md)<br>• [Broadcom: AWS EC2 Setup](https://techdocs.broadcom.com/us/en/ca-enterprise-software/it-operations-management/appneta-for-google-cloud-network-insights/GA/appliance-overview/aws-ec2-mp-intro/aws-ec2-setup/aws-ec2-mp-setup-cloud-mp.html)<br>• [Broadcom: AWS EC2 Troubleshooting](https://techdocs.broadcom.com/us/en/ca-enterprise-software/it-operations-management/appneta-for-google-cloud-network-insights/GA/appliance-overview/aws-ec2-mp-intro/aws-ec2-setup/aws-ec2-mp-troubleshooting-connectivity-to-appneta.html) |
| `azure-vm` | Microsoft Azure VM (`Azure VM`) | Azure Bicep (default): `bicep.HOSTNAME.zip` (`main.bicep` + `appneta.bicepparam`) → `az deployment group create --resource-group RESOURCE_GROUP --template-file main.bicep --parameters appneta.bicepparam --output none` (without `--output none`, it prints the device key); or Terraform (`--cloud-deployment-type=terraform`): `terraform.HOSTNAME.zip` → `terraform init` and `terraform apply` (see [AWS and Azure](#5-aws-and-azure)). Verify NSG outbound TCP `443`, UDP `123`, DNS `53` if provisioning times out | • [Google Cloud: Deploy Azure MPs](https://docs.cloud.google.com/network-intelligence-center/docs/cloud-network-insights/deploy-azure-monitoring-points.md)<br>• [Broadcom: Azure Setup](https://techdocs.broadcom.com/us/en/ca-enterprise-software/it-operations-management/appneta-for-google-cloud-network-insights/GA/appliance-overview/azure-vm-mp-intro/azure-vm-setup/azure-vm-mp-setup-cloud-mp.html)<br>• [Broadcom: Azure VM Troubleshooting](https://techdocs.broadcom.com/us/en/ca-enterprise-software/it-operations-management/appneta-for-google-cloud-network-insights/GA/appliance-overview/azure-vm-mp-intro/azure-vm-setup/azure-vm-mp-troubleshooting-connectivity-to-appneta.html) |
| `vmware` | VMware vSphere / ESXi OVA (`v35-VMware`) | `vmware.HOSTNAME.zip` (`parameters.json` / `ovf-env.xml`) → Deploy Broadcom v35 OVA template in vSphere Client; log in to its Web Admin UI and check (in **General** > **Monitoring Point Connected**, **System Status** > **System Time** and **NTP Synchronized**, **Network State** > **eth0**, and **Monitoring Point Health** > **Server Reachability**) | • [Google Cloud: Deploy VMware and KVM MPs](https://docs.cloud.google.com/network-intelligence-center/docs/cloud-network-insights/deploy-vms-monitoring-points.md)<br>• [Broadcom: vSphere OVA Setup](https://techdocs.broadcom.com/us/en/ca-enterprise-software/it-operations-management/appneta-for-google-cloud-network-insights/GA/appliance-overview/v35-vmware-mp-intro/v35-vmware-setup/v35-vmware-mp-setup-v35-vmware.html)<br>• [Broadcom: v35-VMware Troubleshooting](https://techdocs.broadcom.com/us/en/ca-enterprise-software/it-operations-management/appneta-for-google-cloud-network-insights/GA/appliance-overview/v35-vmware-mp-intro/v35-vmware-setup/v35-vmware-mp-troubleshooting-connectivity-to-appneta.html)<br>• [Broadcom: v35-VMware Server Reachability Test](https://techdocs.broadcom.com/us/en/ca-enterprise-software/it-operations-management/appneta-for-google-cloud-network-insights/GA/appliance-overview/v35-vmware-mp-intro/v35-vmware-management/v35-vmware-mp-check-server-reachability.html) |
| `kvm` | Linux KVM / QEMU QCOW2 (`v35-KVM`) | `kvm.HOSTNAME.zip` (`config.iso`) → Import Broadcom QCOW2 disk image into KVM/libvirt with `config.iso` attached; log in to its Web Admin UI and check (in **General** > **Monitoring Point Connected**, **System Status** > **System Time** and **NTP Synchronized**, **Network State** > **eth0**, and **Monitoring Point Health** > **Server Reachability**) | • [Google Cloud: Deploy VMware and KVM MPs](https://docs.cloud.google.com/network-intelligence-center/docs/cloud-network-insights/deploy-vms-monitoring-points.md)<br>• [Broadcom: KVM QCOW2 Setup](https://techdocs.broadcom.com/us/en/ca-enterprise-software/it-operations-management/appneta-for-google-cloud-network-insights/GA/appliance-overview/v35-kvm-mp-intro/v35-kvm-setup/v35-kvm-mp-setup-v35-kvm.html)<br>• [Broadcom: v35-KVM Troubleshooting](https://techdocs.broadcom.com/us/en/ca-enterprise-software/it-operations-management/appneta-for-google-cloud-network-insights/GA/appliance-overview/v35-kvm-mp-intro/v35-kvm-setup/v35-kvm-mp-troubleshooting-connectivity-to-appneta.html)<br>• [Broadcom: v35-KVM Server Reachability Test](https://techdocs.broadcom.com/us/en/ca-enterprise-software/it-operations-management/appneta-for-google-cloud-network-insights/GA/appliance-overview/v35-kvm-mp-intro/v35-kvm-management/v35-kvm-mp-check-server-reachability.html) |

--------------------------------------------------------------------------------

## 3. Container (c50) Monitoring Point

The container Monitoring Point runs two containers (`sequencer` and `talos`) on
a Linux host with Docker or Podman. It authenticates to AppNeta with the keys in
its bundle, so its host needs outbound internet access (or Private Service
Connect in a Google Cloud VPC) but no service account. On Google Cloud without a
suitable host, confirm with the user before creating a small VM (for example
`e2-medium` with Debian 12, in the zone they want to measure from), and use
Path B.

### Path A: Existing Host

Use this path for a dedicated existing host that you can reach over SSH (avoid
deploying onto shared production workload hosts); if you can't reach it, give
these commands to the user to run on the host. Get explicit user confirmation
(`SKILL.md` Rules 4 and 7) before installing packages, adding the SSH user to
the root-equivalent `docker` group, or using `-n host` on a shared host.

1.  Download the `container` bundle for the host's name (Section 1) as
    `WORK_DIR/compose.HOSTNAME.tar.gz`, restrict it with `chmod 600
    WORK_DIR/compose.HOSTNAME.tar.gz`, and copy it to the host preserving `0600`
    permissions (`--scp-flag="-p"`), for example with `gcloud compute scp
    WORK_DIR/compose.HOSTNAME.tar.gz HOSTNAME:~ --zone=ZONE --project=PROJECT_ID
    --scp-flag="-p" --scp-flag="-o ConnectTimeout=10"
    --ssh-key-file=WORK_DIR/mp_key --ssh-key-expire-after=15m` (pass `--quiet`
    only after the user explicitly confirmed this host upload). Reuse the same
    `--ssh-key-file=WORK_DIR/mp_key --ssh-key-expire-after=15m` flags for
    `gcloud compute ssh` in Steps 2 and 3.
2.  If the host has neither Docker nor Podman, disclose that adding `$USER` to
    the `docker` group grants root-equivalent access on the host, get explicit
    confirmation, and then install `docker.io`:

    ```bash
    sudo apt-get update && sudo apt-get install -y docker.io && sudo usermod -aG docker "$USER"
    ```

3.  Reconnect (with the same `--ssh-key-file=WORK_DIR/mp_key
    --ssh-key-expire-after=15m` flags if using `gcloud compute ssh`, so the
    group change applies and `setup.sh` runs without `sudo`), extract the bundle
    with private permissions (the extracted `.env` and `.private.env` hold the
    tenant `APPNETA_DEVICE_KEY`), remove the archive, and install from inside
    its directory (`-n host` is standard on dedicated Monitoring Point hosts; on
    a shared host, use `-n bridge` to avoid host port collisions unless the user
    explicitly approves `-n host`, and reinstall with `-n host` if a
    bridge-networked Monitoring Point fails to connect and appear in Cloud
    Network Insights):

    ```bash
    umask 077 && tar -xzf compose.HOSTNAME.tar.gz && rm -f compose.HOSTNAME.tar.gz
    chmod 700 HOSTNAME && { [ ! -e HOSTNAME/.env ] || chmod 600 HOSTNAME/.env; } && { [ ! -e HOSTNAME/.private.env ] || chmod 600 HOSTNAME/.private.env; }
    cd HOSTNAME && ./setup.sh install -y -z -n host
    ./setup.sh status
    ```

If SSH times out or is refused, don't retry it and don't open TCP 22: give the
user these commands, or use Path B with a new VM.

### Path B: New Compute Engine VM, No SSH

The VM installs the Monitoring Point on its first boot with a startup script,
and the bundle travels in instance metadata, so this path needs no SSH access,
no firewall rule, and no service account. The Monitoring Point is usually
`ONLINE` about 2-3 minutes after the VM is created. The bundle holds only this
Monitoring Point's registration keys (the Compute Engine appliance keeps the
same kind of keys in its `mp-config` metadata), and step 5 removes it. Never
put AppNeta API calls or tokens in a startup script or metadata: anyone with
read access to the VM can read its metadata.

1.  Download the `container` bundle for the VM name you will create (Section 1)
    as `WORK_DIR/compose.HOSTNAME.tar.gz`, and encode it into a file (about
    30 KB; never print it):

    ```bash
    base64 < WORK_DIR/compose.HOSTNAME.tar.gz > WORK_DIR/compose.HOSTNAME.b64
    ```

2.  Save this startup script unchanged as `WORK_DIR/c50-startup.sh`, for example
    with a file-writing tool. It installs Docker if missing, unpacks the bundle
    from metadata, runs `setup.sh install` from inside the bundle directory, and
    retries once if the installer exits with code 5 after updating itself:

```bash
#!/bin/bash
# Installs the c50 Monitoring Point from instance metadata on first boot.
set -o pipefail
[ -f /opt/cni/.installed ] && exit 0
export DEBIAN_FRONTEND=noninteractive
command -v docker >/dev/null 2>&1 || { apt-get update && apt-get -o DPkg::Lock::Timeout=300 install -y docker.io; } || exit 1
umask 077
install -d -m 700 /opt/cni && cd /opt/cni || exit 1
curl -sf --max-time 30 -H "Metadata-Flavor: Google" \
  "http://metadata.google.internal/computeMetadata/v1/instance/attributes/c50-bundle-b64" \
  | base64 -d | tar -xz || exit 1
for f in /opt/cni/*/.env /opt/cni/*/.private.env; do [ -e "$f" ] && { chmod 600 "$f" || exit 1; }; done
cd /opt/cni/*/ || exit 1
./setup.sh install -y -z -n host
rc=$?
if [ "$rc" -eq 5 ]; then ./setup.sh install -y -z -n host; rc=$?; fi
[ "$rc" -eq 0 ] && touch /opt/cni/.installed
exit "$rc"
```

3.  Confirm VM creation and billing with the user (`SKILL.md` Rule 4), then
    create the VM. It gets an ephemeral external IP for outbound access; add
    `--no-address` when the subnet uses Cloud NAT or forbids external IPs (on a
    Private Service Connect subnet without internet egress, deploy the `gce-vm`
    appliance in Section 4 instead, because `debian-12` cannot run
    `apt-get install docker.io` without egress; if you switch from
    `--network`/`--subnet` to `--network-interface`, put `,no-address` inside
    `--network-interface=...` instead because top-level `--no-address` is
    ignored):

    ```bash
    gcloud services enable compute.googleapis.com --project=PROJECT_ID
    gcloud compute instances create HOSTNAME --project=PROJECT_ID --zone=ZONE \
      --machine-type=e2-medium --image-family=debian-12 --image-project=debian-cloud \
      --network=NETWORK --subnet=SUBNET \
      --metadata-from-file=c50-bundle-b64=WORK_DIR/compose.HOSTNAME.b64,startup-script=WORK_DIR/c50-startup.sh \
      --no-service-account --no-scopes
    ```

4.  Poll `monitoring-points list` every 30 seconds until `HOSTNAME` is `ONLINE`
    (Section 6). If it isn't after 5 minutes, read the startup log from the
    serial port (read-only; no SSH):

    ```bash
    gcloud compute instances get-serial-port-output HOSTNAME --zone=ZONE \
      --project=PROJECT_ID | grep startup-script | tail -n 30
    ```

5.  Once it's `ONLINE`, remove the bundle from metadata (the startup script
    skips installed hosts on later boots):

    ```bash
    gcloud compute instances remove-metadata HOSTNAME --keys=c50-bundle-b64 \
      --zone=ZONE --project=PROJECT_ID
    ```

### Container Notes

-   **Working Directory**: The archive extracts into a `HOSTNAME/`
    subdirectory, and `setup.sh` sources `.util.sh` from the current directory,
    so `cd HOSTNAME` before running it. From any other directory it fails with
    `.util.sh: No such file or directory` and `PULL_LOG_PREFIX: unbound
    variable`. `./setup.sh --help` exits with `Could not find a compatible
    container engine` until Docker or Podman is installed.
-   **`setup.sh install` flags**: `-y` runs non-interactively, `-z` uses the
    default timezone, `-n host` uses host networking (recommended on dedicated
    Monitoring Point hosts; on shared hosts, use `-n bridge` to avoid port
    collisions unless the user explicitly approves `-n host`, and reinstall with
    `-n host` if a bridge-networked Monitoring Point fails to appear after 20
    minutes), and `-w overwrite` replaces an existing configuration.
-   **Status**: Run `./setup.sh status`, which lists the `sequencer` and `talos`
    containers. Don't wrap it in `sudo /bin/bash`: `docker` group members don't
    need root, and security policies that block root shells reject that form.
-   **Private Service Connect**: Pass `-e .private.env` immediately after the
    subcommand; otherwise `setup.sh` ignores it and uses the public `.env`:
    `./setup.sh install -e .private.env -y -z -n host -w overwrite` (on
    dedicated hosts; use `-n bridge` on shared hosts unless `-n host` is
    explicitly approved), then `./setup.sh status -e .private.env`.
-   **Docker Compose**: `setup.sh` doesn't work with legacy `docker-compose` v1.
    If v1 is installed (such as from Debian apt), `setup.sh` prompts and fails
    with `invalid reference format`; ask the user before removing v1 or
    installing `docker-compose-plugin`, because either changes the host. With no
    Compose installed, `setup.sh` uses its built-in `compose-in-docker` runner.

--------------------------------------------------------------------------------

## 4. Compute Engine Appliance

The `gce-vm` Monitoring Point is a Broadcom appliance image that Google Cloud
Marketplace also lists. The VM name becomes the Monitoring Point name. Ask the
user which zone to deploy in, because the appliance is the source of its paths;
default to `us-central1-a` (see
[Regions and zones](https://docs.cloud.google.com/compute/docs/regions-zones.md)).

Deploy it yourself with `gcloud` (Step 1): it needs no browser, no service
account, and no terms step. Only the Marketplace page shows its listing's
terms, so don't send the user there or ask about those terms unless the user
asks for Marketplace.

| Order | Path | Use when | Requires |
| :--- | :--- | :--- | :--- |
| 1 | `gcloud` with the appliance image | Default | `roles/compute.instanceAdmin.v1` |
| 2 | Terraform bundle | The user wants Terraform | Terraform 1.5.7 or later (ask before installing it); `roles/compute.admin` on the project and `roles/iam.serviceAccountUser` on the VM's service account |
| 3 | Google Cloud Marketplace | The user asks for Marketplace | Browser; `roles/config.admin` and `roles/consumerprocurement.entitlementManager` on the project; a deployment service account with `roles/config.agent`, `roles/compute.admin`, and `roles/iam.serviceAccountUser` |

### Step 1: gcloud

The appliance authenticates to AppNeta with the device key in its `mp-config`
metadata, so its VM needs no service account.

1.  Get `SOURCE_IMAGE` from the `gce-vm` bundle. Print only that line, because
    the file also holds the device key:

    ```bash
    gcloud network-management network-monitoring-providers monitoring-points download-install-script \
      --network-monitoring-provider=PROVIDER_ID --location=global --project=PROJECT_ID \
      --monitoring-point-type=gce-vm --hostname=HOSTNAME --output-file=WORK_DIR/terraform.HOSTNAME.zip
    unzip -p WORK_DIR/terraform.HOSTNAME.zip terraform.tfvars | grep '^source_image'
    ```

    Use `source_image` from `terraform.tfvars`, not the `variables.tf` default,
    which can be older. The listing's **Command-Line Deployment** tab shows the
    same image.
2.  Create `WORK_DIR/mp-config.yaml`. If the user saved the console snippet, use
    that file unchanged. Otherwise generate the configuration; the appliance
    reads a top-level `configurations:` list, so unwrap the `config` key:

    ```bash
    gcloud network-management network-monitoring-providers generate-monitoring-point-config \
      PROVIDER_ID --location=global --project=PROJECT_ID --format=json \
      | python3 -c 'import json,sys,yaml; sys.stdout.write(yaml.safe_dump(json.load(sys.stdin)["config"], default_flow_style=False, sort_keys=False))' \
      > WORK_DIR/mp-config.yaml
    ```

    If Python's `yaml` module is missing, replace `--format=json | python3 ...`
    with `--format="yaml(config)" | sed '1d; s/^  //'`. Never print any part of
    the file, because it holds the device key; to check it, run
    `grep -c '^configurations:' WORK_DIR/mp-config.yaml` (expect `1`). To add
    another appliance, reuse this file or generate it again; don't read it back
    from an existing VM's metadata.

    For Private Service Connect (requires the three PSC endpoints in the VPC;
    see
    [Broadcom: Google CE Private Service Connect](https://techdocs.broadcom.com/us/en/ca-enterprise-software/it-operations-management/appneta-for-google-cloud-network-insights/GA/appliance-overview/gce-mp-intro/gce-configuration/gce-mp-private-connections.html)),
    copy the snippet from the Google Cloud console with **Connect via Private
    Service Connect (PSC)** selected, or call `generateMonitoringPointConfig`
    with `GCP_TOKEN` from [Terraform](#terraform), step 1 (`gcloud` has no
    Private Service Connect flag on `generate-monitoring-point-config`; never
    pass the bearer token in `-H`):

    ```bash
    curl -sSf --connect-timeout 10 --max-time 30 \
      -K <(printf 'header = "Authorization: Bearer %s"\n' "$GCP_TOKEN") \
      "https://networkmanagement.googleapis.com/v1/projects/PROJECT_ID/locations/global/networkMonitoringProviders/PROVIDER_ID:generateMonitoringPointConfig?privateConnectivityEnabled=true" \
      | python3 -c 'import json,sys,yaml; sys.stdout.write(yaml.safe_dump(json.load(sys.stdin)["config"], default_flow_style=False, sort_keys=False))' \
      > WORK_DIR/mp-config.yaml
    ```

    If Python's `yaml` module is missing, copy the console snippet with
    **Connect via Private Service Connect (PSC)** selected instead.
3.  Confirm VM creation and billing with the user (`SKILL.md` Rule 4), then
    create the VM. To omit the external IP (for example, on a Cloud NAT or
    Private Service Connect subnet, or when external IPs are forbidden), append
    `,no-address` **inside**
    `--network-interface=network=NETWORK,subnet=SUBNET,nic-type=GVNIC,no-address`
    — passing top-level `--no-address` alongside `--network-interface` is
    silently ignored by `gcloud` and still attaches a public IP:

    ```bash
    gcloud services enable compute.googleapis.com --project=PROJECT_ID
    gcloud compute instances create HOSTNAME --project=PROJECT_ID --zone=ZONE \
      --machine-type=e2-standard-2 --image=SOURCE_IMAGE \
      --boot-disk-size=24GB --boot-disk-type=pd-balanced \
      --network-interface=network=NETWORK,subnet=SUBNET,nic-type=GVNIC \
      --metadata-from-file=mp-config=WORK_DIR/mp-config.yaml \
      --no-service-account --no-scopes
    ```

    `--no-service-account --no-scopes` also avoids `iam.serviceAccounts.actAs`
    errors on the default service account; the trade-off is no Ops Agent logs or
    metrics.
4.  Poll `monitoring-points list` every 30 seconds (Section 6). The appliance is
    usually `ONLINE` (`type: Google CE`) about 3 minutes after the VM is
    created.

### Step 2: Terraform Bundle

The bundle's `terraform.tfvars`, the Terraform plan, and the state hold the
device key, so deploy it like the AWS and Azure packages
([Terraform](#terraform)): in a private directory that outlives this session,
not `WORK_DIR`, with a saved plan whose output is never printed.

1.  Extract `terraform.HOSTNAME.zip` (Step 1, item 1) into its own directory,
    following the notes in [Terraform](#terraform), step 2. For Private Service
    Connect, pass `--enable-private-connectivity` (`gcloud` 597.0.0 or later)
    to `download-install-script`, or on older `gcloud` run the `GCP_TOKEN` and
    `curl -K` command from [Terraform](#terraform), step 1 with
    `monitoringPointType=GCE_VM`, `hostname=HOSTNAME`, and
    `privateConnectivityEnabled=true`:

    ```bash
    mkdir -m 700 ~/cni-mp-HOSTNAME && unzip -q WORK_DIR/terraform.HOSTNAME.zip -d ~/cni-mp-HOSTNAME &&
      chmod -R go-rwx ~/cni-mp-HOSTNAME
    ```

2.  Write the user's values to `cni.auto.tfvars` in that directory, and leave
    `terraform.tfvars` as it is:

    ```terraform
    project_id              = "PROJECT_ID"
    zone                    = "ZONE"
    networks                = ["NETWORK"]
    subnets                 = ["SUBNET"]
    external_ipv4_addresses = ["EPHEMERAL"]
    create_firewall_rules   = false
    ```

    Keep `create_firewall_rules = false` unless the user explicitly approves
    the module's default, `true`, which opens `0.0.0.0/0` and `::/0`
    dual-ended ingress (`SKILL.md` Rule 7). The module assigns no external IP
    by default, so keep `external_ipv4_addresses` unless the subnet uses Cloud
    NAT or Private Service Connect. It uses the Compute Engine default service
    account unless `service_account_email` is set.

3.  Initialize, save the plan without printing it, list what it will create,
    and confirm that list with the user (`SKILL.md` Rule 4):

    ```bash
    cd ~/cni-mp-HOSTNAME && umask 077 && terraform init -input=false &&
      terraform plan -input=false -out=tfplan >/dev/null &&
      terraform show -no-color tfplan | grep -E '^  # |^Plan:|^No changes'
    ```

4.  Once confirmed, apply the saved plan, then wait for `ONLINE` with the
    polling loop (`SKILL.md` Section 2), every 30 seconds:

    ```bash
    cd ~/cni-mp-HOSTNAME && umask 077 && terraform apply -input=false tfplan
    ```

    In your summary, give the directory path and say that it holds the
    Terraform state, which removing the Monitoring Point needs. Remove it
    only after user confirmation, as in [Host Cleanup](#7-host-cleanup).

### Step 3: Google Cloud Marketplace

Use this path only when the user asks for Marketplace. With a browser tool, do
these steps yourself; otherwise send them to the user and ask for the result or
the exact error:

1.  In the Google Cloud console, open **Network Intelligence Center** > **Cloud
    Network Insights** > **Monitoring Points**, click **Add Monitoring Point**,
    set **Platform Type** to **Google Cloud**, click **Continue**, enter
    `HOSTNAME` as the **Hostname**, optionally select **Connect via Private
    Service Connect (PSC)** if your VPC has the PSC endpoints, click
    **Continue**, select **Google Cloud Marketplace** and the project, copy the
    **Monitoring point configuration** snippet with its copy button, and click
    **Open through Google Cloud Marketplace**.
2.  Click **Get Started**. If the listing asks you to accept its terms, follow
    `SKILL.md` Rule 3: with a browser tool, summarize their main points (who
    provides the product, pricing, and license), say that the listing's full
    terms are what apply, and accept them only after an explicit yes or the
    user's explicit prior approval of all terms. Then click **Deploy**, and
    enable the Infrastructure Manager API (`config.googleapis.com`) if
    prompted.
3.  Select a deployment service account and an instance service account. Under
    **Network interfaces**, assign an external IP unless the subnet uses Cloud
    NAT or Private Service Connect, paste the snippet into **Monitoring Point
    configuration**, and click **Deploy**. Choosing **New account** grants IAM
    roles, so confirm that with the user first.

Success signal: the deployment finishes and `HOSTNAME` appears in
`monitoring-points list`. If the form can't detect the default service account,
reports missing `config.deployments.*` permissions, or the user can't continue,
offer Step 1 instead of retrying.

### Appliance Notes

-   **Configuration Handling**: Pass the configuration file unchanged with
    `--metadata-from-file` (or paste it into the Marketplace field). Shells can
    rewrite `$` and `!` sequences in device keys, so never inline the
    configuration in a command, and keep the snippet's `device_key: >-` block:
    flattened onto one line, the leading `!` becomes a YAML tag and parsing
    fails. Don't hand-copy `mp_config` out of `terraform.tfvars` either; it's
    HCL (unicode escapes such as `\u003d`, no commas between some keys).
-   **Networking**: The appliance needs outbound internet access to AppNeta
    (see [Broadcom Firewall Configuration](https://techdocs.broadcom.com/us/en/ca-enterprise-software/it-operations-management/appneta-for-google-cloud-network-insights/GA/appliance-firewall.html)),
    or Private Service Connect endpoints in the VPC (see
    [Broadcom Private Service Connect](https://techdocs.broadcom.com/us/en/ca-enterprise-software/it-operations-management/appneta-for-google-cloud-network-insights/GA/appliance-overview/managing-monitoring-points/appliance-private-connections.html)).
    `gcloud compute instances create` assigns an ephemeral external IP unless
    you pass `no-address` (and when `--network-interface=...` is used,
    `,no-address` MUST be embedded inside `--network-interface=...`, because
    top-level `--no-address` is silently ignored).
-   **Firewall**: Single-ended tests need only outbound access, so create no
    inbound rule by default. Marketplace deployments—and Terraform deployments
    if `create_firewall_rules` is left at its default `true` instead of `false`
    as in Step 2—also create an ingress rule from `0.0.0.0/0` for the
    dual-ended test ports and an allow-all egress rule. Open inbound ports only
    for dual-ended tests, only with the user's approval, and only from the
    peers' ranges.
-   **Pricing**: Check the listing's **Pricing** tab; the VM, disk, and
    external IP are billed as Compute Engine resources (see
    [Compute Engine pricing](https://cloud.google.com/products/compute/pricing)).

--------------------------------------------------------------------------------

## 5. AWS and Azure

The `aws-ec2` and `azure-vm` Monitoring Points are Broadcom appliance VMs in
the user's AWS or Azure account. Each has two deployment methods. Unless the
user already chose one, ask which they want before you download anything,
with a line on each from this table (`SKILL.md` Section 2):

| Method | AWS (`aws-ec2`) | Azure (`azure-vm`) |
| :--- | :--- | :--- |
| Native template (the default download) | AWS CloudFormation: `cloudformation.HOSTNAME.zip` → `aws cloudformation create-stack` ([Platform Summary](#2-platform-summary)) | Azure Bicep: `bicep.HOSTNAME.zip` → `az deployment group create` ([Platform Summary](#2-platform-summary)) |
| Terraform | `terraform.HOSTNAME.zip` → `terraform init` and `terraform apply` ([Terraform](#terraform)) | `terraform.HOSTNAME.zip` → `terraform init` and `terraform apply` ([Terraform](#terraform)) |

With either method, the packages limit the VM name, so `HOSTNAME` must have
2-64 characters on AWS and 2-30 on Azure; if the user's name is too long, ask
for a shorter one before you download anything. The VM needs outbound internet
access to AppNeta, and single-ended tests need no inbound rules (`SKILL.md`
Rule 7). By default, the native templates open the test ports, and SSH on
Azure, to the whole internet: unless the user approves that, set `IngressCidr`
to an internal range on AWS and `createNsg` to `false` on Azure.

The native templates' parameter files hold the device key, so set your values
without printing them. On AWS, merge them into the file with `jq` (`CreateEip1`
gives the VM a public IP; leave it out if the subnet uses a NAT gateway):

```bash
(umask 077 && jq '. + [
    {"ParameterKey": "VpcId", "ParameterValue": "VPC_ID"},
    {"ParameterKey": "Subnet1Id", "ParameterValue": "SUBNET_ID"},
    {"ParameterKey": "CreateEip1", "ParameterValue": "true"},
    {"ParameterKey": "IngressCidr", "ParameterValue": "VPC_CIDR"}]
  | group_by(.ParameterKey) | map(last)' \
  appneta-parameters.json > params.tmp) && mv params.tmp appneta-parameters.json
```

On Azure, leave `appneta.bicepparam` as it is and pass your values after it
(Azure CLI 2.54.0 or later), such as `--parameters appneta.bicepparam
--parameters location=LOCATION createNsg=false`. Also pass `adminSshPublicKeys`
and `networkInterfaces` as JSON arrays: they're required, but the file leaves
them empty (`main.bicep` describes them).

### Terraform

Check these first, and ask the user to fix anything that's missing:

-   **Terraform 1.10 or later** (`terraform version`), which the packages
    require. Ask before installing or upgrading Terraform.
-   **AWS or Azure CLI**: Terraform uses its sign-in. Check it with `aws sts
    get-caller-identity` or `az account show`; if the CLI is missing or not
    signed in, ask the user to install it or sign in. The package's
    `README.md` lists the permissions it needs.

1.  Download the package with `gcloud` 595.0.0 or later, with a `HOSTNAME`
    within the name limits above. For Azure, use
    `--monitoring-point-type=azure-vm`:

    ```bash
    gcloud network-management network-monitoring-providers monitoring-points download-install-script \
      --network-monitoring-provider=PROVIDER_ID --location=global --project=PROJECT_ID \
      --monitoring-point-type=aws-ec2 --cloud-deployment-type=terraform \
      --hostname=HOSTNAME --output-file=WORK_DIR/terraform.HOSTNAME.zip
    ```

    If `gcloud` rejects `--cloud-deployment-type` (an older version), use the
    REST API with `MP_TYPE` set to `AWS_EC2` or `AZURE_VM`. It prints `200` on
    success; `000` means a network error, and any other code leaves the error
    message in the file, which you can read:

    ```bash
    GCP_TOKEN=$(gcloud auth print-access-token) || true
    if [ -z "$GCP_TOKEN" ] && { [ -n "${GOOGLE_APPLICATION_CREDENTIALS:-}" ] || [ -f "${CLOUDSDK_CONFIG:-$HOME/.config/gcloud}/application_default_credentials.json" ]; }; then
      GCP_TOKEN=$(gcloud auth application-default print-access-token)
    fi
    [ -n "$GCP_TOKEN" ] || { echo "No Google Cloud access token." >&2; exit 1; }
    curl -sS --connect-timeout 10 --max-time 60 -o WORK_DIR/terraform.HOSTNAME.zip -w '%{http_code}\n' \
      -K <(printf 'header = "Authorization: Bearer %s"\n' "$GCP_TOKEN") \
      "https://networkmanagement.googleapis.com/v1/projects/PROJECT_ID/locations/global/networkMonitoringProviders/PROVIDER_ID/monitoringPoints:downloadInstallScript?monitoringPointType=MP_TYPE&hostname=HOSTNAME&cloudDeploymentType=TERRAFORM"
    ```

2.  Extract it into a private directory that outlives this session, not
    `WORK_DIR` (if your environment is temporary, ask the user where):
    Terraform keeps its state there, and changing or removing the deployment
    later needs it. If the directory exists, it may hold another deployment's
    state, so pick another name.

    ```bash
    mkdir -m 700 ~/cni-mp-HOSTNAME && unzip -q WORK_DIR/terraform.HOSTNAME.zip -d ~/cni-mp-HOSTNAME &&
      chmod -R go-rwx ~/cni-mp-HOSTNAME
    ```

    `terraform.tfvars`, the plan, and the state hold the device key, so keep
    them owner-only: the `chmod` covers the package's files, and the
    `terraform` commands below set `umask 077` for the plan and state files.
    Never print them or run `terraform show` (except as in step 4), `terraform
    state show`, or `terraform console` there; `terraform output` and
    `terraform state list` are safe. To see which variables `terraform.tfvars`
    sets, print only their names: `grep -oE '^[a-z_]+ *=' terraform.tfvars`.
    Don't print the file with masked values: `mp_config` spans several lines,
    so a mask can miss the key. The VM's user data holds the key too, so don't
    read it (`aws ec2 describe-instance-attribute --attribute userData`,
    `az vm show --include-user-data`).

3.  Write the user's values to `cni.auto.tfvars` in that directory (with a
    file-writing tool, use the absolute path), and leave `terraform.tfvars`
    as it is. Terraform reads `cni.auto.tfvars` after `terraform.tfvars`, so
    its values replace the package's placeholders, while `deployment_name`
    (`HOSTNAME`) and `mp_config` stay as downloaded. For AWS:

    ```terraform
    region       = "REGION"
    vpc_id       = "VPC_ID"
    subnet_ids   = ["SUBNET_ID"]
    create_eip   = [true]
    ingress_cidr = "VPC_CIDR"
    ```

    -   `create_eip = [true]` (one entry per subnet) gives the VM a public IP,
        an Elastic IP billed hourly; its network interface gets none
        otherwise. This works in a subnet that routes `0.0.0.0/0` to an
        internet gateway; in a private subnet, leave it out and use a NAT
        gateway.
    -   The package's security group always allows the test ports from
        `ingress_cidr`, which defaults to `0.0.0.0/0` (the whole internet).
        Single-ended tests need no inbound rules, so ask before creating them
        (`SKILL.md` Rule 7): propose an internal range such as the VPC's
        (`aws ec2 describe-vpcs --vpc-ids VPC_ID --region REGION --query
        'Vpcs[0].CidrBlock' --output text`), or `create_security_group =
        false` with an existing security group that allows outbound traffic
        (`additional_security_group_ids = [["SG_ID"]]`). Never use
        `0.0.0.0/0` without the user's explicit approval.

    For Azure, get `SUBSCRIPTION_ID` with `az account show --query id
    --output tsv` and `SUBNET_ID` with `az network vnet subnet show
    --resource-group VNET_RESOURCE_GROUP --vnet-name VNET --name SUBNET
    --query id --output tsv`; `LOCATION` must be the virtual network's region:

    ```terraform
    subscription_id       = "SUBSCRIPTION_ID"
    resource_group_name   = "RESOURCE_GROUP"
    location              = "LOCATION"
    admin_ssh_public_keys = ["SSH_PUBLIC_KEY"]
    network_interfaces = [{
      nic_type           = "new"
      name               = "HOSTNAME-nic"
      existing_subnet_id = "SUBNET_ID"
      ip_configurations  = [{ address_family = "IPv4", create_public_ip = true }]
    }]
    create_nsg = false
    ```

    -   `subscription_id` keeps later Terraform runs, such as the removal, in
        the same subscription.
    -   `SSH_PUBLIC_KEY` is the text of the user's public key file, not its
        path; the package requires one, so ask for it if the user didn't say.
    -   `create_public_ip = true` gives the VM a public IP for outbound
        access; set it to `false` only if the subnet uses a NAT gateway.
    -   `create_nsg = false` skips the package's network security group,
        which allows SSH and the test ports from the whole internet; create
        it only if the user approves those rules (`SKILL.md` Rule 7). Without
        a security group, the package's Standard public IP accepts no inbound
        traffic, and outbound traffic still works. For dual-ended tests, ask
        before adding a security group that allows the test ports from the
        peers' ranges only.

4.  Initialize, save the plan without printing it (a printed plan shows the
    device key), and list what it will create. Confirm that list with the
    user, with its billing and security impact, even if the request was
    detailed: the plan also creates resources that the user didn't name, such
    as a public IP, so the shortcut in `SKILL.md` Rule 4 doesn't apply:

    ```bash
    cd ~/cni-mp-HOSTNAME && umask 077 && terraform init -input=false &&
      terraform plan -input=false -out=tfplan >/dev/null &&
      terraform show -no-color tfplan | grep -E '^  # |^Plan:|^No changes'
    ```

5.  Once confirmed, apply the saved plan, which prints only progress and
    outputs, then wait for `ONLINE` with the polling loop (`SKILL.md`
    Section 2), every 30 seconds:

    ```bash
    cd ~/cni-mp-HOSTNAME && umask 077 && terraform apply -input=false tfplan
    ```

    If it isn't `ONLINE` after 10 minutes, check its public IP with
    `terraform output` and that the subnet routes `0.0.0.0/0` to an internet
    gateway (with a public IP) or a NAT gateway, then see the platform's
    troubleshooting page ([Platform Summary](#2-platform-summary)). In your
    summary, give the directory path and say that it holds the Terraform
    state, which removing the Monitoring Point needs (Section 7).

--------------------------------------------------------------------------------

## 6. Registration and Status

Verify that deployed Monitoring Points across any platform have registered with
Cloud Network Insights (`ONLINE` vs `OFFLINE`):

```bash
gcloud network-management network-monitoring-providers monitoring-points list \
  --network-monitoring-provider=PROVIDER_ID \
  --location=global \
  --project=PROJECT_ID
```

| Deployment | Poll every | Usually `ONLINE` | If still missing |
| :--- | :--- | :--- | :--- |
| Container after `setup.sh install` on a host | 10 seconds | Within 30 seconds (`type: c50 Container`) | Run `./setup.sh status` on the host |
| Container VM with the Path B startup script | 30 seconds | About 2-3 minutes | After 5 minutes, read the serial port output (Path B, step 4) |
| Compute Engine appliance VM | 30 seconds | About 3 minutes (`type: Google CE`) | After 10 minutes, run `gcloud compute instances get-serial-port-output HOSTNAME --zone=ZONE --project=PROJECT_ID` |

--------------------------------------------------------------------------------

## 7. Host Cleanup

Monitoring Point hosts are billed until you delete them. Remove only hosts and
rules created for Cloud Network Insights, only after the user confirms them
(`SKILL.md` Rule 4), and in the order of the cleanup scope in `SKILL.md` (after
the policies, or after turning Cloud Network Insights off):

-   **Compute Engine VMs** (container hosts and `gcloud` appliances; once
    confirmed or covered by `SKILL.md` Rule 4's deletion exceptions): `gcloud
    compute instances delete HOSTNAME --zone=ZONE --project=PROJECT_ID --quiet`
-   **Marketplace deployment**: find it with `gcloud infra-manager deployments
    list --location=INFRA_MANAGER_LOCATION --project=PROJECT_ID` (the
    Infrastructure Manager deployment location can differ from the VM's Compute
    Engine region), then run `gcloud infra-manager deployments delete DEPLOYMENT
    --location=INFRA_MANAGER_LOCATION --project=PROJECT_ID --quiet`, which also
    deletes the VM and the firewall rules that the deployment created. Don't
    delete its VM separately.
-   **Terraform**: plain `terraform destroy` prints the plan, which shows the
    device key. In the directory that holds the state (`TF_DIR`, such as
    `~/cni-mp-HOSTNAME` from Sections 4 and 5), list what a saved destroy plan
    deletes when you take the inventory (`SKILL.md` Full Cleanup, step 1).
    The plan needs the deployment's variables, which Terraform reads from
    `cni.auto.tfvars` by itself (for a deployment made with `-var` flags
    instead, pass the same flags):

    ```bash
    cd TF_DIR && umask 077 && terraform plan -destroy -input=false -out=tfdestroy >/dev/null &&
      terraform show -no-color tfdestroy | grep -E '^  # |^Plan:|^No changes'
    ```

    After the user's yes, apply it with `cd TF_DIR && umask 077 && terraform
    apply -input=false tfdestroy`, then ask whether to delete `TF_DIR`, which
    still holds the device key.

-   **Helm**: check the exact release name first with `helm list --namespace
    NAMESPACE`, then run `helm uninstall RELEASE_NAME --namespace NAMESPACE`.
    **Container on a host that stays**: `./setup.sh uninstall` in the bundle
    directory.
-   **AWS or Azure templates**: delete the CloudFormation stack. On Azure, first
    look for the deployment stack that manages the VM, and list its resources in
    your confirmation, because deleting it deletes them all:

    ```bash
    az stack group list --resource-group RESOURCE_GROUP --query "[].name" --output tsv
    az stack group show --name STACK --resource-group RESOURCE_GROUP --query "resources[].id" --output tsv
    ```

    After the user's yes, delete it with `az stack group delete --name STACK
    --resource-group RESOURCE_GROUP --action-on-unmanage deleteResources --yes`.
    If no stack manages the VM, delete the VM and the disk, network interface,
    public IP, and network security group that were created with it. Deleting a
    Bicep deployment removes only its history entry.

-   **Firewall rules**: delete only rules you created, such as `gcloud compute
    firewall-rules delete RULE_NAME --project=PROJECT_ID --quiet` (once
    confirmed or covered by `SKILL.md` Rule 4's deletion exceptions).

--------------------------------------------------------------------------------

## 8. Recreate an Offline Monitoring Point

Recreate a Compute Engine (`gce-vm`), AWS (`aws-ec2`), or Azure (`azure-vm`)
Monitoring Point when its VM is gone or can't be fixed. The new VM takes over
its ID and hostname, so its history stays, and its monitoring and alert
policies keep working. A new Monitoring Point starts with a new ID and no
history. Never delete the old one's record in AppNeta: that erases its ID and
history. For the other types:

-   **Container or Helm**: point the user to
    [Recreate Monitoring Points](https://docs.cloud.google.com/network-intelligence-center/docs/cloud-network-insights/recreate-monitoring-points.md)
    instead of deploying a new one.
-   **VMware or KVM**: these can't be recreated. Say so, and offer to deploy a
    new one under another name.

1.  **Check it.** Get its `MONITORING_POINT_ID` (the last segment of `name`),
    type, and status from `monitoring-points list`. If its VM is only stopped,
    offer to start it instead. If it's `ONLINE`, say that it can't be
    recreated. If the user wants a new VM for it anyway, ask whether to stop
    the old one now and delete it in step 4. After a yes, do step 2, stop the
    VM, and wait until the Monitoring Point is `OFFLINE` before step 3.

    To wait for a state here, run the polling loop (`SKILL.md` Section 2) on
    the ID: replace `displayName` with `name.basename()`, and `HOSTNAME` with
    `MONITORING_POINT_ID`.
2.  **Note its settings**, because the package doesn't keep them: project, zone
    or region, network, subnet, external IP, network tags, proxy, CA
    certificate, and Private Service Connect. Even if the VM is gone, the
    Monitoring Point's `host` has its project, zone, and network; use them to
    look for the VM, and ask the user for the rest. `HOSTNAME` is the Monitoring
    Point's `hostname`, usually the same as its `displayName`. For Compute
    Engine, `VM_PROJECT_ID` is the project in `host`, usually `PROJECT_ID`; use
    it for the old VM and the new one. If you can't check these, don't leave
    placeholders: write the user's names into every command and confirmation,
    and say what to change if `describe` shows others:

    ```bash
    gcloud network-management network-monitoring-providers monitoring-points describe MONITORING_POINT_ID \
      --network-monitoring-provider=PROVIDER_ID --location=global --project=PROJECT_ID --format="yaml(hostname,host)"
    gcloud compute instances describe HOSTNAME --zone=ZONE --project=VM_PROJECT_ID \
      --format="yaml(status,zone,tags.items,networkInterfaces)"
    ```

    Never print the VM's metadata or user data, or the parameters of its
    CloudFormation stack or Azure deployment: they hold the device key. To check
    a CloudFormation stack, run `aws cloudformation describe-stacks` only with
    `--query "Stacks[].StackStatus"`.

    Before you stop or delete anything, also make sure that you can deploy the
    new VM: Compute Engine needs Terraform 1.5.7 or later; AWS and Azure need
    their CLI signed in, and Terraform 1.10 or later if the user chose it.
3.  **Download its package** before you delete anything, so that the old VM
    stays if this fails. It always fails while the Monitoring Point is
    `ONLINE`. The command works for these types too, even if its `--help`
    mentions only container Monitoring Points. Leave out `--hostname`: the name
    stays, and any other name is rejected. For AWS and Azure, ask for the
    deployment method first, as in [AWS and Azure](#5-aws-and-azure); it can
    differ from the old one:

    ```bash
    gcloud network-management network-monitoring-providers monitoring-points download-recreate-install-script \
      --network-monitoring-provider=PROVIDER_ID --location=global --project=PROJECT_ID \
      --monitoring-point=MONITORING_POINT_ID --output-file=WORK_DIR/PACKAGE && unzip -tq WORK_DIR/PACKAGE
    ```

    | Type | `PACKAGE` | Extra flag (`gcloud` 597.0.0 or later) |
    | :--- | :--- | :--- |
    | Compute Engine | `terraform.HOSTNAME.zip` | `--enable-private-connectivity` if it used Private Service Connect |
    | AWS | `cloudformation.HOSTNAME.zip` | `--cloud-deployment-type=terraform`, for `terraform.HOSTNAME.zip` |
    | Azure | `bicep.HOSTNAME.zip` | `--cloud-deployment-type=terraform`, for `terraform.HOSTNAME.zip` |

    If you need an extra flag and `gcloud` is older or rejects it, use the REST
    API: run the token and `curl` commands from [Terraform](#terraform), step 1,
    with this URL. `OPTION` is `privateConnectivityEnabled=true` or
    `cloudDeploymentType=TERRAFORM`:

    ```text
    https://networkmanagement.googleapis.com/v1/projects/PROJECT_ID/locations/global/networkMonitoringProviders/PROVIDER_ID/monitoringPoints/MONITORING_POINT_ID:downloadRecreateInstallScript?OPTION
    ```

    Then check the file with `unzip -tq` too, because an error can also come
    with `200`. If `unzip` reports that the file isn't a zip archive, it holds
    an error message, which you can read.
4.  **Remove the old VM** and everything deployed with it, such as a
    Marketplace deployment, stack, disk, or network interface, even if the VM
    itself is gone: two VMs with the same ID can cause monitoring issues, and
    leftovers can block the new deployment. If you can't check this yourself,
    ask the user.

    -   List what you'll delete, say that it's permanent, and wait for an
        explicit yes (`SKILL.md` Rule 4).
    -   Delete only that, with the commands in [Host Cleanup](#7-host-cleanup).
        Keep the policies and the AppNeta record. Then wait until the
        Monitoring Point is `OFFLINE`.

5.  **Deploy the package** like a new one, with the settings from step 2. Skip
    the download in the linked sections: `download-install-script` makes a
    package with a new ID.

    -   **Compute Engine**: only with [Terraform](#step-2-terraform-bundle).
        `generate-monitoring-point-config` and Google Cloud Marketplace
        register a new Monitoring Point. Set `network_tags` to the old VM's
        tags, and leave out `external_ipv4_addresses` if it had no external IP.
    -   **AWS or Azure**: as in [AWS and Azure](#5-aws-and-azure), but not with
        an AWS Quick-Create link.

    Extract a Terraform package into a new directory, such as
    `~/cni-mp-HOSTNAME-recreated`, and use it in all later commands:
    `~/cni-mp-HOSTNAME` can hold the state of the old deployment.
6.  **Confirm** with the polling loop that the same `MONITORING_POINT_ID` is
    `ONLINE`, usually 2-5 minutes after the VM is created. Then check in
    `monitoring-points list` that no second Monitoring Point has its name.
