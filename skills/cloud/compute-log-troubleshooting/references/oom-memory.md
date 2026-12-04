# Memory exhaustion (Linux OOM killer and process crashes)

**Symptoms**: Application processes (`java`, `mysqld`, `python`, `node`) vanish
abruptly, HTTP 502 or 503 spikes occur, or SSH stops responding under load.

## Step A — Query Cloud Logging

Use `gcloud` CLI:
```bash
gcloud logging read \
    'resource.type="gce_instance" AND resource.labels.instance_id="{instance_id}" AND (log_id("syslog") OR log_id("serialconsole.googleapis.com/serial_port_1_output")) AND (textPayload:"Out of memory" OR textPayload:"oom-killer" OR textPayload:"oom_reaper" OR textPayload:"Killed process" OR jsonPayload.message:"Killed process") AND timestamp>="{start_time}"' \
    --project={project_id} --limit=20 --format="json"
```

Via Cloud Logging `list_log_entries` tool arguments:
```json
{
  "resourceNames": ["projects/{project_id}"],
  "filter": "resource.type=\"gce_instance\" AND resource.labels.instance_id=\"{instance_id}\" AND (textPayload:\"Out of memory\" OR textPayload:\"oom-killer\" OR textPayload:\"Killed process\") AND timestamp>=\"{start_time}\"",
  "pageSize": 20,
  "orderBy": "timestamp desc"
}
```

## Step B — Fallback if Cloud Logging returns zero entries

Inspect the live hypervisor serial ring buffer directly (no metadata enablement
required on running VMs):
```bash
gcloud compute instances get-serial-port-output {vm_name} --project={project_id} --zone={zone} --port=1
```

## Step C — Remediation (require explicit user confirmation)

1. Identify the terminated process ID (PID) and process (for example, `Out of
   memory: Killed process 4812 (mysqld)`) and tune its memory limits (such as
   JVM `-Xmx` or `innodb_buffer_pool_size`) or restart the systemd unit via SSH.
2. **Right-size machine memory**: If RAM is saturated while CPU utilization is
   low, prefer a **high-memory** shape in the same series (for example,
   `n2-highmem-2` or `e2-highmem-2` with 16 GB RAM rather than paying for extra
   vCPUs on `n2-standard-4` or `e2-standard-4`).
3. **Mandatory pre-stop warnings**: Before stopping the VM, warn the user that
   stopping causes **immediate downtime**, **releases ephemeral external IPs**
   (unless promoted to static), **erases attached Local SSD data**, and **must
   not be run directly on Managed Instance Group (MIG) VMs** (update the MIG's
   Instance Template instead). When a VM has attached Local SSDs,
   `gcloud compute instances stop` rejects the call unless you explicitly pass
   `--discard-local-ssd=true` (or Preview
   `gcloud beta compute instances stop ... --discard-local-ssd=false` on
   supported machine series to preserve Local SSD data; see
   [Stop and start a VM](https://docs.cloud.google.com/compute/docs/instances/stop-start-instance.md.txt)):

```bash
gcloud compute instances stop {vm_name} --project={project_id} --zone={zone}
# If Local SSDs are attached, add --discard-local-ssd=true (or use gcloud beta ... --discard-local-ssd=false):
gcloud compute instances set-machine-type {vm_name} --project={project_id} --zone={zone} --machine-type={new_machine_type}
gcloud compute instances start {vm_name} --project={project_id} --zone={zone}
```

Alternatively, execute via Compute Engine tools: `stop_instance` → poll
`get_zone_operation` until `DONE` → `set_instance_machine_type` → poll
`get_zone_operation` → `start_instance`.
