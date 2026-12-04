# Gate 4: Graph ML Readiness Scorecard

**Project ID**: {project_id} \
**Dataset**: {dataset_id} \
**Date**: {YYYY-MM-DD} \
**Evaluation Status**: 🟢 PASSED | 🟡 PASSED WITH REMEDIATION | 🔴 BLOCKED

--------------------------------------------------------------------------------

## 1. Verified Ontology & Join Resolution

-   **Node Tables**:
    -   `Customer`: {num_customers} nodes (Key: `customer_id`)
    -   `Card`: {num_cards} nodes (Key: `card_id`)
    -   `Device`: {num_devices} nodes (Key: `device_id`)
-   **Edge Tables**:
    -   `card_ownership` (`Customer` -> `Card`): {num_card_edges} edges (Join
        Match: {match_pct_cards}%)
    -   `device_usage` (`Customer` -> `Device`): {num_device_edges} edges (Join
        Match: {match_pct_devices}%)
-   **Overall FK-to-PK Join Match Rate**: {overall_match_pct}% (Threshold: >=
    95.0% for PASS)
-   **Bidirectional Coverage**: [Symmetric | Directed (sampled bidirectionally
    via reverse=True)]

--------------------------------------------------------------------------------

## 2. 5-Pillar Graph ML Readiness Matrix

| Pillar         | Measured Metric                    | Threshold | Applied / Recommended     |
:                :                                    : Status    : Remedy                    :
| :------------- | :--------------------------------- | :-------- | :------------------------ |
| **1. Sentinel  | Max Degree: {max_degree}<br>P99 /  | 🟢 GREEN / | Filter sentinel keys      |
: Super-Hubs**   : Median\: {skew_ratio}<br>Sentinel  : 🟡 YELLOW  : (`'', '-1', 'Unknown',    :
:                : Keys\: {sentinel_count}            : / 🔴 RED   : 'NULL', '0', 'N/A',       :
:                :                                    :           : '0.0.0.0'`) in            :
:                :                                    :           : `dgf_data_prep.sql`.      :
| **2. Target    | Target Node Count:                 | 🟢 GREEN / | Add intermediate bridge   |
: Connectivity** : {total_targets}<br>Orphan Nodes    : 🟡 YELLOW  : entity table or           :
:                : (deg=0)\: {orphan_count}<br>Orphan : / 🔴 RED   : materialize 2-hop         :
:                : Rate\: {orphan_pct}%               :           : co-occurrence edges if    :
:                :                                    :           : orphan rate > 70%.        :
| **3. Feature   | High-cardinality IDs in tensor:    | 🟢 GREEN / | Exclude raw IDs/UUIDs;    |
: Semantics**    : {id_feature_count}<br>Numerical    : 🟡 YELLOW  : apply `LN(x + 1)`         :
:                : Skew\: {skewed_col_count}          : / 🔴 RED   : transform to high-skew    :
:                :                                    :           : numerical columns.        :
| **4. Temporal  | Temporal Leakage Windows:          | 🟢 GREEN / | Enforce `RANGE BETWEEN    |
: Hygiene**      : {leaking_windows}<br>Point-in-Time : 🟡 YELLOW  : ... PRECEDING AND 1       :
:                : Splits\: [Yes / No]<br>Catalog     : / 🔴 RED   : PRECEDING`, point-in-time :
:                : Lineage Verified\: [Yes / No]      :           : splits, and verify table  :
:                :                                    :           : lineage.                  :
| **5. PII &     | Raw PII columns exposed:           | 🟢 GREEN / | Hash identifier keys with |
: Governance**   : {pii_col_count}<br>Salted Hashing  : 🟡 YELLOW  : `TO_HEX(SHA256(CONCAT(id, :
:                : applied\: [Yes / No]<br>Catalog    : / 🔴 RED   : @salt)))`; drop plaintext :
:                : Sensitivity Tags Enforced\: [Yes / :           : PII and enforce Aspect /  :
:                : No]                                :           : Policy tags.              :

> **Orphan Rate Mapping (`{orphan_pct}`)**: Populate `{orphan_pct}` from
> `scripts/bigquery_graph_readiness_audit.sql` using `isolated_node_ratio * 100`
> for homogeneous edges (`{source_node_table} = {target_node_table}`), or
> `source_orphan_node_ratio * 100` / `target_orphan_node_ratio * 100` for
> heterogeneous/bipartite edges matching whichever edge endpoint is
> `{labeled_node_table}` (note: `target_orphan_node_ratio` refers to the edge
> destination endpoint, not necessarily `{labeled_node_table}`).

--------------------------------------------------------------------------------

## 3. Measured Graph Scale & Execution Tier

-   **Configured Compute Profile**: {machine_type} ({target_vm_ram_gb} GB RAM) |
    **Routing Mode**: [AUTO | USER_OVERRIDE]
-   **Total Nodes**: {total_nodes}
-   **Total Edges**: {total_edges}
-   **Scale Tier Classification**:
    -   [ ] **Tier 1**: In-Memory / Colab Enterprise Single-VM runtime (`< 10M`
        edges standard-runtime default, or up to `1B+` edges in memory on
        high-RAM VMs such as `m3-ultramem` or `n2-highmem`).
    -   [ ] **Tier 2**: Distributed Graph Flow (`dgf.beam`) on Google Cloud
        Dataflow (`>= 10M` edges standard default when single-VM memory budget
        is exceeded, or when distributed preprocessing is requested).
-   **Estimated Memory Footprint**: {estimated_graph_memory_mb} MB

--------------------------------------------------------------------------------

## 4. SQL Dry-Run & Resource Scan Estimates

-   **Feature Preparation Query (`dgf_data_prep.sql`)**:
    -   Estimated BigQuery Bytes Scanned: {dry_run_bytes_scanned} MB / GB
    -   Syntax Validation: Verified Valid
    -   User Billing Approval Granted: [Yes / Pending]

--------------------------------------------------------------------------------

## 5. Gate 4 Final Recommendation

-   **Scorecard Verdict**: [PROCEED TO STEP 5 | LOOP-BACK TO STEP 3 | LOOP-BACK
    TO STEP 2]
-   **Auditor Justification**: [e.g., All 5 pillars scored GREEN after applying
    sentinel filtering and log1p transforms in dgf_data_prep.sql. Ready for GNN
    architecture selection.]
