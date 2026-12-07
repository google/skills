#!/usr/bin/env python3
r"""Template Script for Generating Type-Safe Amazon Redshift Export SQL Files.

This asset template script provides a reference implementation for generating
type-safe Amazon Redshift SELECT export scripts (.sql) directly from BigQuery
Migration Service translation_output/metadata configs or a Redshift extractor
metadata.zip (svv_tables.csv and svv_columns.csv, is_columns_private.csv and
pg_views_private.csv, or generic tables.csv and columns.csv). It has zero JDBC
or database connector dependencies.

Redshift `UNLOAD ... FORMAT AS PARQUET` requires an S3 bucket, an attached IAM
role, and cross-cloud S3-to-Cloud Storage transfer, and rejects `TIME`,
`TIMETZ`, and `GEOGRAPHY` columns in Parquet format. The export therefore
happens in two steps:

  1. This script emits one explicit-cast SELECT per table. The casts pin every
     column to a Redshift SQL type whose `psycopg2` cursor metadata and Parquet
     representation BigQuery loads without drift (SMALLINT/INTEGER/BIGINT ->
     BIGINT -> INT64, DECIMAL(p, s) -> DECIMAL128 -> NUMERIC/BIGNUMERIC,
     REAL/DOUBLE PRECISION -> DOUBLE PRECISION -> FLOAT64, DATE -> DATE,
     TIME/TIMETZ -> TIME -> TIME, TIMESTAMP -> TIMESTAMP -> TIMESTAMP (or
     convert to DATETIME post-load), TIMESTAMPTZ -> TIMESTAMPTZ -> TIMESTAMP,
     CHAR/BPCHAR padding trimmed via RTRIM, VARBYTE passthrough decoded from hex
     to BYTES during Parquet streaming, SUPER -> NULL-guarded JSON_SERIALIZE ->
     STRING/JSON, GEOMETRY/GEOGRAPHY -> ST_AsText -> STRING/GEOGRAPHY, and
     INTERVALY2M/INTERVALD2S -> VARCHAR(64) -> STRING).
  2. A downstream Python execution script runs each SELECT via the `psycopg2`
     driver, derives the Arrow schema from `cursor.description`, and writes
     Snappy Parquet files under ./data_unload/[<SCHEMA>/]<TABLE>/.

Usage Pattern:
  Copy `assets/export_redshift_tables_template.py` from this skill's directory
  (`<SKILL_DIR>`, the directory containing `SKILL.md`) into your
  working directory (e.g., `./export_redshift_tables.py`). Run the copy as-is
  for standard export SQL generation, and prioritize modifying the marked
  `# CUSTOMIZE:` extension points if your environment requires custom type
  projections, row filters, or schema/table filtering. Sections marked
  `# DEFAULT SCAFFOLDING` can be kept unchanged unless deeper orchestration
  adjustments are needed.

Dependencies:
  pip install pyyaml==6.0.2

Usage Examples:
    # Copy the template from this skill's directory to your working directory:
    cp <SKILL_DIR>/assets/export_redshift_tables_template.py \
        ./export_redshift_tables.py

    # 1. Generate per-table Redshift export SQL files from BigQuery Migration
    #    Service output enriched with the extractor metadata.zip:
    python3 ./export_redshift_tables.py \
        --translation-metadata-dir ./translated_output/metadata \
        --metadata-zip ./dwh-migration-redshift-metadata.zip \
        --schema public \
        --output-dir ./export_sql

    # 2. Generate a unified export SQL file straight from the extractor zip:
    python3 ./export_redshift_tables.py \
        --metadata-zip gs://my-bucket/dwh-migration-redshift-metadata.zip \
        --schema public \
        --output-sql redshift_export.sql
"""

from __future__ import annotations

import argparse
import csv
import io
import logging
import os
import re
import subprocess
import sys
import tempfile
import zipfile

import yaml

# ==============================================================================
# 1. File & Metadata Loading Functions (DEFAULT SCAFFOLDING)
# ==============================================================================
# DEFAULT SCAFFOLDING: Deterministic metadata loading and archive parsing.

_SYSTEM_SCHEMAS = frozenset((
    "pg_catalog",
    "pg_internal",
    "information_schema",
    "pg_toast",
    "pg_automv",
    "pg_auto_copy",
    "catalog_history",
))
_DECIMAL_SOURCE_TYPES = frozenset(("NUMERIC", "DECIMAL", "DEC", "NUMBER"))
_MAX_REDSHIFT_DECIMAL_SCALE = 37
_MAX_CSV_FIELD_SIZE = 10 * 1024 * 1024


def _lacks_exact_precision(col: dict[str, str]) -> bool:
  """Returns True when a DECIMAL/NUMERIC column lacks exact precision/scale."""
  if col.get("DataType") not in _DECIMAL_SOURCE_TYPES:
    return False
  missing_ps = not col.get("NumericPrecision") or not col.get("NumericScale")
  placeholder_ps = (
      col.get("NumericPrecision") == "18" and col.get("NumericScale") == "0"
  )
  return missing_ps or placeholder_ps


def _row_catalog(row: dict[str, str]) -> str:
  """Returns the normalized lowercase TableCatalog for a metadata row."""
  return _strip(row.get("TableCatalog")).lower()


def _column_key(row: dict[str, str]) -> tuple[str, str, str]:
  """Returns the (schema, table, column) lookup tuple for a column row."""
  return (
      _strip(row.get("TableSchema")),
      _strip(row.get("TableName")),
      _strip(row.get("ColumnName")),
  )


def _table_key(row: dict[str, str]) -> tuple[str, str]:
  """Returns the lowercased (schema, table) key for database deduplication."""
  return (
      _strip(row.get("TableSchema")).lower(),
      _strip(row.get("TableName")).lower(),
  )


def read_file_or_gcs(path_or_uri: str) -> bytes:
  """Reads content from a local file path or a Cloud Storage URI.

  Args:
    path_or_uri: Local file path or Cloud Storage URI (starts with 'gs://').

  Returns:
    The content of the file as bytes.

  Raises:
    FileNotFoundError: If the local file does not exist.
    RuntimeError: If gcloud storage fails to read from Cloud Storage.
  """
  if path_or_uri.startswith("gs://"):
    cmd = ["gcloud", "storage", "cat", path_or_uri]
    try:
      return subprocess.check_output(cmd)
    except subprocess.CalledProcessError as e:
      raise RuntimeError(
          f"Failed to read from Cloud Storage '{path_or_uri}': {e}"
      ) from e
    except FileNotFoundError as e:
      raise RuntimeError(
          f"Cannot read '{path_or_uri}': the gcloud CLI was not found. Install"
          " the Google Cloud CLI, or download the file and pass a local path."
      ) from e
  if not os.path.exists(path_or_uri):
    raise FileNotFoundError(f"Local file not found: '{path_or_uri}'")
  with open(path_or_uri, "rb") as f:
    return f.read()


def _run_gcloud_copy(cmd: list[str], uri: str) -> None:
  """Runs a `gcloud storage cp` command, surfacing its stderr on failure."""
  try:
    subprocess.run(cmd, capture_output=True, check=True)
  except FileNotFoundError as e:
    raise RuntimeError(
        f"Cannot copy '{uri}': the gcloud CLI was not found. Install the"
        " Google Cloud CLI, or copy the files locally and pass a local path."
    ) from e
  except subprocess.CalledProcessError as e:
    stderr = (e.stderr or b"").decode("utf-8", errors="replace").strip()
    raise RuntimeError(
        f"Failed to copy from Cloud Storage '{uri}' (exit code"
        f" {e.returncode}): {stderr or e}"
    ) from e


def _strip(value: str | None) -> str:
  """Trims whitespace around Redshift catalog CSV fields."""
  return (value or "").strip()


def load_metadata_from_zip(
    zip_bytes: bytes,
) -> dict[str, list[dict[str, str]]]:
  """Extracts table and column metadata from a Redshift metadata.zip.

  Reads svv_tables.csv / svv_columns.csv (falling back to is_columns_private.csv
  and pg_views_private.csv, or generic tables.csv and columns.csv) and
  normalizes rows to the shared TableCatalog/TableSchema/TableName/ColumnName/
  DataType record shape. Cross-referencing svv_tables.csv and
  pg_views_private.csv ensures views (including late-binding views) and system
  catalogs are excluded so only physical user base tables are exported.

  Args:
    zip_bytes: Raw bytes of the metadata zip archive.

  Returns:
    A dictionary containing 'tables' and 'columns' lists of records.
  """
  result: dict[str, list[dict[str, str]]] = {"tables": [], "columns": []}
  prev_csv_limit = csv.field_size_limit()
  try:
    if prev_csv_limit < _MAX_CSV_FIELD_SIZE:
      csv.field_size_limit(_MAX_CSV_FIELD_SIZE)

    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zip_file:
      names = zip_file.namelist()
      by_base = {os.path.basename(n).lower(): n for n in names}

      def _rows(
          candidates: list[str],
      ) -> tuple[str | None, list[dict[str, str]]]:
        for candidate in candidates:
          member = by_base.get(candidate.lower())
          if member:
            with zip_file.open(member) as csv_file:
              rows = list(
                  csv.DictReader(
                      io.TextIOWrapper(csv_file, encoding="utf-8-sig")
                  )
              )
              if rows:
                return candidate, rows
        return None, []

      tables_filename, table_rows = _rows(["svv_tables.csv", "tables.csv"])
      views_filename, view_rows = _rows(["pg_views_private.csv", "views.csv"])
      columns_filename, column_rows = _rows(
          ["svv_columns.csv", "is_columns_private.csv", "columns.csv"]
      )
  finally:
    if csv.field_size_limit() != prev_csv_limit:
      csv.field_size_limit(prev_csv_limit)

  view_keys: set[tuple[str, str, str]] = set()
  if views_filename:
    for row in view_rows:
      v_cat = _strip(row.get("table_catalog") or row.get("TableCatalog"))
      v_schema = _strip(
          row.get("schemaname")
          or row.get("table_schema")
          or row.get("TableSchema")
      )
      v_name = _strip(
          row.get("viewname") or row.get("table_name") or row.get("TableName")
      )
      if v_name:
        view_keys.add((v_cat.lower(), v_schema.lower(), v_name.lower()))

  if tables_filename and table_rows:
    for row in table_rows:
      t_dict = {k: _strip(v) for k, v in row.items() if k is not None}
      t_schema = _strip(t_dict.get("TableSchema") or t_dict.get("table_schema"))
      if t_schema.lower() in _SYSTEM_SCHEMAS:
        continue
      t_name = _strip(t_dict.get("TableName") or t_dict.get("table_name"))
      t_cat = _strip(t_dict.get("TableCatalog") or t_dict.get("table_catalog"))
      raw_t_type = _strip(
          t_dict.get("TableType") or t_dict.get("table_type")
      ).upper()
      t_type = raw_t_type or "BASE TABLE"
      if (t_cat.lower(), t_schema.lower(), t_name.lower()) in view_keys or (
          not raw_t_type and ("", t_schema.lower(), t_name.lower()) in view_keys
      ):
        t_type = "VIEW"
      result["tables"].append({
          "TableCatalog": t_cat,
          "TableSchema": t_schema,
          "TableName": t_name,
          "TableType": t_type,
      })

  seen_tables: set[tuple[str, str, str]] = set()
  if columns_filename:
    for row in column_rows:
      schema = _strip(row.get("table_schema") or row.get("TableSchema"))
      if schema.lower() in _SYSTEM_SCHEMAS:
        continue
      tbl_name = _strip(row.get("table_name") or row.get("TableName"))
      catalog = _strip(row.get("table_catalog") or row.get("TableCatalog"))
      is_nullable = (
          _strip(
              row.get("is_nullable")
              or row.get("Nullable")
              or row.get("NULLABLE")
          ).upper()
          or "YES"
      )
      not_null = is_nullable in ("NO", "N", "FALSE")
      raw_dt = _strip(row.get("data_type") or row.get("DataType")).upper()
      udt_name = _strip(row.get("udt_name")).upper()
      if raw_dt == "USER-DEFINED" and udt_name:
        data_type = udt_name
      else:
        data_type = raw_dt

      radix = _strip(row.get("numeric_precision_radix"))
      if radix == "10" or data_type in _DECIMAL_SOURCE_TYPES:
        num_prec = _strip(
            row.get("numeric_precision") or row.get("NumericPrecision")
        )
        num_scale = _strip(row.get("numeric_scale") or row.get("NumericScale"))
      else:
        num_prec = ""
        num_scale = ""

      result["columns"].append({
          "TableCatalog": catalog,
          "TableSchema": schema,
          "TableName": tbl_name,
          "ColumnName": _strip(row.get("column_name") or row.get("ColumnName")),
          "OrdinalPosition": _strip(
              row.get("ordinal_position") or row.get("OrdinalPosition")
          ),
          "DataType": data_type,
          "ColumnLength": _strip(
              row.get("character_maximum_length") or row.get("ColumnLength")
          ),
          "NumericPrecision": num_prec,
          "NumericScale": num_scale,
          "Nullable": "N" if not_null else "Y",
          "ExplicitNotNull": "Y" if not_null else "N",
      })
      tbl_key = (catalog.lower(), schema.lower(), tbl_name.lower())
      if not table_rows and tbl_key not in seen_tables:
        seen_tables.add(tbl_key)
        is_view = any(
            (cat, schema.lower(), tbl_name.lower()) in view_keys
            for cat in (catalog.lower(), "")
        )
        result["tables"].append({
            "TableCatalog": catalog,
            "TableSchema": schema,
            "TableName": tbl_name,
            "TableType": "VIEW" if is_view else "BASE TABLE",
        })

  return result


def load_metadata_from_config_dir(
    config_dir: str,
) -> dict[str, list[dict[str, str]]]:
  """Loads table/column metadata from BigQuery Migration Service YAML configs.

  Args:
    config_dir: Local path to the BigQuery Migration Service metadata config
      directory.

  Returns:
    A dictionary containing 'tables' and 'columns' metadata parsed from YAMLs.
  """
  result: dict[str, list[dict[str, str]]] = {"tables": [], "columns": []}
  if not os.path.isdir(config_dir):
    return result

  for root, dirs, files in os.walk(config_dir):
    dirs.sort()
    for f in sorted(files):
      if not (f.endswith(".yaml") or f.endswith(".yml")):
        continue
      yaml_path = os.path.join(root, f)
      try:
        with open(yaml_path, "r", encoding="utf-8") as yaml_file:
          cfg = yaml.safe_load(yaml_file)
      except (yaml.YAMLError, OSError) as e:
        print(
            f"WARNING: Skipping unreadable or malformed YAML '{yaml_path}'"
            f" ({e}).",
            file=sys.stderr,
        )
        continue
      if not isinstance(cfg, dict):
        continue

      src_name = cfg.get("sourceName", "")
      parts = src_name.split(".") if src_name else []
      # Redshift names in BigQuery Migration Service are db.schema.table,
      # __DEFAULT_DATABASE__.schema.table, or schema.table.
      schema = parts[-2] if len(parts) >= 2 else ""
      table = parts[-1] if parts else f.rsplit(".", 1)[0]
      catalog = (
          parts[0]
          if len(parts) >= 3 and parts[0] != "__DEFAULT_DATABASE__"
          else ""
      )

      # Views are recreated, not exported; skipping them here keeps a view
      # from shadowing a same-named table in another database.
      if not (cfg.get("externalTableName") or cfg.get("externalTableDdlPath")):
        continue
      result["tables"].append({
          "TableCatalog": catalog,
          "TableSchema": schema,
          "TableName": table,
          "TableType": "BASE TABLE",
      })

      for idx, col in enumerate(cfg.get("columns") or [], start=1):
        if not isinstance(col, dict):
          continue
        src_type = col.get("sourceType") or {}
        src = (
            src_type
            if isinstance(src_type, dict)
            else {"genericName": src_type}
        )
        raw_code = str(src.get("name") or "").strip().upper()
        generic_name = str(src.get("genericName") or "").strip().upper()
        # Prefer raw Redshift type name ('binary varying', 'super', 'geometry',
        # 'geography', 'timetz', 'intervaly2m', 'intervald2s', etc.).
        data_type = raw_code or generic_name
        raw_prec = src.get("precision")
        raw_scale = src.get("scale")
        num_prec = str(raw_prec) if raw_prec is not None else ""
        num_scale = str(raw_scale) if raw_scale is not None else ""

        col_entry = {
            "TableCatalog": catalog,
            "TableSchema": schema,
            "TableName": table,
            "ColumnName": col.get("sourceName", ""),
            "OrdinalPosition": str(idx),
            "DataType": data_type,
            "NumericPrecision": num_prec,
            "NumericScale": num_scale,
            "Nullable": "N" if col.get("notNull") else "Y",
            "ExplicitNotNull": "Y" if col.get("notNull") else "N",
        }
        tgt_type = col.get("targetType") or {}
        tgt_name = (
            (
                str(tgt_type.get("name") or "")
                if isinstance(tgt_type, dict)
                else str(tgt_type)
            )
            .strip()
            .upper()
        )
        if tgt_name:
          col_entry["TargetType"] = tgt_name
        result["columns"].append(col_entry)

  return result


def _enrich_yaml_columns_from_zip(
    yaml_meta: dict[str, list[dict[str, str]]],
    zip_meta: dict[str, list[dict[str, str]]],
) -> set[int]:
  """Enriches BigQuery Migration Service YAML metadata with zip catalog details.

  BigQuery Migration Service translate_metadata for Redshift omits precision,
  scale, and notNull on NUMERIC/DECIMAL columns in metadata/config/*.yaml. When
  an extractor metadata.zip is present alongside the config directory, this
  function restores exact precision, scale, and NOT NULL constraints from
  svv_columns.csv or is_columns_private.csv.

  Args:
    yaml_meta: Metadata dictionary loaded from BigQuery Migration Service YAML
      config files.
    zip_meta: Metadata dictionary loaded from extractor metadata.zip.

  Returns:
    Object IDs (`id(col)`) of YAML column dicts matched in `zip_meta` that
    either already have exact precision or received `NumericPrecision` from
    `zip_meta`.
  """

  zip_cols: dict[tuple[str, str, str, str], dict[str, str]] = {}
  zip_cols_lower: dict[tuple[str, ...], list[dict[str, str]]] = {}
  for zip_col in zip_meta.get("columns", []):
    col_key = _column_key(zip_col)
    zip_cols[(_row_catalog(zip_col),) + col_key] = zip_col
    lower_key = tuple(part.lower() for part in col_key)
    zip_cols_lower.setdefault(lower_key, []).append(zip_col)

  enriched_ids: set[int] = set()
  for yaml_col in yaml_meta.get("columns", []):
    yaml_cat = _row_catalog(yaml_col)
    col_key = _column_key(yaml_col)
    zip_col = zip_cols.get((yaml_cat,) + col_key)
    if not zip_col:
      candidates = [
          cand
          for cand in zip_cols_lower.get(
              tuple(part.lower() for part in col_key), []
          )
          if not yaml_cat
          or not _row_catalog(cand)
          or _row_catalog(cand) == yaml_cat
      ]
      zip_col = candidates[0] if len(candidates) == 1 else None
    if not zip_col:
      continue
    if zip_col.get("NumericPrecision") or not _lacks_exact_precision(yaml_col):
      enriched_ids.add(id(yaml_col))
    if zip_col.get("ExplicitNotNull") == "Y":
      yaml_col["ExplicitNotNull"] = "Y"
      yaml_col["Nullable"] = "N"
    if _lacks_exact_precision(yaml_col) and zip_col.get("NumericPrecision"):
      yaml_col["NumericPrecision"] = zip_col.get("NumericPrecision", "")
      yaml_col["NumericScale"] = zip_col.get("NumericScale", "")
      prec = yaml_col["NumericPrecision"]
      fits_int64 = (
          yaml_col["NumericScale"] == "0"
          and prec.isdigit()
          and 1 <= int(prec) <= 18
      )
      if yaml_col.get("TargetType") == "INT64" and not fits_int64:
        yaml_col.pop("TargetType", None)
  return enriched_ids


def _warn_unenriched_numeric_columns(
    meta: dict[str, list[dict[str, str]]],
    enriched_ids: set[int],
) -> None:
  """Warns on stderr if un-enriched YAML NUMERIC columns remain."""
  unenriched: list[str] = []
  for col in meta.get("columns", []):
    if id(col) in enriched_ids:
      continue
    if _lacks_exact_precision(col):
      parts = [
          part
          for part in (
              _strip(col.get("TableSchema")),
              _strip(col.get("TableName")),
              _strip(col.get("ColumnName")),
          )
          if part
      ]
      unenriched.append(".".join(parts) or "<unknown>")
  if not unenriched:
    return
  preview = ", ".join(unenriched[:5])
  extra = f" (and {len(unenriched) - 5} more)" if len(unenriched) > 5 else ""
  print(
      f"WARNING: {len(unenriched)} BigQuery Migration Service YAML"
      " NUMERIC/DECIMAL column(s) lack exact precision/scale"
      f" ({preview}{extra}) and will fall back to DECIMAL(38,"
      " <unbounded-number-scale>) or default DECIMAL(18, 0)/BIGINT."
      " Pass --metadata-zip <path-to-redshift-metadata.zip> to restore exact"
      " DECIMAL(p, s) and NOT NULL details.",
      file=sys.stderr,
  )


def _find_config_dir(dir_path: str) -> str | None:
  """Locates the directory containing BigQuery Migration Service YAML configs.

  Args:
    dir_path: Root local directory to inspect for BigQuery Migration Service
      YAML configs.

  Returns:
    Path to the discovered config directory, or None when no `metadata/config`,
    `config`, or directory containing `.yaml`/`.yml` files is found.
  """
  for candidate in (
      os.path.join(dir_path, "metadata", "config"),
      os.path.join(dir_path, "config"),
  ):
    if os.path.isdir(candidate):
      return candidate
  for _, _, files in os.walk(dir_path):
    if any(f.endswith((".yaml", ".yml")) for f in files):
      return dir_path
  return None


def _find_nearby_metadata_zip(
    dir_path: str, search_parents: bool = True
) -> str | None:
  """Searches dir_path and sibling metadata/ directories for a metadata zip.

  Args:
    dir_path: Directory holding the BigQuery Migration Service YAML configs.
    search_parents: Also search metadata/ next to dir_path and its parent. Set
      to False for temporary download directories.

  Returns:
    The path to the first metadata zip found, or None when no matching `.zip`
    archive exists under the searched directories.
  """
  abs_dir = os.path.abspath(dir_path)
  search_roots = [abs_dir]
  if search_parents:
    search_roots += [
        os.path.join(os.path.dirname(abs_dir), "metadata"),
        os.path.join(os.path.dirname(os.path.dirname(abs_dir)), "metadata"),
    ]
  for sroot in search_roots:
    if not os.path.isdir(sroot):
      continue
    for root, dirs, files in os.walk(sroot):
      dirs.sort()
      for f in sorted(files):
        if f.endswith(".zip") and "metadata" in f.lower():
          return os.path.join(root, f)
  return None


def load_metadata_from_dir(
    dir_path: str,
    zip_bytes: bytes | None = None,
    search_parents: bool = True,
) -> dict[str, list[dict[str, str]]]:
  """Discovers metadata in a directory (YAML configs or embedded zip).

  Args:
    dir_path: Local translation metadata or config directory.
    zip_bytes: Optional extractor metadata.zip content (from --metadata-zip)
      used to enrich YAML columns. When omitted, a nearby metadata zip is
      searched for instead.
    search_parents: Allow the nearby-zip search to look in metadata/ directories
      next to dir_path and its parent.

  Returns:
    A dictionary containing 'tables' and 'columns' metadata.
  """
  config_dir = _find_config_dir(dir_path)
  if config_dir:
    res = load_metadata_from_config_dir(config_dir)
    if res["tables"] and res["columns"]:
      enriched_ids: set[int] = set()
      if zip_bytes is not None:
        enriched_ids = _enrich_yaml_columns_from_zip(
            res, load_metadata_from_zip(zip_bytes)
        )
      else:
        zip_path = _find_nearby_metadata_zip(
            dir_path, search_parents=search_parents
        )
        if zip_path:
          print(
              "INFO: Enriching BigQuery Migration Service YAML configs with"
              f" nearby metadata zip '{zip_path}'.",
              file=sys.stderr,
          )
          try:
            with open(zip_path, "rb") as zf:
              zip_meta = load_metadata_from_zip(zf.read())
            enriched_ids = _enrich_yaml_columns_from_zip(res, zip_meta)
          except (
              OSError,
              zipfile.BadZipFile,
              csv.Error,
              UnicodeDecodeError,
          ) as e:
            print(
                f"WARNING: Failed to read nearby metadata zip '{zip_path}'"
                f" ({e}); BigQuery Migration Service YAML NUMERIC"
                " precision/scale cannot be enriched.",
                file=sys.stderr,
            )
      _warn_unenriched_numeric_columns(res, enriched_ids)
      return res

  if zip_bytes is not None:
    return load_metadata_from_zip(zip_bytes)

  for root, dirs, files in os.walk(dir_path):
    dirs.sort()
    for f in sorted(files):
      if f.endswith(".zip") and "metadata" in f.lower():
        with open(os.path.join(root, f), "rb") as zf:
          return load_metadata_from_zip(zf.read())

  return {"tables": [], "columns": []}


def _resolve_and_load_metadata(
    path_or_uri: str | None,
    metadata_zip_path_or_uri: str | None = None,
) -> dict[str, list[dict[str, str]]]:
  """Resolves local or Cloud Storage metadata path/zip and loads metadata.

  Args:
    path_or_uri: Translation metadata directory, config directory, or zip. Pass
      None to load solely from `metadata_zip_path_or_uri` (returns empty
      metadata when both arguments are None).
    metadata_zip_path_or_uri: Optional extractor metadata.zip. Used on its own
      when path_or_uri is None or empty, or to enrich YAML configs from
      path_or_uri. When None, local directories still auto-discover nearby zips.

  Returns:
    A dictionary containing 'tables' and 'columns' metadata.
  """
  zip_bytes = (
      read_file_or_gcs(metadata_zip_path_or_uri)
      if metadata_zip_path_or_uri
      else None
  )
  if not path_or_uri:
    if zip_bytes is not None:
      return load_metadata_from_zip(zip_bytes)
    return {"tables": [], "columns": []}

  if path_or_uri.startswith("gs://"):
    if path_or_uri.endswith(".zip"):
      return load_metadata_from_zip(read_file_or_gcs(path_or_uri))
    with tempfile.TemporaryDirectory(prefix="bqms_meta_") as temp_dir:
      cmd = [
          "gcloud",
          "storage",
          "cp",
          "-r",
          path_or_uri.rstrip("/") + "/*",
          temp_dir,
      ]
      _run_gcloud_copy(cmd, path_or_uri)
      return load_metadata_from_dir(
          temp_dir, zip_bytes=zip_bytes, search_parents=False
      )
  if os.path.isdir(path_or_uri):
    return load_metadata_from_dir(path_or_uri, zip_bytes=zip_bytes)
  return load_metadata_from_zip(read_file_or_gcs(path_or_uri))


def _ordinal(col: dict[str, str]) -> int:
  pos = str(col.get("OrdinalPosition", ""))
  return int(pos) if pos.isdigit() else 999999


def _select_databases(
    metadata: dict[str, list[dict[str, str]]],
    databases: list[str] | None = None,
) -> dict[str, list[dict[str, str]]]:
  """Keeps one database's copy of each schema.table.

  A Redshift connection reads one database and the generated SQL is
  schema-qualified, so same-named tables from several databases in one BigQuery
  Migration Service config directory (db1.public.orders and db2.public.orders)
  can't share a script. Tables from databases outside `databases` are dropped
  (tables without
  a database qualifier are kept). When a schema.table still appears under more
  than one database, the first one is kept and a warning names the others.

  Args:
    metadata: Metadata dictionary with 'tables' and 'columns' lists.
    databases: Optional database allow-list (case-insensitive).

  Returns:
    The metadata dictionary restricted to one database per schema.table.
  """
  wanted = {d.lower() for d in databases} if databases else None

  def _wanted(cat: str) -> bool:
    return not wanted or not cat or cat.lower() in wanted

  rows = metadata.get("tables", [])
  has_table_rows = bool(rows)
  if wanted:
    rows = sorted(rows, key=lambda table: _row_catalog(table) not in wanted)
  chosen: dict[tuple[str, str], str] = {}
  duplicated: set[tuple[str, str]] = set()
  tables: list[dict[str, str]] = []
  for table in rows:
    tbl_type = _strip(table.get("TableType")).upper()
    if tbl_type and tbl_type not in ("BASE TABLE", "TABLE"):
      continue
    cat = _strip(table.get("TableCatalog"))
    if not _wanted(cat):
      continue
    key = _table_key(table)
    if key in chosen and chosen[key].lower() != cat.lower():
      print(
          f"WARNING: Skipping {cat}.{key[0]}.{key[1]}: {key[0]}.{key[1]} was"
          f" already loaded from database '{chosen[key]}'; pass --database to"
          " choose which database to export.",
          file=sys.stderr,
      )
      duplicated.add(key)
      continue
    chosen.setdefault(key, cat)
    tables.append(table)

  def _same_db(col: dict[str, str]) -> bool:
    key = _table_key(col)
    if has_table_rows and key not in chosen:
      return False
    chosen_cat = chosen.get(key, "").lower()
    col_cat = _row_catalog(col)
    if chosen_cat == col_cat:
      return True
    return key not in duplicated and not (chosen_cat and col_cat)

  columns = [
      col
      for col in metadata.get("columns", [])
      if _wanted(_strip(col.get("TableCatalog"))) and _same_db(col)
  ]
  return {"tables": tables, "columns": columns}


def _group_and_sort_columns(
    columns: list[dict[str, str]],
) -> tuple[
    dict[tuple[str, str], list[dict[str, str]]],
    dict[str, list[dict[str, str]]],
]:
  """Groups columns by (schema, table) and table name, sorted by ordinal."""
  by_schema_table: dict[tuple[str, str], list[dict[str, str]]] = {}
  by_table: dict[str, list[dict[str, str]]] = {}
  for col in columns:
    key = (
        _strip(col.get("TableSchema")),
        _strip(col.get("TableName")),
    )
    by_schema_table.setdefault(key, []).append(col)
  for (_, tbl), cols in by_schema_table.items():
    cols.sort(key=_ordinal)
    by_table.setdefault(tbl, cols)
  return by_schema_table, by_table


def _lookup_table_columns(
    by_schema_table: dict[tuple[str, str], list[dict[str, str]]],
    raw_schema: str,
    schema: str,
    tbl: str,
) -> list[dict[str, str]]:
  """Finds a table's columns without borrowing them from another schema.

  Args:
    by_schema_table: Column metadata keyed by (schema, table name).
    raw_schema: The schema recorded in the metadata for this table.
    schema: The effective schema after applying --default-schema.
    tbl: The table name.

  Returns:
    The table's column metadata, or an empty list when no unambiguous match
    exists.
  """
  for key in ((raw_schema, tbl), (schema, tbl), ("", tbl)):
    cols = by_schema_table.get(key)
    if cols:
      return cols
  # Case-insensitive fallback when CSV/YAML or --default-schema casing differs.
  tbl_l = tbl.lower()
  for cand_schema in (raw_schema.lower(), schema.lower(), ""):
    ci_matches = [
        c
        for (s, t), c in by_schema_table.items()
        if s.lower() == cand_schema and t.lower() == tbl_l and c
    ]
    if len(ci_matches) == 1:
      return ci_matches[0]
  if not schema:
    matches = [c for (_, t), c in by_schema_table.items() if t == tbl and c]
    if len(matches) == 1:
      return matches[0]
    ci_matches = [
        c for (_, t), c in by_schema_table.items() if t.lower() == tbl_l and c
    ]
    if len(ci_matches) == 1:
      return ci_matches[0]
  return []


# CUSTOMIZE: Table & Row Filtering -- Edit _filter_tables_to_export() to add
# custom schema/table inclusion or exclusion rules.
def _filter_tables_to_export(
    raw_tables: list[dict[str, str]],
    columns_by_table: dict[str, list[dict[str, str]]],
    schemas: set[str] | None = None,
    columns_by_schema_table: (
        dict[tuple[str, str], list[dict[str, str]]] | None
    ) = None,
    default_schema: str = "",
) -> list[dict[str, str]]:
  """Filters tables to export: drops views/system objects, applies filters.

  Args:
    raw_tables: Table rows from the metadata (may be empty).
    columns_by_table: Column metadata keyed by table name.
    schemas: Optional upper-cased schema allow-list.
    columns_by_schema_table: Column metadata keyed by (schema, table name), used
      when raw_tables is empty.
    default_schema: Fallback schema for entries without a TableSchema.

  Returns:
    The table entries to export, without duplicates.
  """
  out: list[dict[str, str]] = []
  seen: set[tuple[str, str]] = set()
  default_schema = _strip(default_schema)

  if raw_tables:
    for t in raw_tables:
      tbl = _strip(t.get("TableName"))
      schema = _strip(t.get("TableSchema")) or default_schema
      tbl_type = _strip(t.get("TableType")).upper()
      if tbl_type and tbl_type not in ("BASE TABLE", "TABLE"):
        continue
      if schema.lower() in _SYSTEM_SCHEMAS and (
          not schemas or schema.upper() not in schemas
      ):
        continue
      if schemas and schema.upper() not in schemas:
        continue
      if (schema.lower(), tbl.lower()) in seen:
        continue
      seen.add((schema.lower(), tbl.lower()))
      out.append(t)
    out.sort(
        key=lambda t: (
            _strip(t.get("TableSchema")) or default_schema,
            _strip(t.get("TableName")),
        )
    )
  elif columns_by_schema_table:
    for raw_schema, tbl in sorted(columns_by_schema_table):
      schema = raw_schema or default_schema
      if schema.lower() in _SYSTEM_SCHEMAS and (
          not schemas or schema.upper() not in schemas
      ):
        continue
      if schemas and schema.upper() not in schemas:
        continue
      if (schema.lower(), tbl.lower()) not in seen:
        seen.add((schema.lower(), tbl.lower()))
        out.append({"TableSchema": raw_schema, "TableName": tbl})
  else:
    for tbl in sorted(columns_by_table):
      cols = columns_by_table[tbl]
      raw_schema = _strip(cols[0].get("TableSchema")) if cols else ""
      schema = raw_schema or default_schema
      if schema.lower() in _SYSTEM_SCHEMAS and (
          not schemas or schema.upper() not in schemas
      ):
        continue
      if schemas and schema.upper() not in schemas:
        continue
      if (schema.lower(), tbl.lower()) not in seen:
        seen.add((schema.lower(), tbl.lower()))
        entry = {"TableName": tbl}
        if raw_schema:
          entry["TableSchema"] = raw_schema
        out.append(entry)
  return out


# ==============================================================================
# 2. Type-Safe SQL Generation Logic
# ==============================================================================

# Redshift folds identifiers (including double-quoted ones) to lowercase by
# default unless `SET enable_case_sensitive_identifier TO true` is active in
# the session. Plain lowercase names stay unquoted; mixed-case, uppercase,
# special-character, or reserved names are double-quoted so case-sensitive
# catalogs keep exact casing when that session setting is enabled.
_VALID_IDENT_REGEX = re.compile(r"^[a-z_][a-z0-9_$]*$")

# Redshift reserved keywords that commonly appear as column or table names in
# migrated schemas. Anything matching is double-quoted.
_REDSHIFT_RESERVED = frozenset((
    "AES128",
    "AES256",
    "ALL",
    "ALLOWOVERWRITE",
    "ANALYSE",
    "ANALYZE",
    "AND",
    "ANY",
    "ARRAY",
    "AS",
    "ASC",
    "AUTHORIZATION",
    "AZ64",
    "BACKUP",
    "BETWEEN",
    "BINARY",
    "BLANKSASNULL",
    "BOTH",
    "BYTEDICT",
    "BZIP2",
    "CASE",
    "CAST",
    "CHECK",
    "COLLATE",
    "COLUMN",
    "CONSTRAINT",
    "CREATE",
    "CREDENTIALS",
    "CROSS",
    "CURRENT_DATE",
    "CURRENT_TIME",
    "CURRENT_TIMESTAMP",
    "CURRENT_USER",
    "CURRENT_USER_ID",
    "DEFAULT",
    "DEFERRABLE",
    "DEFLATE",
    "DEFRAG",
    "DELTA",
    "DELTA32K",
    "DESC",
    "DISABLE",
    "DISTINCT",
    "DISTKEY",
    "DO",
    "ELSE",
    "EMPTYASNULL",
    "ENABLE",
    "ENCODE",
    "ENCRYPT",
    "ENCRYPTION",
    "END",
    "EXCEPT",
    "EXPLICIT",
    "FALSE",
    "FOR",
    "FOREIGN",
    "FREEZE",
    "FROM",
    "FULL",
    "GLOBALDICT256",
    "GLOBALDICT64K",
    "GRANT",
    "GROUP",
    "GZIP",
    "HAVING",
    "IDENTITY",
    "IGNORE",
    "ILIKE",
    "IN",
    "INITIALLY",
    "INNER",
    "INTERSECT",
    "INTERVAL",
    "INTO",
    "IS",
    "ISNULL",
    "JOIN",
    "LANGUAGE",
    "LEADING",
    "LEFT",
    "LIKE",
    "LIMIT",
    "LOCALTIME",
    "LOCALTIMESTAMP",
    "LUN",
    "LUNS",
    "LZO",
    "LZOP",
    "MINUS",
    "MOSTLY8",
    "MOSTLY16",
    "MOSTLY32",
    "NATURAL",
    "NEW",
    "NOT",
    "NOTNULL",
    "NULL",
    "NULLS",
    "OFF",
    "OFFLINE",
    "OFFSET",
    "OID",
    "OLD",
    "ON",
    "ONLY",
    "OPEN",
    "OR",
    "ORDER",
    "OUTER",
    "OVERLAPS",
    "PARALLEL",
    "PARTITION",
    "PERCENT",
    "PERMISSIONS",
    "PIVOT",
    "PLACING",
    "PRIMARY",
    "RAW",
    "READRATIO",
    "RECOVER",
    "REFERENCES",
    "REJECTLOG",
    "RESORT",
    "RESPECT",
    "RESTORE",
    "RIGHT",
    "RUNLENGTH",
    "SELECT",
    "SESSION_USER",
    "SIMILAR",
    "SNAPSHOT",
    "SOME",
    "SORTKEY",
    "SYSDATE",
    "SYSTEM",
    "TABLE",
    "TAG",
    "TDES",
    "TEXT255",
    "TEXT32K",
    "THEN",
    "TIMESTAMP",
    "TO",
    "TOP",
    "TRAILING",
    "TRUE",
    "TRUNCATECOLUMNS",
    "UNION",
    "UNIQUE",
    "UNNEST",
    "UNPIVOT",
    "USER",
    "USING",
    "VERBOSE",
    "WALLET",
    "WHEN",
    "WHERE",
    "WINDOW",
    "WITH",
    "WITHOUT",
    "ZSTD",
))

_INT_TARGET_TYPES = frozenset(
    ("INT64", "INT", "INTEGER", "BIGINT", "SMALLINT", "TINYINT", "BYTEINT")
)
_INT_TYPES = frozenset((
    "SMALLINT",
    "INT2",
    "INTEGER",
    "INT",
    "INT4",
    "BIGINT",
    "INT8",
    "TINYINT",
    "INT1",
    "BYTEINT",
    "INT64",
))
_NUMBER_TYPES = frozenset(("NUMERIC", "DECIMAL", "DEC", "NUMBER", "BIGNUMERIC"))
_FLOAT_TYPES = frozenset((
    "REAL",
    "FLOAT4",
    "DOUBLE PRECISION",
    "FLOAT8",
    "FLOAT",
    "DOUBLE",
    "FLOAT64",
))
_BOOL_TYPES = frozenset(("BOOLEAN", "BOOL"))
_DATE_TYPES = frozenset(("DATE",))
_TIME_TYPES = frozenset(("TIME", "TIME WITHOUT TIME ZONE"))
_TIMETZ_TYPES = frozenset(("TIMETZ", "TIME WITH TIME ZONE"))
_TIMESTAMP_TYPES = frozenset((
    "TIMESTAMP",
    "TIMESTAMP WITHOUT TIME ZONE",
    "DATETIME",
))
_TIMESTAMP_TZ_TYPES = frozenset((
    "TIMESTAMPTZ",
    "TIMESTAMP WITH TIME ZONE",
))
_CHAR_TYPES = frozenset(("CHAR", "CHARACTER", "BPCHAR", "NCHAR"))
_VARCHAR_TYPES = frozenset((
    "VARCHAR",
    "CHARACTER VARYING",
    "NVARCHAR",
    "TEXT",
    "STRING",
))
_BYTE_TYPES = frozenset((
    "VARBYTE",
    "BINARY VARYING",
    "VARBINARY",
    "BINARY",
    "BYTEA",
    "BYTES",
))
_SUPER_TYPES = frozenset(("SUPER",))
_SPATIAL_TYPES = frozenset(("GEOMETRY", "GEOGRAPHY"))
_INTERVAL_TYPES = frozenset((
    "INTERVAL",
    "INTERVALY2M",
    "INTERVALD2S",
    "INTERVAL YEAR TO MONTH",
    "INTERVAL DAY TO SECOND",
))
_HLLSKETCH_TYPES = frozenset(("HLLSKETCH",))
_IGNORED_TARGETS = frozenset(("ERROR_TYPE", "ERROR", "UNKNOWN"))
_TARGET_TYPE_SPLIT_REGEX = re.compile(r"[(<]")
_UNSAFE_FILENAME_REGEX = re.compile(r"[^A-Za-z0-9_-]+")


# DEFAULT SCAFFOLDING: Identifier quoting helper.
def quote_ident(ident: str) -> str:
  """Double-quotes a Redshift identifier when it is not a plain name.

  Args:
    ident: The raw SQL identifier string.

  Returns:
    The properly quoted or unquoted identifier.
  """
  if not ident:
    return ""
  if len(ident) >= 2 and ident.startswith('"') and ident.endswith('"'):
    inner = ident[1:-1].replace('""', '"').replace('"', '""')
    return f'"{inner}"'
  if not _VALID_IDENT_REGEX.match(ident) or ident.upper() in _REDSHIFT_RESERVED:
    escaped = ident.replace('"', '""')
    return f'"{escaped}"'
  return ident


_PARAM_TYPE_REGEX = re.compile(
    r"^(?P<base>[A-Z0-9_ ]+?)\s*\(\s*(?P<p>-?\d+|\*)"
    r"(?:\s*,\s*(?P<s>-?\d+))?\s*\)\s*(?P<rest>.*)$"
)


def _to_int(value: str | None) -> int | None:
  """Parses a signed integer string.

  Args:
    value: Optional numeric string. Passing None returns None.

  Returns:
    The parsed integer, or None when `value` is None, blank, or non-numeric.
  """
  value = str(value or "").strip()
  digits = value[1:] if value.startswith("-") else value
  return int(value) if digits.isdigit() else None


def _normalize_data_type(
    raw_type: str, precision: int | None, scale: int | None
) -> tuple[str, int | None, int | None]:
  """Normalizes a Redshift DATA_TYPE string into (base_type, p, s)."""
  dt = " ".join(raw_type.upper().split())
  if dt.startswith("INTERVAL"):
    return dt if dt in _INTERVAL_TYPES else "INTERVAL", precision, scale
  m = _PARAM_TYPE_REGEX.match(dt)
  if m:
    base = f"{m.group('base').strip()} {m.group('rest').strip()}".strip()
    if precision is None and m.group("p") != "*":
      precision = _to_int(m.group("p"))
    if scale is None and m.group("s") is not None:
      scale = _to_int(m.group("s"))
    if base in _NUMBER_TYPES and precision is not None and scale is None:
      scale = 0
    return base, precision, scale
  return dt, precision, scale


# CUSTOMIZE: Custom Type Projections -- Edit format_column_cast() to change
# how a Redshift type is projected before Parquet serialization (e.g. keep
# CHAR padding, widen unconstrained DECIMAL scale, cast DECIMAL(p,0) to
# BIGINT when targeting INT64, or handle SUPER values larger than Redshift's
# 65,535-byte JSON_SERIALIZE VARCHAR ceiling; pre-check with MAX(JSON_SIZE(col))
# if large SUPER documents may exist).
def format_column_cast(
    col: dict[str, str],
    target_bq_type: str | None = None,
    rtrim_char: bool = True,
    unbounded_number_scale: int = 9,
) -> str:
  """Generates a type-safe Redshift projection expression for Parquet export.

  The executor derives the Parquet schema from `cursor.description`, so the
  SQL projection here determines both the PyArrow type and the BigQuery column
  type compatible with `bq load --source_format=PARQUET`:

    SMALLINT / INTEGER / BIGINT          -> CAST AS BIGINT         -> INT64
    DECIMAL(p, 0)                        -> CAST AS DECIMAL(p, 0)  -> NUMERIC
    DECIMAL(p, s > 0)                    -> CAST AS DECIMAL(p, s)  -> NUMERIC
    DECIMAL (missing p/s from YAML)      -> CAST AS DECIMAL(38, 9) -> NUMERIC
    REAL / DOUBLE PRECISION              -> CAST AS DOUBLE PRECISION -> FLOAT64
    BOOLEAN                              -> col                    -> BOOL
    DATE                                 -> col                    -> DATE
    TIME / TIMETZ                        -> CAST AS TIME           -> TIME
    TIMESTAMP WITHOUT TIME ZONE          -> CAST AS TIMESTAMP      -> TIMESTAMP
    TIMESTAMP WITH TIME ZONE             -> CAST AS TIMESTAMPTZ    -> TIMESTAMP
    CHAR(n) / CHARACTER(n) / BPCHAR      -> RTRIM(col)             -> STRING
    VARCHAR / CHARACTER VARYING          -> col                    -> STRING
    VARBYTE / BINARY VARYING             -> col                    -> BYTES
    SUPER                                -> NULL-safe JSON_SERIALIZE -> STRING
    GEOMETRY / GEOGRAPHY                 -> ST_AsText(col)         -> STRING
    INTERVALY2M / INTERVALD2S            -> CAST AS VARCHAR(64)    -> STRING
    HLLSKETCH                            -> col                    -> STRING

  Args:
    col: Column metadata dict containing ColumnName, DataType, etc.
    target_bq_type: Optional BigQuery target type override. Passing None uses
      `col.get("TargetType")` or the default Redshift source-type mapping.
    rtrim_char: Strip CHAR(n)/BPCHAR trailing pad spaces (BigQuery STRING has no
      fixed-width semantics, so padded values would mismatch in validation).
    unbounded_number_scale: Fractional scale (0..37) for DECIMAL/NUMERIC columns
      whose precision/scale were omitted in un-enriched YAML (default 9).

  Returns:
    A SQL projection expression, e.g. 'CAST(ss_item_sk AS BIGINT) AS
    ss_item_sk'.
  """
  col_name = quote_ident(_strip(col.get("ColumnName")))
  data_type, precision, scale = _normalize_data_type(
      str(col.get("DataType") or ""),
      _to_int(col.get("NumericPrecision")),
      _to_int(col.get("NumericScale")),
  )
  explicit_target = (
      (target_bq_type or col.get("TargetType") or "").upper().strip()
  )
  explicit_base = (
      _TARGET_TYPE_SPLIT_REGEX.split(explicit_target, maxsplit=1)[0].strip()
      if explicit_target
      else ""
  )

  if 0 <= unbounded_number_scale <= _MAX_REDSHIFT_DECIMAL_SCALE:
    default_unb_scale = unbounded_number_scale
  else:
    logging.warning(
        "Out-of-range unbounded_number_scale=%d (expected 0..%d); falling back"
        " to 9.",
        unbounded_number_scale,
        _MAX_REDSHIFT_DECIMAL_SCALE,
    )
    default_unb_scale = 9

  # Ignore BigQuery Migration Service placeholder ERROR_TYPE targets (emitted
  # for SUPER, GEOMETRY, GEOGRAPHY, and INTERVAL columns), and keep
  # source-family defaults when the target matches the source type family (or
  # when BigQuery Migration Service maps Redshift `binary varying` / VARBYTE to
  # STRING instead of BYTES).
  if (
      explicit_base in _IGNORED_TARGETS
      or (explicit_base == "DATE" and data_type in _DATE_TYPES)
      or (explicit_base in ("BOOL", "BOOLEAN") and data_type in _BOOL_TYPES)
      or (
          explicit_base == "STRING"
          and (
              data_type in _CHAR_TYPES
              or data_type in _VARCHAR_TYPES
              or data_type in _BYTE_TYPES
          )
      )
      or (explicit_base == "BYTES" and data_type in _BYTE_TYPES)
      or (explicit_base == "JSON" and data_type in _SUPER_TYPES)
      or (explicit_base == "GEOGRAPHY" and data_type in _SPATIAL_TYPES)
  ):
    explicit_base = ""

  # Honor explicit target_bq_type overrides first.
  if explicit_base:
    if explicit_base in _INT_TARGET_TYPES:
      return f"CAST({col_name} AS BIGINT) AS {col_name}"
    if explicit_base in ("FLOAT64", "FLOAT", "DOUBLE"):
      return f"CAST({col_name} AS DOUBLE PRECISION) AS {col_name}"
    if explicit_base in ("BOOL", "BOOLEAN"):
      return f"CAST({col_name} AS BOOLEAN) AS {col_name}"
    if explicit_base == "DATE":
      return f"CAST({col_name} AS DATE) AS {col_name}"
    if explicit_base == "TIME":
      return f"CAST({col_name} AS TIME) AS {col_name}"
    if explicit_base == "DATETIME":
      if data_type in _TIMESTAMP_TZ_TYPES:
        return (
            f"CAST(({col_name} AT TIME ZONE 'UTC') AS TIMESTAMP) AS {col_name}"
        )
      return f"CAST({col_name} AS TIMESTAMP) AS {col_name}"
    if explicit_base == "TIMESTAMP":
      if data_type in _TIMESTAMP_TYPES or data_type in _DATE_TYPES:
        return (
            f"CAST((CAST({col_name} AS TIMESTAMP) AT TIME ZONE 'UTC') AS"
            f" TIMESTAMPTZ) AS {col_name}"
        )
      return f"CAST({col_name} AS TIMESTAMPTZ) AS {col_name}"
    if explicit_base in ("STRING", "JSON"):
      if data_type in _SUPER_TYPES:
        return (
            f"CASE WHEN {col_name} IS NULL THEN NULL"
            f" ELSE JSON_SERIALIZE({col_name}) END AS {col_name}"
        )
      if data_type in _SPATIAL_TYPES:
        return f"ST_AsText({col_name}) AS {col_name}"
      if data_type in _INTERVAL_TYPES:
        return f"CAST({col_name} AS VARCHAR(64)) AS {col_name}"
      if data_type in _HLLSKETCH_TYPES:
        return f"{col_name} AS {col_name}"
      return f"CAST({col_name} AS VARCHAR(65535)) AS {col_name}"
    if explicit_base == "BYTES":
      return f"CAST({col_name} AS VARBYTE) AS {col_name}"
    if explicit_base in ("NUMERIC", "DECIMAL"):
      if scale is not None and scale > 0:
        s_val = min(scale, _MAX_REDSHIFT_DECIMAL_SCALE)
        default_p = min(29 + s_val, 38)
        p_val = min(max(precision or default_p, s_val, 1), 38)
        return f"CAST({col_name} AS DECIMAL({p_val}, {s_val})) AS {col_name}"
      if scale is not None and scale <= 0:
        p_val = min(max(precision or 29, 1), 38)
        return f"CAST({col_name} AS DECIMAL({p_val}, 0)) AS {col_name}"
      return (
          f"CAST({col_name} AS DECIMAL(38, {default_unb_scale})) AS {col_name}"
      )
    if explicit_base == "BIGNUMERIC":
      if scale is not None and scale > 0:
        s_val = min(scale, _MAX_REDSHIFT_DECIMAL_SCALE)
        p_val = min(max(precision or 38, s_val, 1), 38)
        return f"CAST({col_name} AS DECIMAL({p_val}, {s_val})) AS {col_name}"
      if scale is not None and scale <= 0:
        p_val = min(max(precision or 38, 1), 38)
        return f"CAST({col_name} AS DECIMAL({p_val}, 0)) AS {col_name}"
      return (
          f"CAST({col_name} AS DECIMAL(38, {default_unb_scale})) AS {col_name}"
      )

  if data_type in _INT_TYPES:
    return f"CAST({col_name} AS BIGINT) AS {col_name}"

  if data_type in _NUMBER_TYPES:
    if scale is None:
      return (
          f"CAST({col_name} AS DECIMAL(38, {default_unb_scale})) AS {col_name}"
      )
    if scale <= 0:
      p_val = min(max(precision or 18, 1), 38)
      return f"CAST({col_name} AS DECIMAL({p_val}, 0)) AS {col_name}"
    s_val = min(scale, _MAX_REDSHIFT_DECIMAL_SCALE)
    p_val = min(max(precision or 38, s_val, 1), 38)
    return f"CAST({col_name} AS DECIMAL({p_val}, {s_val})) AS {col_name}"

  if data_type in _FLOAT_TYPES:
    return f"CAST({col_name} AS DOUBLE PRECISION) AS {col_name}"

  if data_type in _BOOL_TYPES or data_type in _DATE_TYPES:
    return f"{col_name} AS {col_name}"

  if data_type in _TIME_TYPES or data_type in _TIMETZ_TYPES:
    return f"CAST({col_name} AS TIME) AS {col_name}"

  if data_type in _TIMESTAMP_TYPES:
    return f"CAST({col_name} AS TIMESTAMP) AS {col_name}"

  if data_type in _TIMESTAMP_TZ_TYPES:
    return f"CAST({col_name} AS TIMESTAMPTZ) AS {col_name}"

  if data_type in _CHAR_TYPES:
    if rtrim_char:
      return f"RTRIM({col_name}) AS {col_name}"
    return f"{col_name} AS {col_name}"

  if data_type in _VARCHAR_TYPES or data_type in _BYTE_TYPES:
    return f"{col_name} AS {col_name}"

  if data_type in _SUPER_TYPES:
    return (
        f"CASE WHEN {col_name} IS NULL THEN NULL"
        f" ELSE JSON_SERIALIZE({col_name}) END AS {col_name}"
    )

  if data_type in _SPATIAL_TYPES:
    return f"ST_AsText({col_name}) AS {col_name}"

  if data_type in _INTERVAL_TYPES:
    return f"CAST({col_name} AS VARCHAR(64)) AS {col_name}"

  if data_type in _HLLSKETCH_TYPES:
    return f"{col_name} AS {col_name}"

  return f"CAST({col_name} AS VARCHAR(65535)) AS {col_name}"


# DEFAULT SCAFFOLDING: Table name qualification helper.
def _build_qualified_table_name(
    table_meta: dict[str, str], default_schema: str = ""
) -> str:
  """Builds a quoted schema.table name."""
  tbl = _strip(table_meta.get("TableName"))
  schema = _strip(table_meta.get("TableSchema")) or _strip(default_schema)
  return (
      f"{quote_ident(schema)}.{quote_ident(tbl)}"
      if schema
      else quote_ident(tbl)
  )


# CUSTOMIZE: Row Filters -- Edit _build_select_query() to add WHERE
# predicates (e.g. incremental extraction windows or partition filters).
def _build_select_query(
    table_meta: dict[str, str],
    columns: list[dict[str, str]],
    default_schema: str = "",
    rtrim_char: bool = True,
    unbounded_number_scale: int = 9,
) -> str:
  """Builds the explicit-cast SELECT statement for a single Redshift table.

  Args:
    table_meta: Table metadata dictionary with TableSchema and TableName.
    columns: Ordered list of column metadata dictionaries for the table.
    default_schema: Fallback schema name when TableSchema is empty.
    rtrim_char: Whether to RTRIM fixed-width CHAR(n)/BPCHAR columns.
    unbounded_number_scale: Fractional scale for DECIMAL columns missing p/s.

  Returns:
    A complete Redshift SELECT statement ending with a semicolon.
  """
  qualified = _build_qualified_table_name(table_meta, default_schema)
  if columns:
    body = ",\n".join(
        "  "
        + format_column_cast(
            c,
            rtrim_char=rtrim_char,
            unbounded_number_scale=unbounded_number_scale,
        )
        for c in columns
    )
  else:
    print(
        f"WARNING: No column metadata found for {qualified}; falling back to"
        " SELECT * without explicit Redshift casts or -- Required Columns:"
        " metadata.",
        file=sys.stderr,
    )
    body = "  *"
  return f"SELECT\n{body}\nFROM {qualified};"


def _is_not_null(col: dict[str, str]) -> bool:
  """Returns True when a column is marked non-nullable in YAML or zip CSV."""
  if "ExplicitNotNull" in col:
    return str(col.get("ExplicitNotNull", "N")).strip().upper() == "Y"
  return str(col.get("Nullable", "Y")).strip().upper() == "N"


def _sanitize_comment_token(val: str) -> str:
  """Replaces line breaks and NULs so SQL comment headers stay single-line."""
  return " ".join(str(val).replace("\x00", " ").splitlines()).strip()


# DEFAULT SCAFFOLDING: Primary SQL script generator and orchestration.
def generate_export_sql(
    metadata_path_or_uri: str | None = None,
    default_schema: str | None = None,
    schemas: list[str] | None = None,
    rtrim_char: bool = True,
    unbounded_number_scale: int = 9,
    metadata_zip_path_or_uri: str | None = None,
    databases: list[str] | None = None,
) -> str:
  """Generates the unified Redshift export SQL script.

  Each table section is introduced by a divider and a
  `-- Unload Table: <SCHEMA>.<TABLE> -> Parquet` marker that the executor uses
  to name the ./data_unload/[<SCHEMA>/]<TABLE>/ output directory.

  Args:
    metadata_path_or_uri: Path or Cloud Storage URI to translation metadata dir
      or zip. Pass None to generate directly from `metadata_zip_path_or_uri`.
    default_schema: Fallback schema when metadata omits it. Passing None leaves
      tables without a metadata schema unqualified.
    schemas: Optional schema allow-list (case-insensitive). Pass None to export
      all non-system schemas.
    rtrim_char: Strip CHAR(n)/BPCHAR trailing pad spaces.
    unbounded_number_scale: Fractional scale (0..37) for DECIMAL columns missing
      p/s.
    metadata_zip_path_or_uri: Optional path or Cloud Storage URI to an extractor
      metadata.zip. Used alone when `metadata_path_or_uri` is None, or alongside
      `metadata_path_or_uri` to restore exact DECIMAL(p, s) and NOT NULL details
      in BigQuery Migration Service YAML configs. When None, nearby zips are
      auto-discovered locally.
    databases: Optional database allow-list (case-insensitive), matched against
      the database part of 3-part metadata names. Pass None to keep the first
      database per schema.table.

  Returns:
    A complete Redshift SQL script string.
  """
  all_metadata = _resolve_and_load_metadata(
      metadata_path_or_uri, metadata_zip_path_or_uri
  )
  metadata = _select_databases(all_metadata, databases)
  by_schema_table, by_table = _group_and_sort_columns(
      metadata.get("columns", [])
  )
  schema_filter = {s.upper() for s in schemas} if schemas else None
  tables = _filter_tables_to_export(
      metadata.get("tables", []),
      by_table,
      schema_filter,
      columns_by_schema_table=by_schema_table,
      default_schema=default_schema or "",
  )
  if not tables:
    if schema_filter or databases:
      rows = all_metadata.get("tables", []) or all_metadata.get("columns", [])
      available = sorted(
          {_strip(t.get("TableSchema")) or _strip(default_schema) for t in rows}
      )
      dbs = sorted({_strip(t.get("TableCatalog")) for t in rows} - {""})
      print(
          "WARNING: No tables match the --schema/--database filters. Available"
          f" schemas: {', '.join(s for s in available if s) or '(none)'};"
          f" databases: {', '.join(dbs) or '(none)'}.",
          file=sys.stderr,
      )
    else:
      print(
          "WARNING: No base tables found in metadata to export.",
          file=sys.stderr,
      )
  generator_name = (
      os.path.basename(sys.argv[0]) if sys.argv and sys.argv[0] else ""
  ) or "export_redshift_tables_template.py"

  lines = [
      "-- " + "=" * 77,
      "-- Amazon Redshift to Parquet Type-Safe Data Export Script",
      f"-- Generated by bigquery-migration-data-exporter / {generator_name}",
      "-- Execute via psycopg2 and stream results to Snappy Parquet",
      "-- " + "=" * 77,
      "",
  ]
  divider = "-- " + "-" * 77
  for t in tables:
    tbl = _strip(t.get("TableName"))
    raw_schema = _strip(t.get("TableSchema"))
    schema = raw_schema or _strip(default_schema)
    cols = _lookup_table_columns(by_schema_table, raw_schema, schema, tbl)
    stmt = _build_select_query(
        t,
        cols,
        default_schema or "",
        rtrim_char=rtrim_char,
        unbounded_number_scale=unbounded_number_scale,
    )
    label = _sanitize_comment_token(f"{schema}.{tbl}" if schema else tbl)
    lines.append(f"{divider}\n-- Unload Table: {label} -> Parquet\n{divider}")
    required = [
        _sanitize_comment_token(_strip(c.get("ColumnName")))
        for c in cols
        if _is_not_null(c) and _strip(c.get("ColumnName"))
    ]
    if required:
      lines.append(f"-- Required Columns: {','.join(required)}")
    lines.append(stmt + "\n")
  return "\n".join(lines)


# ==============================================================================
# 3. CLI Main Router (DEFAULT SCAFFOLDING)
# ==============================================================================
# DEFAULT SCAFFOLDING: CLI argument parser and SQL file writer entrypoint.


def _parse_args(args: list[str] | None = None) -> argparse.Namespace:
  """Builds and parses CLI arguments for Redshift export SQL generation."""
  parser = argparse.ArgumentParser(
      description="Amazon Redshift Parquet Export SQL Generator (outputs .sql)."
  )
  parser.add_argument(
      "--translation-metadata-dir",
      "--translation-output",
      "--metadata-dir",
      "--config-dir",
      dest="metadata_path",
      help=(
          "Path or Cloud Storage URI to translation_output/metadata directory"
          " or config directory"
      ),
  )
  parser.add_argument(
      "--metadata-zip",
      dest="metadata_zip",
      help=(
          "Path or Cloud Storage URI to a Redshift extractor metadata.zip. Use"
          " it alone, or with --translation-metadata-dir to restore exact"
          " DECIMAL(p, s) and NOT NULL details in the BigQuery Migration"
          " Service YAML configs"
      ),
  )
  parser.add_argument(
      "--output-sql", help="File path to write the unified export SQL script"
  )
  parser.add_argument(
      "--output-dir",
      help="Directory to write individual per-table *_export.sql files",
  )
  parser.add_argument(
      "--default-schema",
      dest="default_schema",
      default=os.environ.get("REDSHIFT_SCHEMA", ""),
      help="Fallback source schema name (exact case) when omitted in metadata",
  )
  parser.add_argument(
      "--schema",
      action="append",
      dest="schemas",
      help="Only export tables in this schema (repeatable)",
  )
  parser.add_argument(
      "--database",
      action="append",
      dest="databases",
      help=(
          "Only export tables from this Redshift database (repeatable),"
          " matched against the database part of 3-part metadata names;"
          " tables without a database qualifier are kept"
      ),
  )
  parser.add_argument(
      "--keep-char-padding",
      action="store_true",
      help="Do not RTRIM CHAR(n)/BPCHAR columns",
  )
  parser.add_argument(
      "--unbounded-number-scale",
      type=int,
      default=9,
      help=(
          "Decimal scale (0..37) for DECIMAL/NUMERIC columns missing"
          " precision/scale (default: 9, supporting up to 29 integer digits)"
      ),
  )
  parsed = parser.parse_args(args)
  if not parsed.metadata_path and not parsed.metadata_zip:
    parser.error(
        "one of --translation-metadata-dir or --metadata-zip is required."
    )
  if not 0 <= parsed.unbounded_number_scale <= _MAX_REDSHIFT_DECIMAL_SCALE:
    parser.error(
        "--unbounded-number-scale must be between 0 and"
        f" {_MAX_REDSHIFT_DECIMAL_SCALE}."
    )
  return parsed


def _sanitize_sql_filename(label: str, used_filenames: set[str]) -> str:
  """Builds a safe, collision-free per-table SQL filename."""
  unquoted = label.replace('"', "").strip()
  safe_parts = [
      _UNSAFE_FILENAME_REGEX.sub("_", p.strip()).strip("_") or "table"
      for p in unquoted.split(".")
      if p.strip()
  ]
  stem = "_".join(safe_parts) if safe_parts else "table"
  filename = f"{stem}_export.sql"
  if filename.upper() in used_filenames and len(safe_parts) > 1:
    filename = f"{'__'.join(safe_parts)}_export.sql"
  idx = 2
  base_stem = filename[: -len("_export.sql")]
  while filename.upper() in used_filenames:
    filename = f"{base_stem}_{idx}_export.sql"
    idx += 1
  used_filenames.add(filename.upper())
  return filename


def _write_table_sql_files(sql: str, output_dir: str) -> list[str]:
  """Splits the unified SQL script and writes individual table SQL files."""
  os.makedirs(output_dir, exist_ok=True)
  divider = "-- " + "-" * 77
  chunks = sql.split(f"{divider}\n-- Unload Table: ")
  written: list[str] = []
  used_filenames: set[str] = set()
  for chunk in chunks[1:]:
    label = chunk.split(" -> Parquet")[0].strip()
    filename = _sanitize_sql_filename(label, used_filenames)
    path = os.path.join(output_dir, filename)
    with open(path, "w", encoding="utf-8") as f:
      f.write(f"{divider}\n-- Unload Table: {chunk}")
    written.append(path)
    print(f"Generated table export SQL: {path}")
  return written


def main() -> None:
  """CLI entrypoint for the Redshift Parquet export SQL generator."""
  args = _parse_args()
  sql = generate_export_sql(
      metadata_path_or_uri=args.metadata_path,
      default_schema=args.default_schema,
      schemas=args.schemas,
      rtrim_char=not args.keep_char_padding,
      unbounded_number_scale=args.unbounded_number_scale,
      metadata_zip_path_or_uri=args.metadata_zip,
      databases=args.databases,
  )
  if (args.schemas or args.databases) and "-- Unload Table:" not in sql:
    sys.exit("ERROR: No tables to export; check --schema/--database.")
  if args.output_sql:
    out_dir = os.path.dirname(os.path.abspath(args.output_sql))
    os.makedirs(out_dir, exist_ok=True)
    with open(args.output_sql, "w", encoding="utf-8") as f:
      f.write(sql)
    print(f"Generated unified export SQL: {args.output_sql}")
  if args.output_dir:
    _write_table_sql_files(sql, args.output_dir)
  if not args.output_sql and not args.output_dir:
    print(sql)


if __name__ == "__main__":
  main()
