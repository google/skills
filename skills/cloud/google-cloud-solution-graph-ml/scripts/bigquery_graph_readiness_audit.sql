-- BigQuery Graph Readiness and Pre-GNN Topology Audit Script
-- Valid GoogleSQL query template evaluating node/edge health before GNN synthesis.
-- Supports both heterogeneous/bipartite edges (distinct source/target node tables)
-- and homogeneous edges (set {source_node_table} = {target_node_table}).
-- Template parameters: {project_id}, {dataset_id}, {source_node_table},
--                     {target_node_table}, {labeled_node_table}, {edge_table},
--                     {source_node_pk}, {target_node_pk}, {source_fk},
--                     {target_fk}, {label_col}, {timestamp_col}

WITH
  -- Shared sentinel literal list across edge FK and degree hub checks
  sentinel_values AS (
    SELECT val
    FROM UNNEST(['', '-1', 'Unknown', 'NULL', '0', 'N/A', '0.0.0.0']) AS val
  ),

  -- 1. Node Table Primary Key Uniqueness & Null Key Audit
  source_node_key_audit AS (
    SELECT
      COUNT(1) AS total_source_node_rows,
      COUNT(DISTINCT {source_node_pk}) AS distinct_source_node_keys,
      COUNTIF({source_node_pk} IS NULL OR TRIM(CAST({source_node_pk} AS STRING)) = '')
        AS null_or_empty_source_node_keys,
      ROUND(SAFE_DIVIDE(COUNT(DISTINCT {source_node_pk}), COUNT(1)), 4)
        AS source_pk_uniqueness_ratio
    FROM `{project_id}.{dataset_id}.{source_node_table}`
  ),
  target_node_key_audit AS (
    SELECT
      COUNT(1) AS total_target_node_rows,
      COUNT(DISTINCT {target_node_pk}) AS distinct_target_node_keys,
      COUNTIF({target_node_pk} IS NULL OR TRIM(CAST({target_node_pk} AS STRING)) = '')
        AS null_or_empty_target_node_keys,
      ROUND(SAFE_DIVIDE(COUNT(DISTINCT {target_node_pk}), COUNT(1)), 4)
        AS target_pk_uniqueness_ratio
    FROM `{project_id}.{dataset_id}.{target_node_table}`
  ),

  -- Deduplicated endpoint primary keys to prevent join row multiplication
  source_node_keys AS (
    SELECT DISTINCT CAST({source_node_pk} AS STRING) AS node_pk
    FROM `{project_id}.{dataset_id}.{source_node_table}`
    WHERE {source_node_pk} IS NOT NULL
  ),
  target_node_keys AS (
    SELECT DISTINCT CAST({target_node_pk} AS STRING) AS node_pk
    FROM `{project_id}.{dataset_id}.{target_node_table}`
    WHERE {target_node_pk} IS NOT NULL
  ),

  -- 2. Edge Foreign Key Join Resolution Audit (Resolution against matching endpoint PK)
  edge_resolution_audit AS (
    SELECT
      COUNT(1) AS total_edge_rows,
      COUNTIF(src.node_pk IS NOT NULL) AS resolved_source_edges,
      COUNTIF(tgt.node_pk IS NOT NULL) AS resolved_target_edges,
      ROUND(SAFE_DIVIDE(COUNTIF(src.node_pk IS NOT NULL), COUNT(1)), 4)
        AS source_resolved_ratio,
      ROUND(SAFE_DIVIDE(COUNTIF(tgt.node_pk IS NOT NULL), COUNT(1)), 4)
        AS target_resolved_ratio,
      COUNTIF(e.{source_fk} IS NULL OR s_src.val IS NOT NULL)
        AS sentinel_source_fk_count,
      COUNTIF(e.{target_fk} IS NULL OR s_tgt.val IS NOT NULL)
        AS sentinel_target_fk_count
    FROM `{project_id}.{dataset_id}.{edge_table}` AS e
    LEFT JOIN source_node_keys AS src
      ON CAST(e.{source_fk} AS STRING) = src.node_pk
    LEFT JOIN target_node_keys AS tgt
      ON CAST(e.{target_fk} AS STRING) = tgt.node_pk
    LEFT JOIN sentinel_values AS s_src
      ON TRIM(CAST(e.{source_fk} AS STRING)) = s_src.val
    LEFT JOIN sentinel_values AS s_tgt
      ON TRIM(CAST(e.{target_fk} AS STRING)) = s_tgt.val
  ),

  -- 3. Degree Distribution and Sentinel Super-Hub Inspection (scoped by endpoint)
  source_degrees AS (
    SELECT CAST({source_fk} AS STRING) AS entity_id, 'SOURCE' AS endpoint, COUNT(1) AS degree
    FROM `{project_id}.{dataset_id}.{edge_table}`
    GROUP BY 1, 2
  ),
  target_degrees AS (
    SELECT CAST({target_fk} AS STRING) AS entity_id, 'TARGET' AS endpoint, COUNT(1) AS degree
    FROM `{project_id}.{dataset_id}.{edge_table}`
    GROUP BY 1, 2
  ),
  all_degrees AS (
    SELECT entity_id, endpoint, degree FROM source_degrees
    UNION ALL
    SELECT entity_id, endpoint, degree FROM target_degrees
  ),
  degree_summary AS (
    SELECT
      MAX(degree) AS max_observed_degree,
      COUNTIF(degree > 100000) AS high_degree_hub_count
    FROM all_degrees
  ),
  top_degree_hubs AS (
    SELECT
      d.entity_id,
      d.endpoint,
      d.degree,
      CASE
        WHEN d.entity_id IS NULL OR sv.val IS NOT NULL
          THEN 'SENTINEL_SUPERHUB_DETECTED'
        WHEN d.degree > 100000 THEN 'ORGANIC_SUPERHUB_REVIEW_REQUIRED'
        ELSE 'NORMAL_DEGREE'
        END AS hub_classification
    FROM all_degrees AS d
    LEFT JOIN sentinel_values AS sv
      ON TRIM(d.entity_id) = sv.val
    ORDER BY d.degree DESC
    LIMIT 20
  ),

  -- 4. Endpoint Orphan Node Ratio (Degree = 0, isolated per endpoint namespace;
  --    plus combined isolated_node_ratio for homogeneous edges where {source_node_table} = {target_node_table})
  node_degree_totals AS (
    SELECT entity_id, SUM(degree) AS total_degree
    FROM all_degrees
    WHERE entity_id IS NOT NULL
    GROUP BY 1
  ),
  homogeneous_node_degree_agg AS (
    SELECT
      CAST(n.{source_node_pk} AS STRING) AS node_pk_val,
      COALESCE(d.total_degree, 0) AS total_degree
    FROM `{project_id}.{dataset_id}.{source_node_table}` AS n
    LEFT JOIN node_degree_totals AS d
      ON CAST(n.{source_node_pk} AS STRING) = d.entity_id
  ),
  source_node_degree_agg AS (
    SELECT
      CAST(n.{source_node_pk} AS STRING) AS node_pk_val,
      COALESCE(d.degree, 0) AS endpoint_degree
    FROM `{project_id}.{dataset_id}.{source_node_table}` AS n
    LEFT JOIN source_degrees AS d
      ON CAST(n.{source_node_pk} AS STRING) = d.entity_id
  ),
  target_node_degree_agg AS (
    SELECT
      CAST(n.{target_node_pk} AS STRING) AS node_pk_val,
      COALESCE(d.degree, 0) AS endpoint_degree
    FROM `{project_id}.{dataset_id}.{target_node_table}` AS n
    LEFT JOIN target_degrees AS d
      ON CAST(n.{target_node_pk} AS STRING) = d.entity_id
  ),
  orphan_node_audit AS (
    SELECT
      (SELECT ROUND(SAFE_DIVIDE(COUNTIF(endpoint_degree = 0), COUNT(1)), 4)
       FROM source_node_degree_agg) AS source_orphan_node_ratio,
      (SELECT ROUND(SAFE_DIVIDE(COUNTIF(endpoint_degree = 0), COUNT(1)), 4)
       FROM target_node_degree_agg) AS target_orphan_node_ratio,
      (SELECT ROUND(SAFE_DIVIDE(COUNTIF(total_degree = 0), COUNT(1)), 4)
       FROM homogeneous_node_degree_agg) AS isolated_node_ratio
  ),

  -- 5. Target Label Health, Class Balance, and Timestamp Horizon
  label_health_audit AS (
    SELECT
      COUNT(1) AS total_rows,
      COUNT({label_col}) AS total_labeled_rows,
      COUNTIF({label_col} IS NULL) AS null_label_count,
      ROUND(SAFE_DIVIDE(COUNTIF({label_col} IS NULL), COUNT(1)), 4) AS null_label_ratio,
      COUNTIF(CAST({label_col} AS STRING) IN ('1', 'true', 'TRUE')) AS positive_label_count,
      ROUND(
        SAFE_DIVIDE(
          COUNTIF(CAST({label_col} AS STRING) IN ('1', 'true', 'TRUE')),
          COUNT({label_col})
        ),
        6
      ) AS positive_class_rate,
      COUNTIF({timestamp_col} IS NULL) AS null_timestamp_count,
      MIN({timestamp_col}) AS earliest_event_timestamp,
      MAX({timestamp_col}) AS latest_event_timestamp,
      TIMESTAMP_DIFF(MAX({timestamp_col}), MIN({timestamp_col}), DAY) AS observation_horizon_days
    FROM `{project_id}.{dataset_id}.{labeled_node_table}`
  )

-- Final Consolidated Audit Summary Report
SELECT
  sn.total_source_node_rows,
  sn.source_pk_uniqueness_ratio,
  sn.null_or_empty_source_node_keys,
  tn.total_target_node_rows,
  tn.target_pk_uniqueness_ratio,
  tn.null_or_empty_target_node_keys,
  e.total_edge_rows,
  e.source_resolved_ratio,
  e.target_resolved_ratio,
  e.sentinel_source_fk_count,
  e.sentinel_target_fk_count,
  d.max_observed_degree,
  d.high_degree_hub_count,
  (SELECT COUNTIF(hub_classification = 'SENTINEL_SUPERHUB_DETECTED') FROM top_degree_hubs)
    AS sentinel_superhubs_detected,
  o.source_orphan_node_ratio,
  o.target_orphan_node_ratio,
  o.isolated_node_ratio,
  l.total_rows,
  l.total_labeled_rows,
  l.positive_class_rate,
  l.null_label_ratio,
  l.null_timestamp_count,
  l.observation_horizon_days,
  l.earliest_event_timestamp,
  l.latest_event_timestamp
FROM source_node_key_audit AS sn
CROSS JOIN target_node_key_audit AS tn
CROSS JOIN edge_resolution_audit AS e
CROSS JOIN degree_summary AS d
CROSS JOIN orphan_node_audit AS o
CROSS JOIN label_health_audit AS l;
