# Disk space exhaustion (`No space left on device` or `ENOSPC`)

**Symptoms**: Database writes fail, services crash on startup, Ops Agent stops
forwarding logs, or `gcloud compute ssh` fails with `No usable temporary
directory found`.

## Contents

- [Step A: Query logs](#step-a-query-logs): Lines 13-33
- [Step B: Pre-resize checks](#step-b-pre-resize-checks): Lines 35-42
- [Step C: Snapshot and resize](#step-c-snapshot-and-resize): Lines 44-112

## Step A: Query logs

```bash
gcloud logging read \
    'resource.type="gce_instance" AND resource.labels.instance_id="{instance_id}" AND (textPayload:"No space left on device" OR textPayload:"ENOSPC" OR jsonPayload.message:"No space left on device") AND timestamp>="{start_time}"' \
    --project={project_id} --limit=20 --format="json"
```

Via Cloud Logging `list_log_entries` tool arguments:
```json
{
  "resourceNames": ["projects/{project_id}"],
  "filter": "resource.type=\"gce_instance\" AND resource.labels.instance_id=\"{instance_id}\" AND (textPayload:\"No space left on device\" OR textPayload:\"ENOSPC\") AND timestamp>=\"{start_time}\"",
  "pageSize": 20,
  "orderBy": "timestamp desc"
}
```

If SSH and Ops Agent are blocked by a 100%-full boot disk, confirm `"No space
left on device"` via `gcloud compute instances get-serial-port-output {vm_name}
--project={project_id} --zone={zone} --port=1`.

## Step B: Pre-resize checks

- **Irreversibility warning**: Persistent Disk and Google Cloud Hyperdisk
  volumes **can only be increased in size, never shrunk in-place**, and billed
  capacity charges persist continuously even while the VM is stopped.
- If SSH is reachable, check **block usage (`df -Th`)**, **inode exhaustion
  (`df -i`—100% `IUse%` triggers `No space left on device` even with free
  GiB)**, and **unlinked open files (`sudo lsof +L1`)** before resizing.

## Step C: Snapshot and resize

Request explicit user approval before running snapshot, resize, or partition
expansion commands. See
[Troubleshoot full disks and disk resizing](https://docs.cloud.google.com/compute/docs/troubleshooting/troubleshooting-disk-full-resize.md.txt),
[Modify Persistent Disk size](https://docs.cloud.google.com/compute/docs/disks/resize-persistent-disk.md.txt),
[Modify Hyperdisk size and performance](https://docs.cloud.google.com/compute/docs/disks/modify-hyperdisks.md.txt),
and
[Create snapshots](https://docs.cloud.google.com/compute/docs/disks/create-snapshots.md.txt):

1. **Back up the disk with a snapshot first, then resize online**:
   - Use `--source-disk-region={region}` and `--region={region}` instead of
     zonal flags for Regional Persistent Disks or Hyperdisk Balanced High
     Availability.
   - **Resize cooldown limits**: Hyperdisk Balanced and Hyperdisk Balanced High
     Availability can resize at most **twice within a 4-hour window**; Hyperdisk
     Extreme and Hyperdisk ML once every **4 hours**; and `pd-extreme` and
     Hyperdisk Throughput once every **6 hours**.
   - For **Hyperdisk** volumes, prefer `gcloud compute disks update --size=...`
     (which also updates `--provisioned-iops` or `--provisioned-throughput`
     atomically in the same cooldown window); use `gcloud compute disks resize`
     for Persistent Disk volumes:
     ```bash
     gcloud compute snapshots create {snapshot_name} --project={project_id} \
         --source-disk={disk_name} --source-disk-zone={zone}

     # Persistent Disk resize:
     gcloud compute disks resize {disk_name} --project={project_id} --zone={zone} --size={new_size_gb}

     # Hyperdisk resize (optionally combine with --provisioned-iops or --provisioned-throughput):
     gcloud compute disks update {disk_name} --project={project_id} --zone={zone} --size={new_size_gb}
     ```
2. **Automatic vs. manual partition and filesystem expansion**:
   - **Public image boot disks**: Compute Engine's guest agent **automatically
     expands the root partition and filesystem online** on public Linux and
     Windows images (except Fedora CoreOS and custom images)—check `df -Th`
     first. If a 100%-full boot disk prevented SSH and guest-agent execution,
     restart the VM after resizing the disk.
   - **Non-boot data disks, custom images, or failed auto-resize**: Never
     hardcode `/dev/sda1` or partition `1`. Verify `disks[].interface` (`NVME`
     vs. `SCSI`) from `gcloud compute instances describe`—`C3`, `C4`, `N4`,
     `G2`, `H3`, `A3`, `A4`, `M3`, `M4`, `Z3`, Arm VMs, and Encrypted-Memory
     VMs or Hyperdisk attachments on `N2` and `N2D` use NVMe (`/dev/nvme0n1`,
     partition separator `p`), while standard `E2` and SCSI disks use
     `/dev/sda`. Run `lsblk -f` and `df -Th` inside the VM to verify the exact
     `{device}`, `{partition_num}`, filesystem type, and `{mount_point}`:
     - **UEFI and GPT boot partition numbers**: On Compute Engine RHEL 9 UEFI
       and GPT public images, partition `1` (`/dev/nvme0n1p1`) is `/boot/efi`
       and `/` is partition `2` (`/dev/nvme0n1p2`), while LVM images place LVM
       on partition `3` (requiring `pvresize` and `lvextend` before extending
       the filesystem). Always confirm `{partition_num}` from `lsblk -f`.
     - **Unpartitioned non-boot data disks**: Non-boot data disks are commonly
       formatted directly on the raw device (for example, `/dev/nvme0n2`) with
       no partition table—skip `growpart` and extend the filesystem directly on
       the device (`resize2fs`) or `{mount_point}` (`xfs_growfs`).
     - **100%-full root disk `growpart` fix**: `growpart` fails when `/tmp` has
       0 bytes free unless `TMPDIR=/dev/shm` directs temp files to RAM. Always
       place `env TMPDIR=/dev/shm` **after** `sudo` (`sudo env TMPDIR=/dev/shm
       growpart ...`) because default `/etc/sudoers` (`Defaults env_reset`)
       strips environment variables placed before `sudo`:
       ```bash
       # Partitioned disk (verify {device}, {partition_num}, and {mount_point} via lsblk -f and df -Th):
       # Example on RHEL 9 NVMe root disk (/dev/nvme0n1, partition 2 -> /dev/nvme0n1p2):
       sudo env TMPDIR=/dev/shm growpart /dev/nvme0n1 {partition_num}
       # Extend ext4 (Debian or Ubuntu -- pass partition device, or raw device if unpartitioned):
       sudo resize2fs /dev/nvme0n1p{partition_num}
       # OR extend XFS (RHEL, Rocky Linux, CentOS, or SLES -- pass mount point such as / or /mnt/data):
       sudo xfs_growfs -d {mount_point}
       ```
