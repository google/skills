# SIEM Storage Tiering, Data Export API, BigQuery & DLP Anonymization

<!-- disableFinding(LINE_OVER_80) -->

This module provides data architecture retention models, tiering patterns, and export/rehydration specifications grounded in **OMB Memorandum M-26-14 Appendix B/C**, **DoD/NSA SIEM Practitioner Guidance** (May 2025), and independent enterprise SIEM architectural benchmarks.

## Contents

* [1. The Retention Architecture Paradox: Hot Searchable vs. Cold Retrievable](#1-the-retention-architecture-paradox-hot-searchable-vs-cold-retrievable): Lines 17-26
* [2. Eliminating Legacy SIEM Cold Rehydration ("Thaw Tax") and Compute Penalties](#2-eliminating-legacy-siem-cold-rehydration-thaw-tax-and-compute-penalties): Lines 29-40
* [3. Reference Storage Architecture: Google SecOps and GCS WORM Dual Replication](#3-reference-storage-architecture-google-secops-and-gcs-worm-dual-replication): Lines 43-51
* [4. Architectural TCO Evaluation Framework](#4-architectural-tco-evaluation-framework): Lines 54-66
* [5. Long-Term Data Export Options, GCS Lifecycle Tiering, BigQuery Retention and Prod-to-Dev DLP Anonymization](#5-long-term-data-export-options-gcs-lifecycle-tiering-bigquery-retention-and-prod-to-dev-dlp-anonymization): Lines 69-109

---

## 1. The Retention Architecture Paradox: Hot Searchable vs. Cold Retrievable

Across federal and international logging mandates, architects face a dual retention requirement:

* **Active Searchability Mandate (Hot Tier)**:
  * **OMB M-26-14 Appendix B**: Baseline logs must be **actively searchable for at least 6 months** to support Continuous Event Monitoring (CEM), real-time retro-hunting, and multi-month behavioral correlation.
* **Forensic Retrievability Mandate (Warm/Cold Tier)**:
  * **OMB M-26-14 Appendix B/C**: Baseline logs must be **retrievable for at least 12 months** for Threat Hunting, Investigation, Response, and Forensics (THIRF).
  * **Joint CSI (Aug 2024) & ASD/ACSC Guidance**: Recommend **18 months of retrievable log retention** because nation-state APT dwell times frequently exceed 200 days before initial indicator discovery.

---

## 2. Eliminating Legacy SIEM Cold Rehydration ("Thaw Tax") and Compute Penalties

Traditional SIEM architectures struggle to deliver 6-to-18 month retention economically when they decouple **ingest licensing** from **hot compute and storage**:

### A. Common Bottlenecks in Legacy SIEM Storage Tiering

1. **The 30-Day Hot Horizon Cliff**: Legacy cloud and on-premises SIEMs frequently include only 7 to 30 days of hot searchable storage in base ingestion tiers, requiring separate hot-storage expansion add-ons for 180-to-365-day searchability.
2. **The Cold Storage "Thaw Tax" (Rehydration Penalty)**: When teams offload logs into cold object storage after 30 days or drop high-volume sources entirely, incident investigations spanning multi-month dwell times face:
   * **Restore & Scan Overhead**: Per-volume data restore ("thaw") fees and ad-hoc query scan compute charges.
   * **Operational Latency**: Multi-hour or multi-day rehydration delays to re-index cold blobs into searchable tables during active incident response.
3. **Architectural Join & Search Ceilings**: Some log repositories enforce row join caps (such as a `100,000`-row JOIN ceiling) or subsearch timeouts that truncate results when correlating high-volume DNS/firewall telemetry against 12 months of identity logs.

---

## 3. Reference Storage Architecture: Google SecOps and GCS WORM Dual Replication

To satisfy both M-26-14 (`6m` searchable / `12m` retrievable) and Joint CSI / ACSC (`18m` retrievable) without rehydration friction, implement a **Two-Tier Dual-Replication Architecture**:

| Storage Tier | Target Platform | Retention Horizon | Query Latency & Capabilities | Cost Structure & Compliance Role |
| :--- | :--- | :--- | :--- | :--- |
| **Tier 1: Hot Active Analytics (CEM & THIRF)** | **Google SecOps (Hot-Indexed UDM + Raw)** | **365 Days (12 Months) Included Default** | **Sub-second search** across 100% of normalized UDM and indexed raw logs. Continuous YARA-L 2.0 multi-event rules, Entity Graph joins, and Mandiant/GTI retro-matching over the full 1-year window. | **Included in base ingestion** without separate 365-day hot-storage add-ons, per-query scan fees, or row join caps. Satisfies **100% of OMB M-26-14 6m Searchable AND 12m Retrievable mandates** in a single hot tier (see https://cloud.google.com/pricing). |
| **Tier 2: Sovereign Immutable Archive (Extended THIRF & Legal Hold)** | **Google Cloud Storage (GCS) Archive Class with Bucket Lock (WORM)** | **18 Months to 7+ Years** | Asynchronous batch retrieval or direct federated SQL query via BigQuery external tables without rehydrating into the SIEM. | **Low-cost Cloud Storage Archive object tier** (see https://cloud.google.com/storage/pricing). Simultaneous write via Bindplane OP Dual Replication satisfies **Joint CSI / ACSC 18-month dwell-time guidance** and SEC 17a-4 / FedRAMP High / IL5 immutable evidence rules. |

---

## 4. Architectural TCO Evaluation Framework

When evaluating SIEM data architecture economics across enterprise or public-sector workloads, assess total cost of ownership (TCO) across four structural drivers rather than isolated raw ingest rates:

| Cost & Capability Dimension | Google SecOps Architecture | Legacy Volume-Taxed SIEMs | Split Analytics + Cold Lake Tiers | Proprietary Endpoint-Coupled SIEMs |
| :--- | :--- | :--- | :--- | :--- |
| **1. 365-Day Hot Searchable Retention (M-26-14 Compliance)** | **365 days hot indexed search** included in standard ingestion. | Dedicated hot/warm indexer storage footprint and expansion licensing. | Separate per-month hot analytics retention surcharges beyond 30-90 days or offload to cold lake tiers. | Tiered hot-retention add-ons to extend active search beyond 30 days. |
| **2. Cold Rehydration ("Thaw Tax") & Search Compute** | **Zero cold restore fees** and no per-query scan charges within the 365-day hot window. | Compute and storage overhead for historical indexers and search heads. | Data restore fees and per-query scan charges when hunting across cold lake tiers. | Compute/search unit consumption on historical scans and correlation join limits. |
| **3. Integrated Security Stack Capabilities** | **Unified Platform**: Native SOAR, Mandiant + VirusTotal Threat Intelligence, Gemini AI, UEBA, and Bindplane OP. | Separate licensing and integration overhead for SOAR, threat intelligence, and UEBA modules. | Per-execution playbook orchestration, threat intelligence feeds, and AI compute billed separately. | Coupled endpoint agent dependencies or separate data/automation SKUs. |
| **4. Collection Edge Optimization** | **Bindplane OP**: Built-in edge filtering, deduplication, and Dual Replication to GCS WORM. | Third-party telemetry pipeline licensing often required to curb ingest overages. | Per-GB ingestion transformation rules for complex filtering. | Vendor-specific forwarders with limited multi-destination WORM routing. |

> **Practitioner Guidance (NSA/DoD May 2025 & CISA LRA Pattern 1/3 FinOps Math)**: Never size a SIEM solely on raw network flow volume. By deploying **Bindplane OP** at the edge (`Net_SIEM_Ingest_GB = Sum(Source_Raw_GB_i * (1 - Edge_Drop_Ratio_i))`) to drop `60-85%` of benign **`GCP_VPC_FLOW` allow-all flows**, **TCP `R`/`RA` state-flush teardowns**, and **CDN health checks (`GoogleHC`, `kube-probe`)** while routing **100% of unaltered raw logs to GCS Bucket Lock WORM** and Dual-Replicating high-signal security telemetry to Google SecOps (Pattern 2), organizations reduce total SIEM ingest volume by **35% to 55%** while increasing actionable detection coverage.

---

## 5. Long-Term Data Export Options, GCS Lifecycle Tiering, BigQuery Retention and Prod-to-Dev DLP Anonymization

When retaining or exporting telemetry beyond Google SecOps's 365-day hot search window, evaluate the 3 primary architectural paths and their operational guardrails:

| Export / Archive Path | Data Format & Scope | Throughput & Concurrency Limits | Regional & Storage Class Constraints | Primary Use Cases & Rehydration |
| :--- | :--- | :--- | :--- | :--- |
| **1. Enhanced Data Export API (`v1/{parent}/dataExports` to GCS)** | **Post-ingestion Raw Logs** (`.csv` batches inside `gs://<bucket>/<export_id>/`; filter by `includeLogTypes` or `ALL_TYPES` and `namespaces`). | Up to **`100 TB` per export job** (10x legacy `10 TB` cap); maximum **`3` concurrent export jobs** per tenant (`IN_QUEUE` / `PROCESSING`). | Destination GCS bucket **must reside in the exact same region or multi-region** as the Google SecOps tenant AND default to **`STANDARD`** storage class on landing. | Multi-year compliance archives (`secops-archiver` Cloud Scheduler + Cloud Workflows), legal holds, and prod-to-dev DLP sanitization (`secops-anonymization-pipeline`). |
| **2. Advanced BigQuery Export vs. Self-Managed BYOBQ** | **Parsed UDM Events (`datalake.events`)**, detection outcomes, entity graph, and ingestion metrics. | Continuous managed streaming export into BigQuery partitioned tables. | **Advanced BigQuery Export** (Google-managed linked dataset) **mirrors hot SecOps retention (`365 days`) and auto-purges partitions when hot data expires**. **Self-Managed BYOBQ** resides in the customer's GCP project with custom/unlimited partition expiration. | Multi-year SQL analytics, BI dashboards, and ML feature engineering. Untouched BYOBQ partitions automatically qualify for **BigQuery Long-Term Storage pricing** after **90 consecutive days**. |
| **3. Bindplane OP Direct Export & Rehydration Loop** | **Pre-ingestion Raw / OTLP JSON** forked at the collection edge (CISA LRA Pattern 2). | Real-time streaming fork at line rate with zero SIEM API concurrency limits. | Supports **any GCS region and any initial storage class** (`Standard`, `Nearline`, `Coldline`, `Archive`). | Real-time sovereign WORM archiving and selective forensic replay via a **Bindplane Rehydration Pipeline** stamped with an isolated `chronicle_namespace`. |

### A. Enhanced Data Export API (`v1/dataExports`) IAM, Same-Region `STANDARD` Landing & GCS Lifecycle Tiering

1. **Per-Tenant Export Service Account Discovery & IAM (`fetchServiceAccountForDataExport`)**:
   * Call `GET https://{region}-chronicle.googleapis.com/v1/projects/{project}/locations/{region}/instances/{instance}/dataExports:fetchServiceAccountForDataExport` to retrieve the tenant-specific export identity (`service-{project_number}@gcp-sa-chronicle...`).
   * Grant **`roles/storage.objectAdmin`** (or least-privilege **`roles/storage.objectUser`**, which includes `storage.objects.delete` for `.tmp` staging cleanup) plus **`roles/storage.legacyBucketReader`** (or another role granting `storage.buckets.get`, required by `CreateDataExport` pre-flight `GetBucketMetadata` / `TestIamPermissions` checks) on the destination GCS bucket.
2. **Why Destination Buckets Must Use `STANDARD` Default Storage Class, Shard Layout & Object Lifecycle Management**:
   * The `v1/dataExports` service requires the destination GCS bucket to be in the **exact same GCP region/multi-region** as the Google SecOps instance and configured with **`STANDARD` default storage class** (creating and deleting temporary staging files in `Nearline`, `Coldline`, or `Archive` buckets triggers 30/90/365-day early-deletion penalties).
   * Exports write uncompressed raw log lines (minimum window `endTime - startTime >= 1 hour`) into 0-indexed `logdata-<shard_index>.csv` shards capped at **`100 MB` per shard** under `gs://<bucket>/<dataExportId_no_hyphens>/<LOG_TYPE>/<YYYY>/<MM>/<DD>/<HH>/00/00/<execution_epoch_micros>/logdata-<shard_index>.csv`, accompanied on `FINISHED_SUCCESS` by an `exported_paths.txt` manifest (`dataExportStatus.exportedGlobPatterns`, `exportedVolume`, and `dataRbacFiltered`). Backfill historical windows via `secops-archiver` (`START_TIME`/`END_TIME` Cloud Run Job overrides).
   * Configure **GCS Object Lifecycle Management (`SetStorageClass`)** on the bucket to transition exported log objects automatically after landing (`0-30 days: Standard` -> `30-90 days: Nearline` -> `90-365 days: Coldline` -> `365+ days: Archive`), or enable **GCS Autoclass** when analytical teams periodically scan archived logs via BigLake external tables.
   * For cross-region disaster recovery (DR) decoupling, use **Storage Transfer Service (`STS`)** to replicate landed objects into a secondary regional/multi-region WORM bucket.

### B. Retaining and Querying UDM Beyond 365 Days in BigQuery & BigLake (Avoiding Auto-Purge)

* Because **Advanced BigQuery Export** uses a Google-managed project linked via BigQuery Sharing (Analytics Hub), **its table partitions are coupled to your hot Google SecOps retention window (`365 days`) and are automatically deleted when hot SecOps data expires**.
* To support **multi-year warm/cold retro-hunting (for example, 1 year hot plus 2 to 4 years warm/cold)** that remains queryable without manual rehydration or reparsing:
  1. **Warm Searchable UDM (`Self-Managed BYOBQ`)**: Export parsed UDM `datalake.events` directly to a customer-owned GCP project with a custom 36-to-60 month partition expiration; untouched partitions automatically qualify for **BigQuery Long-Term Storage pricing** after **90 consecutive days** (see https://cloud.google.com/bigquery/pricing).
  2. **Cold Searchable UDM (`GCS Archive / Autoclass` + `BigLake External Table` over Columnar `Parquet`)**: Schedule a BigQuery copy job or `EXPORT DATA OPTIONS(format='PARQUET', compression='SNAPPY')` before Month 12 rolls over into a Hive-partitioned (`gs://<bucket>/log_type=<TYPE>/dt=YYYY-MM-DD/*.parquet`) Regional GCS Archive or **GCS Autoclass** bucket mounted as a **BigLake External Table**. Because Parquet is columnar, targeted retro-hunts projecting only required UDM columns (`principal.ip`, `target.ip`, `metadata.event_timestamp`, `target.hostname`, `security_result.action`) scan a small fraction of total archived bytes compared to raw JSONL. For iterative multi-query investigations over a cold slice, materialize once via `CREATE TABLE investigation.temp_slice AS SELECT ...`.
  3. **Querying Warm/Cold UDM Directly from Google SecOps (`Google BigQuery` SOAR Response Integration)**: Configure `Content Hub > Response Integrations > Google BigQuery` using keyless **Workload Identity** (grant `roles/iam.serviceAccountTokenCreator` to the SOAR workload identity on a customer Service Account with `roles/bigquery.user`, `roles/bigquery.dataViewer`, and `roles/serviceusage.serviceUsageConsumer`). Analysts and playbooks can invoke **`Execute Query`** directly from a SecOps Case Wall to sweep multi-year BigQuery/BigLake UDM tables and attach results to the investigation without rehydrating.
  4. **Extended Native Hot Retention**: When operational requirements demand multi-year native UDM Search and YARA-L retro-hunts inside the SIEM console, extend native hot retention up to 5 years via Google SecOps extended retention capacity options.

### C. Bindplane Forensic Rehydration Namespace & `< 60 MB` Sensitive Data Protection (`Cloud DLP`) Anonymization (`secops-anonymization-pipeline`)

1. **Hard License Expiration Constraint on `metadata.event_timestamp` & Intra-Window Bindplane Rehydration**:
   * **Critical Constraint**: Google SecOps enforces UDM event retention based on parsed **`metadata.event_timestamp`** (whereas raw logs are purged by ingestion timestamp). Once a log's `metadata.event_timestamp` is older than the tenant's licensed retention window (default 12 months / 365 days), **it cannot be rehydrated back into Google SecOps for UDM Search or detection rules** (and overwriting original event timestamps with current ingestion time corrupts forensic timelines and triggers false-positive live detections).
   * **Intra-Window Replay via Isolated `chronicle_namespace`**: For filtered noisy logs (for example, firewall `ALLOW` logs dropped at the edge) whose `metadata.event_timestamp` is **still inside the active licensed SecOps retention window**, replay them from GCS via a **Bindplane Rehydration Pipeline** stamped with a dedicated **`chronicle_namespace`** (for example, `incident-2026-forensics` or `rehydrated-audit-2025`) on the Google SecOps Standardization Processor. Analysts can query the rehydrated telemetry in UDM Search (`principal.namespace = "incident-2026-forensics"`) without triggering false-positive production YARA-L alerts. For logs older than the licensed retention window, query them in-place via **BigQuery / BigLake** or batch object scans.
2. **Production-to-Dev Log Sanitization (`secops-anonymization-pipeline`)**:
   * To populate a non-production Google SecOps development/testing tenant with realistic customer telemetry while stripping PII/secrets:
     1. Trigger `POST /v1/{parent}/dataExports` from the production tenant to a staging GCS bucket.
     2. Run a Cloud Run job (`split-csv-files`) that extracts raw log lines from the exported CSVs and splits them into **`.log` chunks strictly `< 60 MB`** (enforcing the **Sensitive Data Protection [Cloud DLP] per-file inspection size limit**).
     3. Execute an asynchronous **Sensitive Data Protection (Cloud DLP) storage job (`projects.dlpJobs.create`)** combining an `InspectTemplate` and `DeidentifyTemplate` (`CryptoDeterministicConfig` / `RedactConfig` / `ReplaceWithInfoTypeConfig`) to write sanitized `.log` files to an output GCS bucket.
     4. Re-ingest the sanitized logs into the development Google SecOps tenant via the Ingestion API (`POST /v1alpha/{parent}/logTypes/{log_type}/logs:import` or `chronicle.ingest_log` in **`1,000`-line batches** under the `4 MB` payload cap) bound to a registered `forwarder_id`.
