# Optional OpenTelemetry Collector Setup

Configure optional OpenTelemetry (OTel) collector infrastructure when
dual-routing ML Diagnostics telemetry to Prometheus, Loki, Grafana, or an
OTLP-compatible backend alongside Google Cloud Logging.

## 1. Infrastructure Prerequisites

1.  Deploy an **OpenTelemetry Collector** reachable from workload nodes over
    **OTLP gRPC (default port `4317`)**. The SDK's built-in
    `OTelMetricsExporter` and `OTelLogsExporter` hardcode OTLP gRPC and ignore
    `OTEL_EXPORTER_OTLP_PROTOCOL` (OTLP/HTTP on port `4318` works only when
    application code manually registers HTTP `MeterProvider` and
    `LoggerProvider` instances).
2.  *(Optional)* Provision downstream visualization/storage backends
    (Prometheus, Loki, Grafana) subscribed to the collector.
3.  Install the optional OTel SDK dependency in the workload environment
    (after user confirmation):

    ```bash
    pip install "google-cloud-mldiagnostics[otel]>=1.0.8,<2"
    ```

## 2. Runtime Environment Variables

Configure these standard OpenTelemetry runtime variables on workload nodes or
containers:

| Environment Variable | Purpose | Example |
| :--- | :--- | :--- |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | Collector OTLP endpoint URL | `http://otel-collector.monitoring.svc.cluster.local:4317` |
| `OTEL_METRIC_EXPORT_INTERVAL` | Metric export interval in milliseconds (OpenTelemetry SDK default `60000`, that is, 60 s; set lower such as `5000` for faster metric flush) | `5000` |
| `OTEL_EXPORTER_OTLP_INSECURE` | Set to `"true"` only for plaintext in-cluster transport | `true` |

*(To enable diagnostic logging from the OpenTelemetry Python SDK, configure
Python's standard `logging` module rather than setting `OTEL_LOG_LEVEL`, which
`opentelemetry-sdk` does not read from the environment.)*

> **Do not set `DIAGON_ENABLE_OTEL`:** The `google-cloud-mldiagnostics` Python
> SDK runtime does not read `DIAGON_ENABLE_OTEL`; OTel exporting is enabled
> through `metrics_exporter_config` (Section 4), not an environment variable.

## 3. Google Cloud OTel Exporter `default_log_name` Requirement

If the OpenTelemetry Collector forwards logs using the **Google Cloud
Exporter** (`googlecloud`), then you **MUST** set `log.default_log_name` in the
collector configuration. Without `default_log_name`, log records that omit the
`gcp.log_name` attribute are silently dropped by the exporter:

```yaml
exporters:
  googlecloud:
    project: "{project_id}"
    log:
      default_log_name: "mldiagnostics-otel"

service:
  pipelines:
    logs:
      receivers: [otlp]
      exporters: [googlecloud]
    metrics:
      receivers: [otlp]
      exporters: [googlecloud]
```

## 4. Activating OTel in Application Code

Enabling dual-routing in Python training code (`metrics_exporter_config`) is
application-side instrumentation and out of scope for infrastructure setup.
Refer to the
[ML Diagnostics SDK documentation](https://docs.cloud.google.com/tpu/docs/ml-diagnostics/sdk.md.txt)
for exact SDK configuration parameters.
