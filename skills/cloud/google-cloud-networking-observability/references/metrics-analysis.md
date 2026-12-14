# Networking Metrics Reference

Use Cloud Monitoring (`list_timeseries` MCP or the v3 REST API via `curl`) to
analyze network latency (RTT), VM throughput, and active probing SLO metrics.

## Contents

-   [1. Standard Networking Metrics](#1-standard-networking-metrics) (lines 13-52)
-   [2. REST API Query Pattern (`curl`)](#2-rest-api-query-pattern-curl) (lines 54-104)
-   [3. Dynamic Metric Discovery (Unlisted Metrics Only)](#3-dynamic-metric-discovery-unlisted-metrics-only) (lines 106-142)
-   [4. Reference Documentation](#4-reference-documentation) (lines 144-147)

## 1. Standard Networking Metrics

Use these monitored resource types, metric kinds, labels, and aligners directly
without querying `metricDescriptors` first:

-   **Internal and External VM Latency (`resource.type="gce_instance"`)**:
    -   `networking.googleapis.com/vm_flow/rtt` (VM-to-VM within Google Cloud)
        and `networking.googleapis.com/vm_flow/external_rtt` (internet traffic)
        — `DELTA` `DISTRIBUTION`.
    -   **Region Scoping and Peer Labels**: Local VM zone is
        `resource.labels.zone` (filter a region with
        `resource.labels.zone = starts_with("{region}-")`). For internal
        `vm_flow/rtt`, peer location labels are `metric.labels.remote_region`
        and `metric.labels.remote_zone` (note: cross-project peers outside the
        same organization, not connected via Shared VPC or VPC Network Peering,
        or with cross-project metrics disabled are redacted to
        `"REMOTE_IS_EXTERNAL"`). For internet `vm_flow/external_rtt`, peer
        labels are `remote_continent`, `remote_country`, `remote_region`, and
        `remote_city` (`remote_zone` does not exist on `vm_flow/external_rtt`
        and returns HTTP `404 NOT_FOUND`).
    -   **Alignment**: Always align `DISTRIBUTION` RTT metrics with
        `perSeriesAligner=ALIGN_PERCENTILE_50` (and optional
        `crossSeriesReducer=REDUCE_MEAN` or `REDUCE_PERCENTILE_50` when
        aggregating across VMs in a region) to obtain a scalar numeric latency.
-   **Cross-Zone Baseline Latency and Active Probing
    (`networking.googleapis.com`)**:
    -   `networking.googleapis.com/all_gcp/vm_traffic/zone_pair_median_rtt`
        (`resource.type="networking.googleapis.com/Location"`, `GAUGE` `DOUBLE`
        in `ns`, `ALIGN_MEAN`; labels `remote_region`, `remote_zone`,
        `protocol`) — Google Cloud baseline VM-to-VM median RTT per zone pair.
    -   `networking.googleapis.com/cloud_netslo/active_probing/probe_count`
        (`resource.type="gce_zone_network_health"`, `DELTA` `INT64`,
        `ALIGN_SUM`; labels `remote_zone`, `remote_region`,
        `remote_location_type`, `protocol`, `result`).
-   **VM Throughput and Packets (`resource.type="gce_instance"`)**:
    -   `compute.googleapis.com/instance/network/sent_bytes_count`,
        `received_bytes_count`, `sent_packets_count`, `received_packets_count`
        — `DELTA` `INT64` (`ALIGN_SUM` or `ALIGN_RATE`).
-   **Cloud VPN and Cloud Router Metrics**: See
    [vpn-and-router-analysis.md](vpn-and-router-analysis.md).

## 2. REST API Query Pattern (`curl`)

When Cloud Monitoring MCP (`list_timeseries`) is unavailable, query the v3 REST
API directly (`gcloud monitoring` only manages dashboards, alert policies,
channels, snoozes, and uptime checks, with no command to read time series).
Set `{alignment_period}` (such as `3600s` or `300s`) and `{per_series_aligner}`
to match the metric's kind and value type in Section 1 (`ALIGN_PERCENTILE_50` is
valid only for `DISTRIBUTION` metrics such as RTT; use `ALIGN_MEAN` for `GAUGE`
`DOUBLE` and `ALIGN_SUM` or `ALIGN_RATE` for `DELTA` `INT64`). Omit `pageSize`
so Cloud Monitoring uses its `100,000`-point default per page (paginate with
`pageToken` if `nextPageToken` is returned). Authenticate with the active
`gcloud` account first, falling back to Application Default Credentials only
when the user token is empty or rejected with HTTP `401` (such as
client-certificate-bound tokens):

```bash
# Include the User-Agent suffix from references/attribution.md when executing directly.
(
  RESP=$(mktemp) || exit 1
  trap 'unset TOKEN; rm -f "$RESP"' EXIT
  fetch_ts() {
    : >"$RESP"
    printf 'header = "Authorization: Bearer %s"\n' "$1" | \
      curl -sS --max-time 30 -K - -o "$RESP" -w '%{http_code}' -G \
        --data-urlencode 'filter=metric.type="{metric_type}" AND resource.type="{resource_type}"' \
        --data-urlencode "interval.startTime={start_time}" \
        --data-urlencode "interval.endTime={end_time}" \
        --data-urlencode "aggregation.alignmentPeriod={alignment_period}" \
        --data-urlencode "aggregation.perSeriesAligner={per_series_aligner}" \
        -- "https://monitoring.googleapis.com/v3/projects/{project_id}/timeSeries"
  }
  TOKEN=$(gcloud auth print-access-token --quiet || true)
  STATUS=""
  if [ -n "$TOKEN" ]; then
    STATUS=$(fetch_ts "$TOKEN") || true
  fi
  if [ -z "$TOKEN" ] || [ "$STATUS" = "401" ]; then
    TOKEN=$(gcloud auth application-default print-access-token --quiet 2>/dev/null || true)
    if [ -n "$TOKEN" ]; then
      STATUS=$(fetch_ts "$TOKEN") || true
    fi
  fi
  if [ "$STATUS" = "200" ]; then
    cat "$RESP"
  else
    echo "HTTP status: ${STATUS:-none}" >&2
    cat "$RESP" >&2
    exit 1
  fi
)
```

## 3. Dynamic Metric Discovery (Unlisted Metrics Only)

Only query `metricDescriptors` (`list_metric_descriptors` MCP or REST `curl`)
when investigating a metric not listed above:

```bash
# Include the User-Agent suffix from references/attribution.md when executing directly.
(
  RESP=$(mktemp) || exit 1
  trap 'unset TOKEN; rm -f "$RESP"' EXIT
  fetch_md() {
    : >"$RESP"
    printf 'header = "Authorization: Bearer %s"\n' "$1" | \
      curl -sS --max-time 30 -K - -o "$RESP" -w '%{http_code}' -G \
        --data-urlencode 'filter=metric.type=starts_with("{prefix}")' \
        -- "https://monitoring.googleapis.com/v3/projects/{project_id}/metricDescriptors"
  }
  TOKEN=$(gcloud auth print-access-token --quiet || true)
  STATUS=""
  if [ -n "$TOKEN" ]; then
    STATUS=$(fetch_md "$TOKEN") || true
  fi
  if [ -z "$TOKEN" ] || [ "$STATUS" = "401" ]; then
    TOKEN=$(gcloud auth application-default print-access-token --quiet 2>/dev/null || true)
    if [ -n "$TOKEN" ]; then
      STATUS=$(fetch_md "$TOKEN") || true
    fi
  fi
  if [ "$STATUS" = "200" ]; then
    jq -r '.metricDescriptors[]? | "\(.type) (\(.metricKind)/\(.valueType)): \(.description)"' "$RESP"
  else
    echo "HTTP status: ${STATUS:-none}" >&2
    cat "$RESP" >&2
    exit 1
  fi
)
```

## 4. Reference Documentation

-   [Google Cloud metrics list](https://docs.cloud.google.com/monitoring/api/metrics_gcp.md)
-   [Query time-series data](https://docs.cloud.google.com/monitoring/custom-metrics/reading-metrics.md)
