# Boot, startup script, SSH, and firewall log triage

## 1. Startup script failures

On Linux public images, startup scripts execute under
`google-startup-scripts.service` (`google_metadata_script_runner`; see
[Linux startup scripts](https://docs.cloud.google.com/compute/docs/instances/startup-scripts/linux.md.txt)).
Inspect `get-serial-port-output` or `log_id("syslog")` for
`google_metadata_script_runner` errors, or run
`sudo journalctl -u google-startup-scripts.service` inside the VM.

## 2. Unreachable SSH and serial port modes

See
[Viewing serial port output](https://docs.cloud.google.com/compute/docs/troubleshooting/viewing-serial-port-output.md.txt)
and
[Troubleshooting SSH errors](https://docs.cloud.google.com/compute/docs/troubleshooting/troubleshooting-ssh-errors.md.txt):

- **Read-only output (`get-serial-port-output`)**: Enabled by default on all
  running VMs—no metadata changes needed:
  ```bash
  gcloud compute instances get-serial-port-output {vm_name} --project={project_id} --zone={zone} --port=1
  ```
- **Cloud Logging persistence (`serial-port-logging-enable=true`)**: Retains
  serial output beyond 1 MB and across VM stops (`serial_port_1_output`), unless
  blocked by organization policy `constraints/compute.disableSerialPortLogging`:
  ```bash
  gcloud compute instances add-metadata {vm_name} --project={project_id} \
      --zone={zone} --metadata=serial-port-logging-enable=true
  ```
- **Interactive serial console (`serial-port-enable=TRUE`)**: Required only for
  `gcloud compute connect-to-serial-port` (needs a local guest password, is
  unsupported inside VPC Service Controls, and raises Security Command Center
  findings if left enabled—always disable after recovery).

## 3. Quick VPC Firewall Rules Logging block check

Confirm whether VPC Firewall Rules Logging recorded denied ingress or egress
packets on `gce_subnetwork` (for Identity-Aware Proxy (IAP) SSH via
`gcloud compute ssh {vm_name} --zone={zone} --tunnel-through-iap`, verify TCP
`22` is allowed from `35.235.240.0/20` and the caller holds
`roles/iap.tunnelResourceAccessor`; delegate multi-hop packet-drop or NAT
diagnostics to `google-cloud-networking-observability`):

```bash
gcloud logging read \
    'resource.type="gce_subnetwork" AND log_id("compute.googleapis.com/firewall") AND jsonPayload.instance.vm_name="{vm_name}" AND jsonPayload.disposition="DENIED" AND timestamp>="{start_time}"' \
    --project={project_id} --limit=20 \
    --format="table(timestamp, jsonPayload.connection.src_ip, jsonPayload.connection.dest_port, jsonPayload.rule_details.reference, jsonPayload.disposition)"
```
