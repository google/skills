# BigQuery Troubleshooting: Operations, Data Governance and Connectors

Operation-specific access checklists (`QUERY`, `LOAD`, `EXTRACT` /
`EXPORT DATA`, `COPY` / `CLONE` / `SNAPSHOT`), External / BigLake / Iceberg /
BigQuery Omni connectors, Column-Level Security (CLS), Row-Level Security (RLS),
and Transfers, BigQuery Studio, BigQuery sharing (formerly Analytics Hub),
BigQuery Storage Read API, and Driver rules. For intake routing, Cloud Audit
Logs, Policy Troubleshooter `v3`, manual Identity and Access Management (IAM)
fallback, Masked 404s, Authorized Views/Datasets/Routines, IAM Deny/organization
policies, VPC Service Controls, customer-managed encryption keys (CMEK), and
confidence tiers, see
[the access triage, IAM, perimeters, and CMEK guide](access_triage_iam.md).

## Table of Contents

-   [1. Operation-Specific Access Checklists](#1-operation-specific-access-checklists)
    (Lines 37-199)
    -   [1.1 Query, DML, DDL and INFORMATION_SCHEMA](#11-query-dml-ddl-and-information_schema)
        (Lines 39-84)
    -   [1.2 Load, Streaming, CDC and Push Sinks](#12-load-streaming-cdc-and-push-sinks)
        (Lines 86-117)
    -   [1.3 Extract, EXPORT DATA, Models and Reverse ETL](#13-extract-export-data-models-and-reverse-etl)
        (Lines 119-163)
    -   [1.4 Copy, Clones, Snapshots and Model Copies](#14-copy-clones-snapshots-and-model-copies)
        (Lines 165-199)
-   [2. External Tables, Column Security and Row-Level Security](#2-external-tables-column-security-and-row-level-security)
    (Lines 201-406)
    -   [2.1 External, BigLake, Iceberg, ObjectRef and BigQuery Omni](#21-external-biglake-iceberg-objectref-and-bigquery-omni)
        (Lines 203-299)
    -   [2.2 Column Security, Data Policies, Masking and AEAD](#22-column-security-data-policies-masking-and-aead)
        (Lines 301-367)
    -   [2.3 Row-Level Security, Time Travel and History](#23-row-level-security-time-travel-and-history)
        (Lines 369-406)
-   [3. Transfers, BigQuery Studio, BigQuery sharing, BigQuery Storage Read API and Drivers](#3-transfers-bigquery-studio-bigquery-sharing-bigquery-storage-read-api-and-drivers)
    (Lines 408-486)

## 1. Operation-Specific Access Checklists

### 1.1 Query, DML, DDL and INFORMATION_SCHEMA

1.  **Compute & Reservations:** Check `bigquery.jobs.create` on
    `{billing_project_id}` (+ `jobs.createGlobalQuery` for Global Queries; named
    `SET @@reservation` overrides need `reservations.use` and fail below
    `ENTERPRISE_PLUS` when default is `ENTERPRISE_PLUS`, whereas
    `SET @@reservation = 'none'` skips `reservations.use` and requires
    project/organization `region-{loc}.reservation_override_mode` =
    `'ALLOW_ANY_OVERRIDE'`).
2.  **Recursive Expansion & Scoping:** Extract tables, views, MVs, routines
    (`UDF`, `TVF`, `CALL`), and `MODEL`s, ignoring CTEs and `SAFE.*`, `NET.*`,
    `KEYS.*`, `AEAD.*`, `ML.*`, `AI.*`, `OBJ.*`, `ST_*`, `JSON_*`.
    -   *Default project:* Unqualified `dataset.object` in root SQL resolves to
        `{billing_project_id}`; inside a `VIEW`, `MATERIALIZED_VIEW`, or
        `ROUTINE` body, it resolves to **that object's own host project**.
    -   *Dual-reference:* Table `T` at both root `level 0` and child
        `level >= 1` still requires direct `tables.getData` for `level 0`.
    -   *Wildcards (`` `proj.ds.prefix_*` ``):* Do **not** flag `bq show`
        `Not found` on `*` as Masked 404 (check `bq ls`). Wildcards require
        **dataset-level** `tables.getData` (table ACLs fail!), identical
        effective tags across matched tables, and no RLS or `Masked Reader`-only
        CLS.
3.  **Destinations:** Skip anonymous `_{hash}` datasets. Existing tables need
    `tables.updateData` (+ `tables.{create,update}` on
    `CREATE OR REPLACE TABLE`; + `tables.delete` on `DROP TABLE` or when setting
    expiration options), Allow/Deny, CMEK (`useToDecrypt`+`useToEncrypt`), RLS
    `FILTER USING (TRUE)` on `UPDATE`/`DELETE`/`MERGE`/`TRUNCATE`, and CLS
    `Fine-Grained Reader` on scanned protected columns in mutating DML (`CTAS`
    allows `Masked Reader` unless referenced by a subquery RLS policy). New
    tables need **both** `tables.{create,updateData}` on dataset + dataset
    default CMEK.
4.  **`INFORMATION_SCHEMA` & Sessions:** `TABLES` and `TABLE_OPTIONS` require
    **both** `tables.{get,list}` **and** `routines.{get,list}` (custom roles
    missing `routines.*` fail on `TABLES` while `COLUMNS` works!).
    `JOBS_BY_PROJECT`/`ORGANIZATION` need `jobs.listAll`; `RESERVATIONS*` needs
    `reservations.list` and `ASSIGNMENTS*` needs `reservationAssignments.list`
    on admin project; column-attached data policies/governance tags appear in
    `COLUMNS`/`COLUMN_FIELD_PATHS` (`data_policies`, `data_governance_tags`,
    needing `tables.{get,list}`), while project-level data policy definitions
    use the Data Policy REST API (`bigquery.dataPolicies.{get,list}`);
    `{PROJECT,ORGANIZATION}_OPTIONS_CHANGES` and enabling
    `enable_info_schema_storage` via `ALTER PROJECT/ORGANIZATION SET OPTIONS`
    need `bigquery.config.update` (`roles/bigquery.admin` — **not**
    `resourceAdmin`), while querying `TABLE_STORAGE` once enabled needs
    `tables.{get,list}` (`roles/bigquery.metadataViewer`). Sessions reject
    non-owners.

### 1.2 Load, Streaming, CDC and Push Sinks

1.  **Destination & Load Traps:** Needs `jobs.create` + `tables.updateData` +
    `tables.create` (unless `CREATE_NEVER`) + `tables.update` (`WRITE_TRUNCATE`
    / `schemaUpdateOptions`). **Expiration trap:** Setting or updating table
    `expirationTime` or partition `expirationMs` (`bq update --expiration`,
    `tables.patch`/`update`, or `ALTER TABLE` / `LOAD DATA OVERWRITE`
    `OPTIONS(expiration_timestamp=...)`) requires **`bigquery.tables.delete`**.
    **`WRITE_TRUNCATE` tag trap:** `WRITE_APPEND` skips CLS, but
    `WRITE_TRUNCATE` (`bq load --replace` / `LOAD DATA OVERWRITE`) replaces
    policy tags, requiring **`bigquery.tables.setCategory`**
    (`roles/bigquery.dataOwner` or `admin` — **`dataEditor` fails!**) +
    `datacatalog.taxonomies.get` when `--schema` attaches tags.
2.  **Cloud Storage, Cross-Cloud (`WITH CONNECTION`) & Iceberg:** Cloud Storage
    needs `storage.{objects,buckets}.get` (+ **`objects.list` on `*`
    wildcards**; missing `buckets.get` misassumes `US`; customer-supplied
    encryption keys (CSEK) and wildcard `DATASTORE_BACKUP` unsupported).
    Cross-cloud `LOAD DATA ... WITH CONNECTION` needs `connections.use`, **same
    Google Cloud project** for connection and dataset, AWS
    `s3:{ListBucket,GetObject}` (+ `kms:Decrypt`) or Azure
    `Storage Blob Data Reader`, and VPC Service Controls
    `externalResource.read`. BigLake Iceberg supports `WRITE_APPEND` only
    (`connections.delegate` on create) and needs `bqcx-...` `buckets.get` +
    `objects.{get,list,create,delete}`.
3.  **Streaming, CDC & Push Sinks:** BigQuery Storage Write API & `insertAll`
    need `tables.updateData` (+ `{tables,datasets}.get` on `insertAll`, +
    **`tables.create`** for `templateSuffix`; blocked in Sandbox). Streaming CDC
    (`UPSERT`) also needs **`tables.getData`**, RLS `FILTER USING (TRUE)`, and
    CLS **`fineGrainedGet` on Primary Key columns**! Push sinks (Cloud Logging,
    Cloud Trace, Pub/Sub, Datastream, Google Analytics 4) need sink
    `writer_identity` `roles/bigquery.dataEditor` + Domain Restricted Sharing +
    VPC Service Controls.

### 1.3 Extract, EXPORT DATA, Models and Reverse ETL

1.  **`EXTRACT` vs. `EXPORT DATA` vs. `EXPORT MODEL`:** API `EXTRACT`
    (`bq extract`) checks **`bigquery.tables.export`** + `jobs.create`
    (views/Iceberg unsupported). SQL `EXPORT DATA` runs as `QUERY` checking
    **both `bigquery.tables.getData` and `bigquery.tables.export`** on
    referenced tables (custom roles with `getData` alone fail!). Model exports
    check **`bigquery.models.export`** + `jobs.create` +
    `storage.objects.create`.
2.  **Cloud Storage Destination Traps:** Shard retries overwrite partial files,
    requiring **both `storage.objects.{create,delete}`**
    (`roles/storage.objectUser` or `roles/storage.objectAdmin`; write-only
    `roles/storage.objectCreator` fails intermittently!). Cloud Storage
    Retention / Hold blocks overwrites with
    `Access Denied: BigQuery BigQuery: Permission error`. Cloud Storage CMEK
    needs
    `service-{storage_proj_num}@gs-project-accounts.iam.gserviceaccount.com`
    `roles/cloudkms.cryptoKeyEncrypterDecrypter` (`useToEncrypt` +
    `useToDecrypt`). CLS exports unmasked (`Fine-Grained Reader`), masked
    (`Masked Reader`), or `403`. BigQuery sharing `RestrictedExportConfig`,
    Clean Rooms, and Restricted Sharing block exports; Google Drive fails in VPC
    Service Controls or without the Google Drive SDK.
3.  **Cross-Cloud & Reverse ETL `EXPORT DATA`:**
    -   *BigQuery Omni S3 / Azure:* `connections.use` + VPC Service Controls
        `externalResource.write`; AWS `s3:PutObject` (**S3 `Deny` rules
        requiring `s3:x-amz-server-side-encryption` headers break BigQuery Omni
        `PutObject`** — use bucket default encryption!); Azure
        `Storage Blob Data Contributor`.
    -   *Spanner (`CLOUD_SPANNER`):* Enterprise/Plus (`QUERY`/`CONTINUOUS`), no
        Assured Workloads; caller `roles/spanner.viewer` +
        `roles/spanner.databaseUser` (or `bqcx-...`
        `roles/spanner.databaseUser`). *Bigtable (`CLOUD_BIGTABLE`):*
        Enterprise/Plus; `roles/bigtable.user` (**+ `roles/bigtable.admin` if
        `auto_create_column_families`**).
    -   *Pub/Sub (`CLOUD_PUBSUB`):* Continuous Query (`CONTINUOUS`
        Enterprise/Plus) with **custom SA only** (EUC rejected); caller `actAs`;
        SA needs `tables.{export,getData}` (+ `overrideTimeTravelRestrictions`
        if `APPENDS` table ever had RLS) + `roles/pubsub.viewer` &
        `roles/pubsub.publisher`.
    -   *AlloyDB for PostgreSQL (`ALLOYDB`):* Batch Enterprise/Plus;
        `connections.use`;
        **`service-{proj_num}@gcp-sa-bigqueryconnection.iam.gserviceaccount.com`
        needs `roles/alloydb.client`**; DB user needs `CONNECT`, `USAGE`,
        `INSERT` (+ `UPDATE`, `SELECT`, `TEMPORARY` if target has
        `PRIMARY KEY`/`UNIQUE`, even in `APPEND` due to `UPSERT` shard retry!).

### 1.4 Copy, Clones, Snapshots and Model Copies

1.  **Table vs. Model `COPY`:** Table `COPY` needs `jobs.create`, source
    `tables.{get,getData}`, destination `tables.{create,updateData}` (+ `update`
    on `WRITE_TRUNCATE`). **Model `COPY`** checks **`models.{getData,create}`**.
    Blocked on egress-restricted shared datasets.
2.  **RLS, CLS & Tag Traps:** RLS source (`COPY`/`CLONE`/`SNAPSHOT`) needs
    **`FILTER USING (TRUE)`** + source `rowAccessPolicies.{list,getIamPolicy}` +
    destination `rowAccessPolicies.{list,create,setIamPolicy}`
    (`roles/bigquery.dataEditor` fails!). CLS source rejects `Masked Reader`
    (needs unmasked `Fine-Grained Reader` on all protected columns).
    Cross-region `COPY` fails on policy tags / column data policies / column
    governance tags (CLS), table tags, and **cross-project** RLS tables
    (same-project cross-region `COPY` is allowed and copies RLS policies).
    New-table copy/clone/snapshot of tagged tables requires
    **`bigquery.tables.createTagBinding`** on the destination dataset/project
    (`roles/resourcemanager.tagUser` on the destination dataset/project —
    least-privilege over `dataOwner`/`admin`, since `dataEditor` lacks it and
    `tagUser` bound only on `tagValues/{id}` does not cover the destination!) +
    **`resourcemanager.tagValueBindings.create`**
    (`roles/resourcemanager.tagUser`) on each tag value (and identical
    multi-source tags).
3.  **Clones, Snapshots (`deleteSnapshot` Trap), Restores & CMEK:** Clones and
    Snapshots need same region and **same Google Cloud organization** (no
    Iceberg clones; source Snapshot needs `bigquery.tables.createSnapshot`,
    included in `roles/bigquery.dataViewer`; Time Travel on current/former RLS
    tables needs `overrideTimeTravelRestrictions`). **Hidden `deleteSnapshot`
    trap:** Setting an explicit snapshot expiration
    (`OPTIONS(expiration_timestamp=...)` or `bq cp --snapshot --expiration`,
    **not** inherited dataset `defaultTableExpirationMs`) requires
    **`bigquery.tables.deleteSnapshot`** (grant via custom role or dataset
    `roles/bigquery.dataOwner` — `dataViewer`/`dataEditor` fail!). Restores need
    **`restoreSnapshot`**. Source/destination `bigquery-encryption` SAs need
    Cloud Key Management Service (Cloud KMS) `useToDecrypt` /
    `useToEncrypt`+`useToDecrypt`.

## 2. External Tables, Column Security and Row-Level Security

### 2.1 External, BigLake, Iceberg, ObjectRef and BigQuery Omni

1.  **Cloud Storage External, BigLake, ObjectRef & Google Drive:**
    -   *BigLake (`connectionId` set):* Querying permanent BigLake/BigQuery Omni
        tables uses delegated credentials and checks caller **`tables.getData` +
        `jobs.create` only** (**not** `connections.use`!). Creating/updating
        permanent BigLake tables checks **`connections.delegate`** (for schema
        auto-detect, `bqcx-...` from `bq show --connection --format=prettyjson`
        with `--location='{loc}' --project_id='{proj}' -- '{conn}'` **must hold
        `storage.objects.get` before `CREATE EXTERNAL TABLE`**;
        `WITH CONNECTION DEFAULT` auto-calls `setIamPolicy`, needing
        `roles/storage.admin` or `roles/resourcemanager.projectIamAdmin` — never
        grant these administrative roles to end users; instead have an
        administrator pre-grant the narrow target roles directly to the
        connection service account (`roles/storage.objectViewer` paired with
        `roles/storage.bucketViewer` — or `roles/storage.legacyBucketReader`
        plus `roles/storage.legacyObjectReader` — so `storage.buckets.get` is
        covered for Cloud Storage, or `roles/aiplatform.user` for Gemini
        platform), or use a dedicated explicit connection), whereas
        `connections.use` applies to `EXTERNAL_QUERY`,
        `LOAD`/`EXPORT ... WITH CONNECTION`, remote models/functions, and
        temporary external tables.
    -   *Standard Cloud Storage (`connectionId` absent):* Caller needs
        `storage.{objects,buckets}.get` (plus `objects.list` on `*` and VM
        `devstorage.read_only` scope). For standalone Cloud Storage bucket
        `403`s outside BigQuery job/connection rules (e.g., IP filtering, legacy
        ACLs, or Uniform Bucket-Level Access), hand off to
        `google-cloud-storage-diagnostic` if installed, or inspect
        `gcloud storage buckets describe 'gs://{bucket}' --format=json`.
    -   *Object Tables (`SELECT` & `EXTERNAL_OBJECT_TRANSFORM` signed URLs):*
        Need **`roles/bigquery.dataViewer`** +
        **`roles/bigquery.connectionUser`** on the project/connection. Do
        **not** grant query-only users `bigquery.objectRefs.read` on an Object
        Table's connection (circumvents table ACLs and RLS).
    -   *Delegated `ObjectRef` & `OBJ.*` (`OBJ.MAKE_REF`, `OBJ.GET_ACCESS_URL`,
        `OBJ.FETCH_METADATA`, `OBJ.LIST`, or AI/Python functions with an
        `authorizer`):* Need **`bigquery.objectRefs.read`**
        (`roles/bigquery.objectRefReader`) or **`bigquery.objectRefs.write`**
        (`roles/bigquery.objectRefAdmin`) on the Connection (connection-wide —
        bypasses table ACLs and RLS; do not combine with RLS).
    -   *Google Drive / Google Sheets:* **BigLake tables (`WITH CONNECTION`) and
        `OBJ.MAKE_REF` do NOT support Google Drive or Google Sheets URIs**
        (`"Connection Id is not supported for the current source"` on
        `CREATE EXTERNAL TABLE ... WITH CONNECTION`,
        `"Google Drive files don't support authorizer."` on `OBJ.MAKE_REF`; only
        Cloud Storage, S3, and Azure object stores are supported — to decouple
        queries from caller Drive OAuth scopes, load or sync the Sheet into
        Cloud Storage or a native BigQuery table). Querying Drive/Sheets
        external tables requires EUC/SA Drive `View` access,
        **`drive.googleapis.com` enabled**
        (`gcloud services list --enabled --project='{billing_project_id}'`), and
        the `drive` or `drive.readonly` OAuth scope: on Compute Engine VMs
        (`gcloud compute instances describe`), **`cloud-platform` does NOT
        include Drive scopes**, so VM metadata ADC requires **both** updating
        the VM's access scopes (stopping the VM first) **and** requesting the
        Drive scope explicitly in client credentials (e.g.,
        `google.auth.default(scopes=...)`); on local workstations, use
        `gcloud auth login --enable-gdrive-access` or ADC scopes (blocked if
        Google Workspace forbids `.gserviceaccount.com` sharing without
        Domain-Wide Delegation, or if strict VPC Service Controls Drive
        external-table blocking is enabled).
2.  **Federated (`EXTERNAL_QUERY`), Spanner, Bigtable, Lakehouse & BigQuery
    Omni:**
    -   *Cloud SQL & AlloyDB socket drop:* Missing/deleted
        `service-{proj_num}@gcp-sa-bigqueryconnection.iam.gserviceaccount.com`
        (recreate after explicit user confirmation: `gcloud beta services
        identity create --service=bigqueryconnection.googleapis.com
        --project='{proj}'`), missing/conditional `roles/cloudsql.client` or
        `roles/alloydb.client`, or Private IP without Private Path fails with
        `"server closed the connection unexpectedly"` / `MysqlErrorCode(2013)`
        without mentioning IAM!
    -   *Spanner:* `EXTERNAL_QUERY` checks `spanner.databases.select` (+
        `partitionQuery` or FGAC `roles/spanner.fineGrainedAccessUser` +
        `roles/spanner.databaseRoleUser`). **Spanner External Datasets ALWAYS
        require `spanner.databases.useDataBoost`**
        (`roles/spanner.databaseReaderWithDataBoost` —
        `roles/spanner.databaseReader` fails!).
    -   *Bigtable:* Permanent reads need `roles/bigtable.reader` (plus VM
        `bigtable.data.readonly`); creating permanent or **querying temporary
        Bigtable external tables** requires **`roles/bigtable.admin`**.
    -   *Lakehouse Iceberg:* Credential vending returns `403` on CLS/RLS without
        `RAW_DATA_ACCESS_POLICY` + `FILTER USING (TRUE)`; views need
        `roles/biglake.viewer` on view + base tables; federated catalog `403`s
        stem from missing BigLake SA `roles/secretmanager.secretAccessor` or
        `roles/servicedirectory.pscAuthorizedService` +
        `roles/servicedirectory.viewer` (for AWS Glue or Databricks Unity
        catalog setup, use `federate-lakehouse-catalog` if installed).
    -   *BigQuery Omni (AWS / Azure):* Verify AWS `AssumeRoleWithWebIdentity`
        `sub`/Audience + `s3:ListBucket` (`bucket`) & `s3:GetObject`
        (`bucket/*`) (+ `glue:Get*`), or Azure Federated Credential +
        `Storage Blob Data Reader`. **Cross-cloud `JOIN` limits:** Joining
        BigQuery Omni with Google Cloud tables stages into a system-managed
        anonymous `_{hash}` table, requiring **only** `bigquery.jobs.create` on
        `{billing_project_id}` + `bigquery.tables.getData` (`jobUser` +
        `dataViewer` — **never** `datasets.create` or `tables.create`), but
        fails in Sandbox/free tier, above the `60 GB` filtered-transfer cap per
        table, or across non-colocated regions!

### 2.2 Column Security, Data Policies, Masking and AEAD

1.  **Protected Columns & Taxonomy Gate:** Check the top-level field array
    `[...]` recursively in
    `bq show --schema --format=prettyjson -- '{proj}:{ds}.{tbl}'` (or
    `schema.fields[]` without `--schema`) or
    `INFORMATION_SCHEMA.COLUMN_FIELD_PATHS` (**selecting a parent `STRUCT`
    enforces tags on all child fields!**) for `policyTags.names` and direct
    `dataPolicies` / Governance Tags (`COUNT(*)` and `* EXCEPT(col)` skip
    excluded columns; `WHERE`/`JOIN`/`GROUP BY` enforce CLS). In `gcloud
    data-catalog taxonomies describe
    'projects/{p}/locations/{l}/taxonomies/{tax}' --format=json`, no
    `FINE_GRAINED_ACCESS_CONTROL` in `activatedPolicyTypes` (and no Data Policy)
    means Default Allow.
2.  **Cleartext vs. Masked Rules & CLS Traps:**
    -   *v1 Policy Tags vs. v2 Data Policies:* On v1 policy tags, check
        `datacatalog.categories.fineGrainedGet`
        (`roles/datacatalog.categoryFineGrainedReader`) on
        `//datacatalog.googleapis.com/{policy_tag}` (via Policy Troubleshooter
        using `{project_id}` rather than project number, or `gcloud data-catalog
        taxonomies policy-tags get-iam-policy '{policy_tag}' --format=json`,
        walking leaf → `parentPolicyTag` → `taxonomy` → project) and policy-tag
        data-policy IAM `bigquery.dataPolicies.maskedGet`
        (`roles/bigquerydatapolicy.maskedReader`). **v2 direct-column and
        Governance-Tag data policies (`RAW_DATA_ACCESS_POLICY`,
        `DATA_MASKING_POLICY`) do NOT use `setIamPolicy` for column data-access
        grants, `dataPolicies.getRawData`, Policy Troubleshooter, or
        `categoryFineGrainedReader`** (`setIamPolicy` manages policy admin roles
        only): inspect `dataPolicyType` and `grantees[]` via v2 REST `GET`
        `https://bigquerydatapolicy.googleapis.com/v2/projects/{proj}/locations/{loc}/dataPolicies/{policy}`
        (`bigquery.dataPolicies.get`), and grant via SQL
        `GRANT FINE_GRAINED_READ ON DATA_POLICY` or v2 REST `patch` /
        `:addGrantees` using **IAM v2 principal URIs**
        (`"principal://goog/subject/{email}"`,
        `"principal://iam.googleapis.com/projects/-/serviceAccounts/{sa_email}"`,
        `"principalSet://goog/group/{group}"` — IAM v1 `"user:..."` fails!).
        Cross-project Governance Tag policies require Organization-level
        (`ALTER ORGANIZATION SET OPTIONS`)
        `region-{loc}.default_data_policy_projects`.
    -   *`SELECT` vs. DML/`COPY`/`SNAPSHOT` & Shadowing:* `SELECT`/`CTAS` accept
        `Fine-Grained Reader` / `RAW_DATA_ACCESS_POLICY` or `Masked Reader` /
        `DATA_MASKING_POLICY` *(except columns referenced by a **subquery** RLS
        `filterPredicate`, which require unmasked `Fine-Grained Reader` /
        `RAW_DATA_ACCESS_POLICY` even on `SELECT`; non-subquery RLS predicates
        bypass CLS)*. Mutating DML (`UPDATE`, `DELETE`, `MERGE`,
        `INSERT ... SELECT`) requires unmasked access (`Fine-Grained Reader` or
        v2 `RAW_DATA_ACCESS_POLICY` grantee) **only on protected columns
        scanned/read by the statement** (`WHERE`, `SET` RHS, `MERGE ON`/`WHEN`,
        source `SELECT`, or a subquery RLS `filterPredicate`; updating untagged
        columns without scanning protected columns succeeds, and
        `INSERT ... VALUES` skips CLS), whereas `COPY`, `SNAPSHOT`,
        `tabledata.list`, and wildcards require unmasked access across protected
        columns. **Bottom-up shadowing:** Leaf `Masked Reader` overrides parent
        `Fine-Grained Reader` and blocks those operations!
    -   *No Bypass, UDFs, CRR & AEAD:* Neither `roles/bigquery.admin` /
        `dataOwner` nor Authorized Views bypass CLS. Deleted custom masking UDFs
        fail closed (`"Permission denied."`) until detached; CRR replicas attach
        placeholder `taxonomies/0` until mapped. SQL AEAD with `gcp-kms://` URIs
        checks **caller EUC** for
        `cloudkms.cryptoKeyVersions.useToDecryptViaDelegation` on
        `KEYS.KEYSET_CHAIN` + `AEAD.DECRYPT_*` (and `AEAD.ENCRYPT` with an
        existing keyset), `useToEncryptViaDelegation` on
        `KEYS.NEW_WRAPPED_KEYSET`, and **both** decrypt + encrypt on
        `KEYS.ROTATE_WRAPPED_KEYSET` and `KEYS.REWRAP_KEYSET` (source decrypt +
        target encrypt; `roles/cloudkms.cryptoKeyEncrypterDecrypter` lacks both
        — grant `roles/cloudkms.cryptoKeyDecrypterViaDelegation` /
        `roles/cloudkms.cryptoKeyEncrypterDecrypterViaDelegation`!).

### 2.3 Row-Level Security, Time Travel and History

1.  **Inspect Row Access Policies & Grantees:**

    ```bash
    bq ls --row_access_policies --format=prettyjson -- '{proj}:{ds}.{tbl}'
    ```

    `INFORMATION_SCHEMA.ROW_ACCESS_POLICIES` (dataset- or `region-{loc}`-scoped;
    needs `rowAccessPolicies.{get,list}`; excludes hidden/BigLake datasets; see
    the `bigquery-observability` skill, `references/schema_others.md`) lists
    `row_access_policy_name` and `filter_predicate`, **but omits `grantees`**.
    Always use `bq ls --row_access_policies`, or REST `rowAccessPolicies.list`
    followed by `rowAccessPolicies.getIamPolicy` per policy (needs
    `bigquery.rowAccessPolicies.getIamPolicy`; `UNVERIFIED` on `403`;
    `gcloud alpha bq row-access-policies` is invalid), to inspect `grantees`.
2.  **Mandatory RLS Rules:**

    -   *Silent `0`-row `SELECT` & Last-RAP Drop Traps:* Querying an RLS table
        always requires `tables.getData` alongside auto-managed
        `roles/bigquery.filteredDataViewer`; matching no RAP `grantees` (with
        `tables.getData`) **silently returns 0 rows** (`CAVEAT`). Deleting the
        **last** RAP with `DROP ROW ACCESS POLICY` fails with an error
        (`DROP ALL ROW ACCESS POLICIES` is required, which immediately exposes
        **unfiltered full-table access** to all `tables.getData` holders!).
    -   *Mutating DML, `tabledata.list` & Storage Read API:* `UPDATE`, `DELETE`,
        `MERGE`, `TRUNCATE` on target table (plus `tabledata.list` and
        unfiltered Storage Read API) need an active RAP with exact
        **`FILTER USING (TRUE)`** (`INSERT` without reading rows is exempt).
    -   *Time Travel & History (`FOR SYSTEM_TIME AS OF`, `APPENDS`, `CHANGES`):*
        Any current **or prior RAP in the time-travel window** requires
        **`bigquery.rowAccessPolicies.overrideTimeTravelRestrictions`** (grant
        via a single-permission custom role; predefined only in admin roles
        `roles/bigquery.admin`, `roles/bigquery.studioAdmin`, and
        `roles/iam.databasesAdmin` — `dataOwner` and basic `roles/owner` lack
        it).
    -   *Lookup Tables:* `{lookup_table}` in `filterPredicate` needs caller
        direct `tables.getData` (+ `Fine-Grained Reader` on CLS columns).

## 3. Transfers, BigQuery Studio, BigQuery sharing, BigQuery Storage Read API and Drivers

-   **Scheduled Queries, BigQuery Data Transfer Service & Continuous Queries:**
    Editing another user's or SA-owned config needs `bigquery.transfers.update`
    (grant via single-permission custom role; included only in predefined
    `roles/bigquery.admin`, `roles/bigquery.studioAdmin`,
    `roles/iam.databasesAdmin`, `roles/bigquerydatapolicy.editor`, and basic
    `roles/writer`, `roles/admin`, `roles/editor`, `roles/owner`); an SA setting
    `service_account_name` to **itself** needs `roles/iam.serviceAccountUser`
    **on itself**; missing `iam.serviceAccounts.list` grays out `SAVE`.
    Suspended or deleted owners fail with
    `Authentication failure: User Id not found. Error code: INVALID_USERID` or
    `invalid_grant` *(the Google Cloud console `"Update credentials"` flow binds
    the active console session user, not a secondary OAuth popup account!)*.
    BigQuery Data Transfer Service service agent
    (`service-{proj_num}@gcp-sa-bigquerydatatransfer.iam.gserviceaccount.com`)
    needs `roles/bigquerydatatransfer.serviceAgent` (missing role loops
    `"Enable API"` UI), `roles/bigquery.dataEditor`, and
    `roles/iam.serviceAccountTokenCreator` on custom SAs (for **>10,000 Cloud
    Storage files**, requires project quota/enrollment and the transfer owner /
    custom SA needs **dataset-level** `bigquery.tables.create` for temp staging
    tables — table-level `roles/bigquery.dataEditor` fails!; BigQuery Data
    Transfer Service service agent also needs Shared VPC
    `compute.networkAttachments.{get,update}` + `compute.regionOperations.get` +
    `subnetworks.use` for Private Service Connect; `roles/pubsub.subscriber` +
    `roles/serviceusage.serviceUsageConsumer` for event-driven Cloud Storage;
    creator `pubsub.topics.setIamPolicy` for notifications). Continuous Queries
    need Enterprise/Plus `CONTINUOUS` + `actAs` on custom SA (user mode stops
    after 2d and forbids Pub/Sub). See the
    [BigQuery Data Transfer Service troubleshooting guide][bq-troubleshoot-dts].
-   **Remote Functions, GenAI & Spark:** Remote Functions need caller
    `connections.{delegate,use}` and `bqcx-...` `roles/cloudfunctions.invoker`
    (1st-gen) vs. **`roles/run.invoker` (2nd-gen & Cloud Run!)** *(Serverless
    VPC Access connector exhaustion also returns `403`!)*. GenAI
    (`ML.GENERATE_TEXT`, `AI.PARSE_DOCUMENT`) needs `bqcx-...`
    `roles/aiplatform.user` / `roles/documentai.editor`
    (`roles/documentai.viewer` suffices once `bq-created-layout-parser`
    exists) + `roles/storage.objectViewer` *(`AI.PARSE_DOCUMENT` writes Cloud
    Storage `403`s into JSON `errors` with `"blocks": []`, surfacing in
    `AI.CHUNK_DOCUMENT` `status` as `INVALID_ARGUMENT`:
    `Invalid parsed document: 'blocks' is missing or empty.`)*. Spark procedures
    need `connections.{delegate,use}` + `routines.{create,get}` and
    Spark/invoker SA table, `readsessions.*`, and staging Cloud Storage grants.
-   **BigQuery sharing & Clean Rooms:** Subscribing needs
    `roles/analyticshub.subscriber` (`roles/analyticshub.viewer` fails) +
    `datasets.create` (+ `update` for replicas). **Case bug:** exchange/listing
    IAM **must** use lowercase `locations/us`, never `locations/US`! Sharing
    `dataset1` does not authorize views reading `dataset2`. Clean Rooms reject
    queries missing `AGGREGATION_THRESHOLD` / `DIFFERENTIAL_PRIVACY`, violating
    `join_restriction_policy`, exhausting privacy budgets, or using unauthorized
    Query Template TVFs.
-   **BigQuery Studio, Storage Read API, Drivers & UI Denials:** Saved
    Queries/Canvas use `dataform.googleapis.com` (`roles/dataform.codeCreator` /
    `roles/dataform.codeEditor` — **Deny on
    `dataform.googleapis.com/repositories.setIamPolicy` breaks Saved Query
    sharing**; creation skips `setIamPolicy`, while Deny on
    `repositories.create` blocks creation!); Notebooks need
    `roles/bigquery.studioUser` (scheduled runs need custom SA
    `roles/aiplatform.notebookExecutorUser`, output-bucket
    `roles/storage.admin`, self-`roles/iam.serviceAccountUser`, and
    `service-{proj_num}@gcp-sa-dataform.iam.gserviceaccount.com`
    `roles/iam.serviceAccountTokenCreator` & `roles/iam.serviceAccountUser`);
    BigQuery MCP needs `roles/mcp.toolUser`. Storage Read API
    (`bigquerystorage.googleapis.com`; Data Access logs emit under
    `serviceName="bigquery.googleapis.com"`, while
    `bigquerystorage.googleapis.com` appears only in Policy Denied logs!) needs
    `readsessions.{create,getData,update}` + `tables.getData`: **JDBC/ODBC do
    NOT fall back to REST on `403`** (failing only large queries), while **Spark
    Connector silently catches `403` on MVs** and fails trying `tables.create`
    in `materializationDataset`! Power BI without `BillingProject` picks the
    first project alphabetically and V2 ADBC needs
    `resourcemanager.projects.get` + `serviceusage.services.use`
    (`roles/serviceusage.serviceUsageConsumer`); Dataflow `BigQueryIO` checks
    **both** submitter and Worker SA (plus `datasets.create`); proxies blocking
    `*clients6.google.com` or injecting `X-Goog-Allowed-Resources` cause UI
    `403`s without audit logs; users in hundreds of Groups hit catalog ACL
    truncation in BigQuery Studio Explorer while `bq show` and SQL work.

[bq-troubleshoot-dts]: https://docs.cloud.google.com/bigquery/docs/transfer-troubleshooting.md.txt
