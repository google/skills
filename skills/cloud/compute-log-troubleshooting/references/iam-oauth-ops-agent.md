# Missing IAM permissions, legacy OAuth scopes, and Ops Agent 403s

**Symptoms**: A startup script or application receives `403 PermissionDenied` or
`ACCESS_TOKEN_SCOPE_INSUFFICIENT` calling Secret Manager, Cloud Storage, or
BigQuery, or the Ops Agent stops ingesting logs and metrics.

## Important authorization considerations

1. **Ops Agent self-logging blind spot**: If the VM's service account lacks
   `roles/logging.logWriter`, Ops Agent receives `403 PermissionDenied` when
   calling `entries.write`—meaning **Ops Agent's own 403 errors cannot reach
   Cloud Logging**. Diagnose by checking missing
   `agent.googleapis.com/agent/uptime` metrics or inspecting
   `/var/log/google-cloud-ops-agent/subagents/logging-module.log`
   (`sudo journalctl -u google-cloud-ops-agent*`) inside the VM (see
   [Troubleshoot Ops Agent credentials](https://docs.cloud.google.com/logging/docs/agent/ops-agent/troubleshoot-credentials.md.txt)
   and
   [Troubleshoot Ops Agent data ingestion](https://docs.cloud.google.com/logging/docs/agent/ops-agent/troubleshoot-run-ingest.md.txt)).
2. **Legacy VM OAuth access scopes**: VMs created with legacy default OAuth
   scopes (`devstorage.read_only`, `logging.write`, `monitoring.write`) fail
   with `403 ACCESS_TOKEN_SCOPE_INSUFFICIENT` (`Insufficient Permission`) **even
   after granting the IAM role**. Inspect `serviceAccounts[0].scopes` via
   `gcloud compute instances describe` first. To recover, stop the VM, set the
   `https://www.googleapis.com/auth/cloud-platform` scope via
   `gcloud compute instances set-service-account` (see **Step B** below), and
   start the VM.

## Step A — Query Cloud Audit Logs and guest error logs

Avoid broad `textPayload:"403"` searches, which mostly match HTTP 403 web
traffic. Query **Cloud Audit Logs** for gRPC `PERMISSION_DENIED`
(`protoPayload.status.code=7`) on the VM's service account alongside guest
startup and agent error logs:

```bash
# 1. Check Cloud Audit Logs for API PERMISSION_DENIED (code=7) by the VM's service account:
gcloud logging read \
    'logName:"cloudaudit.googleapis.com" AND protoPayload.status.code=7 AND protoPayload.authenticationInfo.principalEmail="{service_account_email}" AND timestamp>="{start_time}"' \
    --project={project_id} --limit=20 \
    --format="table(timestamp, resource.type, protoPayload.serviceName, protoPayload.methodName, protoPayload.resourceName, protoPayload.status.message)"

# 2. Check guest OS and startup-script logs for SDK 403 or scope errors:
gcloud logging read \
    'resource.type="gce_instance" AND resource.labels.instance_id="{instance_id}" AND (textPayload:"PermissionDenied" OR textPayload:"ACCESS_TOKEN_SCOPE_INSUFFICIENT" OR textPayload:"403 Forbidden" OR jsonPayload.message:"PermissionDenied") AND timestamp>="{start_time}"' \
    --project={project_id} --limit=20 --format="json"
```

**Cloud Audit Logs empty-result caveats** (especially for Secret Manager and
Cloud Storage): Data Access audit logs are **disabled by default** for every
service except BigQuery, so data-plane `PERMISSION_DENIED` events appear only if
Data Access logging is enabled; reading Data Access logs in `_Default` requires
`roles/logging.privateLogViewer` (`roles/logging.viewer` silently omits them);
and audit logs are written to the **target resource's project**, which differs
from the VM's `{project_id}` in cross-project calls.

Via Cloud Logging `list_log_entries` tool arguments:
```json
{
  "resourceNames": ["projects/{project_id}"],
  "filter": "resource.type=\"gce_instance\" AND resource.labels.instance_id=\"{instance_id}\" AND (textPayload:\"PermissionDenied\" OR textPayload:\"ACCESS_TOKEN_SCOPE_INSUFFICIENT\" OR textPayload:\"403 Forbidden\") AND timestamp>=\"{start_time}\"",
  "pageSize": 20,
  "orderBy": "timestamp desc"
}
```

## Step B — Remediation (least privilege and scope fix; require approval)

- **Resource-scoped IAM bindings first**: Grant granular roles on the specific
  secret or bucket rather than project-wide roles (`roles/owner` and
  `roles/editor` are prohibited):
  ```bash
  # Secret Manager (resource-level least privilege):
  gcloud secrets add-iam-policy-binding {secret_name} --project={project_id} \
      --member="serviceAccount:{service_account_email}" --role="roles/secretmanager.secretAccessor"

  # Ops Agent telemetry (project-level logWriter and metricWriter):
  gcloud projects add-iam-policy-binding {project_id} \
      --member="serviceAccount:{service_account_email}" --role="roles/logging.logWriter"
  gcloud projects add-iam-policy-binding {project_id} \
      --member="serviceAccount:{service_account_email}" --role="roles/monitoring.metricWriter"
  ```
- **If `serviceAccounts[0].scopes` lacks `cloud-platform`**: After warning about
  stop downtime, ephemeral external IP release, and Local SSDs (pass
  `--discard-local-ssd=true`, or Preview `gcloud beta compute instances stop`
  with `--discard-local-ssd=false` on supported series, when stopping a VM with
  attached Local SSDs), stop the VM, set the `cloud-platform` scope so IAM
  governs access cleanly, and start it:
  ```bash
  gcloud compute instances stop {vm_name} --project={project_id} --zone={zone}
  gcloud compute instances set-service-account {vm_name} --project={project_id} --zone={zone} \
      --service-account={service_account_email} --scopes=https://www.googleapis.com/auth/cloud-platform
  gcloud compute instances start {vm_name} --project={project_id} --zone={zone}
  ```
