# Limits, quotas, out-of-scope routing, and escalation

-   [Quotas and usage limits](#quotas-and-usage-limits): Lines 9-25
-   [Request a quota increase](#request-a-quota-increase): Lines 27-34
-   [Out-of-scope routing (Artifact Analysis and sibling products)](#out-of-scope-routing-artifact-analysis-and-sibling-products): Lines 36-46
-   [Accidental repository or artifact deletion](#accidental-repository-or-artifact-deletion): Lines 48-60
-   [Escalate to Cloud Customer Care](#escalate-to-cloud-customer-care): Lines 62-84

## Quotas and usage limits

Check [Quotas and limits](https://docs.cloud.google.com/artifact-registry/quotas.md)
for live values, because limits change over time:

| Quota or limit | Default / documented value | Notes |
| :--- | :--- | :--- |
| Requests per minute per project per region/multi-region | `60,000` RPM | Adjustable via Cloud Quotas |
| Write requests per minute per project per region/multi-region | `18,000` RPM | Docker push/pull triggers multiple HTTP requests |
| Delete requests per minute per project per region/multi-region | `18,000` RPM | Cleanup policy deletions count toward this quota |
| Repository create/delete operations per region per minute | `30` | Regional control-plane limit |
| Cleanup policies per repository | `10` | Standard and remote repositories only |
| Cleanup policy deletions per repository per day | See live [Quotas and limits](https://docs.cloud.google.com/artifact-registry/quotas.md#limits) | Runs periodically (~1 day cycle) |
| Remote repository max retrieval per request | `9.9 GB` | Per-request upstream fetch limit |
| Public upstream host reads per org, per region, per minute | Default `600`, Docker Hub `600`, `proxy.golang.org` `600`, PyPI `1,200`, npm `1,800`, Maven Central `3,000`, Go Module Proxy `10,000` | Applies to unauthenticated public remote upstreams |
| Virtual repository upstream limits | `30` upstream policies; `250` total resolutions/request; `30` remote resolutions/request | Upstreams must share location and format |
| Format-specific listing API limit | `10,000` items | Docker `/v2/.../tags/list` and language Simple APIs truncate above `10,000`; use `gcloud artifacts` instead |

## Request a quota increase

The user submits quota adjustment requests directly; never submit them on the
user's behalf. In the Google Cloud console, open **IAM & Admin > Quotas &
System Limits**, filter by `Service: Artifact Registry API`
(`artifactregistry.googleapis.com`), select the target regional or
multi-regional quota, and click **Edit**
([Request a quota increase](https://docs.cloud.google.com/artifact-registry/quotas.md#request_a_quota_increase)).

## Out-of-scope routing (Artifact Analysis and sibling products)

This skill covers **Core Artifact Registry** only. If the issue is in one of
these areas, explain the boundary and point to the right resource:

| Topic | Route to |
| :--- | :--- |
| Vulnerability scanning (OS/language CVEs), On-Demand Scanning, SBOM generation, Binary Authorization attestations | [Artifact Analysis overview](https://docs.cloud.google.com/artifact-analysis/docs/artifact-analysis.md), [Automatic scanning](https://docs.cloud.google.com/artifact-analysis/docs/enable-automatic-scanning.md), [On-Demand Scanning](https://docs.cloud.google.com/artifact-analysis/docs/enable-ods.md) |
| Cloud Build trigger failures, build steps, or worker pools | [Cloud Build troubleshooting](https://docs.cloud.google.com/build/docs/troubleshooting.md) (or `cloud-build-basics` for basic trigger setup) |
| GKE Pod runtime crashes (`CrashLoopBackOff`, `OOMKilled`) after image pull succeeds | `gke-workload-troubleshooting` |
| End-to-end CI/CD pipeline design | `google-cicd-pipeline-design` |

## Accidental repository or artifact deletion

Artifact Registry does **not** have a self-service restore or undelete feature
for deleted repositories or deleted artifact versions.

-   **Primary recommendation:** Re-push or rebuild the artifacts from CI/CD or
    source repositories into a new or existing repository, which is fastest and
    avoids inconsistent state.
-   **If the user cannot rebuild and wants to request best-effort support
    investigation for a recently deleted repository:** Warn the user **NOT to
    re-create the repository with the same name** and **NOT to push images to
    it**, then draft the Cloud Customer Care evidence bundle below with the
    project ID, location, repository ID, and approximate UTC deletion time.

## Escalate to Cloud Customer Care

Escalate to [Cloud Customer Care](https://cloud.google.com/support) when
Service Health reports an incident, when requests fail repeatedly with `500` or
`503` despite verified credentials and IAM permissions, or after accidental
deletion when rebuilding is impossible. Fill in every detail the user already
provided (project ID, location, repository ID, and exact or approximate UTC
time) rather than leaving template placeholders, redact all tokens, passwords,
and keys, and let the user submit the case:

```text
Product: Artifact Registry
Project ID and number: {project_id} / {project_number}
Location and repository ID: {location} / {repository}
Repository format and mode: {format} / {mode}
Failing command or client URI: {command_or_uri}
HTTP status and verbatim error (redacted): {status_and_error}
Caller identity (user/SA email): {principal}
Time window (UTC): {start_utc} to {end_utc}
Audit log query used: gcloud logging read 'protoPayload.serviceName="artifactregistry.googleapis.com" AND timestamp>="{start_utc}" AND timestamp<="{end_utc}"' --project={project_id} --limit=20
Recent changes: {changes}
Steps already taken: {steps}
```
