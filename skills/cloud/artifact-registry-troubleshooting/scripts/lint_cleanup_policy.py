#!/usr/bin/env python3
"""Lints Artifact Registry cleanup policy JSON files offline.

Reads one or more cleanup policy JSON files (or `-` for stdin), validates them
against the documented Google Cloud Artifact Registry cleanup policy schema and
evaluation rules, and prints structured JSON findings to stdout.

Exit codes:
  0: No ERROR findings (WARNING/INFO findings may still be present).
  1: At least one ERROR finding.
  2: Usage, I/O, or JSON syntax error.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from typing import Any

_DOC_CONFIG = (
    "https://docs.cloud.google.com/artifact-registry/docs/repositories/cleanup-policy.md"
)
_DOC_OVERVIEW = (
    "https://docs.cloud.google.com/artifact-registry/docs/repositories/cleanup-policy-overview.md"
)

_MAX_POLICIES = 10
_VALID_ACTIONS = {"delete", "keep"}
_VALID_TAG_STATES = {"tagged", "untagged", "any"}
_POLICY_KEYS = {"name", "action", "condition", "mostRecentVersions"}
_CONDITION_KEYS = {
    "tagState",
    "tagPrefixes",
    "versionNamePrefixes",
    "packageNamePrefixes",
    "olderThan",
    "newerThan",
}
_MOST_RECENT_KEYS = {"packageNamePrefixes", "keepCount"}

_SNAKE_TO_CAMEL = {
    "most_recent_versions": "mostRecentVersions",
    "tag_state": "tagState",
    "tag_prefixes": "tagPrefixes",
    "version_name_prefixes": "versionNamePrefixes",
    "package_name_prefixes": "packageNamePrefixes",
    "older_than": "olderThan",
    "newer_than": "newerThan",
    "keep_count": "keepCount",
}

_DURATION_PART_RE = re.compile(r"(\d+(?:\.\d+)?)([smhd])")
_DURATION_FULL_RE = re.compile(r"^(?:\d+(?:\.\d+)?[smhd])+$")
_UNIT_SECONDS = {"s": 1.0, "m": 60.0, "h": 3600.0, "d": 86400.0}


def parse_duration_seconds(raw: Any) -> float | None:
  """Parses a cleanup duration string (s/m/h/d) into seconds, or None."""
  if not isinstance(raw, str):
    return None
  text = raw.strip()
  if not text or not _DURATION_FULL_RE.match(text):
    return None
  total = 0.0
  for num_str, unit in _DURATION_PART_RE.findall(text):
    total += float(num_str) * _UNIT_SECONDS[unit]
  return total if total > 0 else None


def _finding(
    file_path: str,
    severity: str,
    rule: str,
    policy: str,
    json_path: str,
    message: str,
    doc_url: str = _DOC_CONFIG,
) -> dict[str, str]:
  return {
      "file": file_path,
      "severity": severity,
      "rule": rule,
      "policy": policy,
      "path": json_path,
      "message": message,
      "doc_url": doc_url,
  }


def _check_unknown_keys(
    obj: dict[str, Any],
    allowed: set[str],
    file_path: str,
    policy_label: str,
    json_path: str,
    rule_id: str,
    findings: list[dict[str, str]],
) -> None:
  """Records ERROR findings for unrecognized keys in a mapping."""
  for key in sorted(obj):
    if key in allowed:
      continue
    hint = (
        f" Use camelCase '{_SNAKE_TO_CAMEL[key]}' instead."
        if key in _SNAKE_TO_CAMEL
        else ""
    )
    findings.append(
        _finding(
            file_path,
            "ERROR",
            rule_id,
            policy_label,
            f"{json_path}.{key}",
            f"Unknown field '{key}'.{hint}",
        )
    )


def _validate_prefix_list(
    value: Any,
    field_name: str,
    file_path: str,
    policy_label: str,
    json_path: str,
    findings: list[dict[str, str]],
) -> bool:
  """Validates that a prefix list is a non-empty list of strings."""
  if not isinstance(value, list) or not value:
    findings.append(
        _finding(
            file_path,
            "ERROR",
            "INVALID_PREFIX_LIST",
            policy_label,
            f"{json_path}.{field_name}",
            f"'{field_name}' must be a non-empty array of non-empty strings.",
        )
    )
    return False
  for idx, item in enumerate(value):
    if not isinstance(item, str) or not item:
      findings.append(
          _finding(
              file_path,
              "ERROR",
              "INVALID_PREFIX_LIST",
              policy_label,
              f"{json_path}.{field_name}[{idx}]",
              f"Every entry in '{field_name}' must be a non-empty string.",
          )
      )
      return False
  return True


def _lint_action(
    policy: dict[str, Any],
    file_path: str,
    policy_label: str,
    json_path: str,
    findings: list[dict[str, str]],
) -> str | None:
  """Validates policy action object and returns normalized action type."""
  action = policy.get("action")
  if not isinstance(action, dict) or not isinstance(action.get("type"), str):
    findings.append(
        _finding(
            file_path,
            "ERROR",
            "MISSING_OR_INVALID_ACTION",
            policy_label,
            f"{json_path}.action",
            (
                "'action' must be an object like {\"type\": \"Delete\"} or"
                " {\"type\": \"Keep\"}."
            ),
        )
    )
    return None

  extra_action_keys = set(action) - {"type"}
  if extra_action_keys:
    findings.append(
        _finding(
            file_path,
            "ERROR",
            "MISSING_OR_INVALID_ACTION",
            policy_label,
            f"{json_path}.action",
            (
                "Unexpected keys in 'action':"
                f" {', '.join(sorted(extra_action_keys))}."
            ),
        )
    )

  normalized = action["type"].strip().lower()
  if normalized not in _VALID_ACTIONS:
    findings.append(
        _finding(
            file_path,
            "ERROR",
            "MISSING_OR_INVALID_ACTION",
            policy_label,
            f"{json_path}.action.type",
            (
                f"Invalid action.type '{action['type']}'. Must be 'Delete' or"
                " 'Keep'."
            ),
        )
    )
    return None
  return normalized


def _lint_most_recent_versions(
    mrv: Any,
    action_type: str | None,
    file_path: str,
    policy_label: str,
    json_path: str,
    findings: list[dict[str, str]],
    scoped_mrv_policies: list[str],
) -> None:
  """Validates a policy mostRecentVersions block and records findings."""
  if action_type == "delete":
    findings.append(
        _finding(
            file_path,
            "ERROR",
            "MOST_RECENT_WITH_DELETE",
            policy_label,
            f"{json_path}.mostRecentVersions",
            (
                "'mostRecentVersions' is only valid with"
                " action.type='Keep', not 'Delete'."
            ),
        )
    )
  if not isinstance(mrv, dict):
    findings.append(
        _finding(
            file_path,
            "ERROR",
            "INVALID_KEEP_COUNT",
            policy_label,
            f"{json_path}.mostRecentVersions",
            "'mostRecentVersions' must be a JSON object.",
        )
    )
    return

  _check_unknown_keys(
      mrv,
      _MOST_RECENT_KEYS,
      file_path,
      policy_label,
      f"{json_path}.mostRecentVersions",
      "UNKNOWN_MOST_RECENT_FIELD",
      findings,
  )
  kc = mrv.get("keepCount")
  if isinstance(kc, bool) or not isinstance(kc, int) or kc <= 0:
    findings.append(
        _finding(
            file_path,
            "ERROR",
            "INVALID_KEEP_COUNT",
            policy_label,
            f"{json_path}.mostRecentVersions.keepCount",
            "'keepCount' must be a positive integer.",
        )
    )
  if mrv.get("packageNamePrefixes") is not None and _validate_prefix_list(
      mrv["packageNamePrefixes"],
      "packageNamePrefixes",
      file_path,
      policy_label,
      f"{json_path}.mostRecentVersions",
      findings,
  ):
    scoped_mrv_policies.append(policy_label)


def _lint_condition(
    cond: Any,
    action_type: str | None,
    file_path: str,
    policy_label: str,
    json_path: str,
    findings: list[dict[str, str]],
    broad_delete_names: list[str],
) -> None:
  """Validates a policy condition block and records findings."""
  if not isinstance(cond, dict) or not cond:
    findings.append(
        _finding(
            file_path,
            "ERROR",
            "EMPTY_CONDITION",
            policy_label,
            f"{json_path}.condition",
            "'condition' must be a non-empty JSON object.",
        )
    )
    return

  _check_unknown_keys(
      cond,
      _CONDITION_KEYS,
      file_path,
      policy_label,
      f"{json_path}.condition",
      "UNKNOWN_CONDITION_FIELD",
      findings,
  )
  if not any(v is not None for v in cond.values()):
    findings.append(
        _finding(
            file_path,
            "ERROR",
            "EMPTY_CONDITION",
            policy_label,
            f"{json_path}.condition",
            "'condition' must set at least one non-null filter field.",
        )
    )
    return

  tag_state_norm: str | None = None
  if cond.get("tagState") is not None:
    ts = cond["tagState"]
    if not isinstance(ts, str) or ts.strip().lower() not in _VALID_TAG_STATES:
      findings.append(
          _finding(
              file_path,
              "ERROR",
              "INVALID_TAG_STATE",
              policy_label,
              f"{json_path}.condition.tagState",
              (
                  f"Invalid tagState '{ts}'. Supported values are 'tagged',"
                  " 'untagged', or 'any'."
              ),
          )
      )
    else:
      tag_state_norm = ts.strip().lower()

  if cond.get("tagPrefixes") is not None:
    _validate_prefix_list(
        cond["tagPrefixes"],
        "tagPrefixes",
        file_path,
        policy_label,
        f"{json_path}.condition",
        findings,
    )
    if tag_state_norm != "tagged":
      findings.append(
          _finding(
              file_path,
              "ERROR",
              "TAG_PREFIXES_REQUIRES_TAGGED",
              policy_label,
              f"{json_path}.condition.tagPrefixes",
              (
                  "'tagPrefixes' requires 'tagState' to be 'tagged' (or"
                  " 'TAGGED'). Otherwise tagPrefixes is ignored and the policy"
                  " matches all tag states."
              ),
          )
      )

  for pfield in ("versionNamePrefixes", "packageNamePrefixes"):
    if cond.get(pfield) is not None:
      _validate_prefix_list(
          cond[pfield],
          pfield,
          file_path,
          policy_label,
          f"{json_path}.condition",
          findings,
      )

  for dur_key, ex1, ex2 in (
      ("olderThan", "30d", "12h"),
      ("newerThan", "7d", "24h"),
  ):
    if (
        cond.get(dur_key) is not None
        and parse_duration_seconds(cond[dur_key]) is None
    ):
      findings.append(
          _finding(
              file_path,
              "ERROR",
              "INVALID_DURATION",
              policy_label,
              f"{json_path}.condition.{dur_key}",
              (
                  f"Invalid duration '{cond[dur_key]}'. Use a positive"
                  f" duration ending in s, m, h, or d (for example '{ex1}' or"
                  f" '{ex2}')."
              ),
          )
      )

  if cond.get("olderThan") is not None and cond.get("newerThan") is not None:
    findings.append(
        _finding(
            file_path,
            "ERROR",
            "MUTUALLY_EXCLUSIVE_AGE_FIELDS",
            policy_label,
            f"{json_path}.condition",
            (
                "'olderThan' and 'newerThan' are mutually exclusive on the"
                " same condition; use separate policies instead."
            ),
        )
    )

  if action_type == "delete":
    has_narrowing = any(
        cond.get(k) is not None
        for k in (
            "tagPrefixes",
            "versionNamePrefixes",
            "packageNamePrefixes",
            "olderThan",
            "newerThan",
        )
    )
    if not has_narrowing and tag_state_norm in (None, "any"):
      findings.append(
          _finding(
              file_path,
              "WARNING",
              "UNBOUNDED_DELETE_ALL",
              policy_label,
              f"{json_path}.condition",
              (
                  "Delete policy has no age or prefix filters and matches all"
                  " tag states. Verify keep policies or dry-run logs before"
                  " disabling --dry-run."
              ),
              _DOC_OVERVIEW,
          )
      )
    if cond.get("packageNamePrefixes") is None:
      broad_delete_names.append(policy_label)


def _lint_single_policy(
    policy: Any,
    idx: int,
    file_path: str,
    seen_names: set[str],
    findings: list[dict[str, str]],
    broad_delete_names: list[str],
    scoped_mrv_policies: list[str],
) -> str | None:
  """Validates one cleanup policy object and returns normalized action type."""
  json_path = f"$[{idx}]"
  if not isinstance(policy, dict):
    findings.append(
        _finding(
            file_path,
            "ERROR",
            "POLICY_NOT_OBJECT",
            f"index:{idx}",
            json_path,
            "Each cleanup policy entry must be a JSON object.",
        )
    )
    return None

  raw_name = policy.get("name")
  policy_label = (
      raw_name
      if isinstance(raw_name, str) and raw_name.strip()
      else f"index:{idx}"
  )
  if not isinstance(raw_name, str) or not raw_name.strip():
    findings.append(
        _finding(
            file_path,
            "ERROR",
            "MISSING_OR_EMPTY_NAME",
            policy_label,
            f"{json_path}.name",
            "Each policy must include a non-empty string 'name'.",
        )
    )
  elif raw_name in seen_names:
    findings.append(
        _finding(
            file_path,
            "ERROR",
            "DUPLICATE_POLICY_NAME",
            policy_label,
            f"{json_path}.name",
            (
                f"Duplicate policy name '{raw_name}'. Policy names must be"
                " unique within a repository."
            ),
        )
    )
  else:
    seen_names.add(raw_name)

  _check_unknown_keys(
      policy,
      _POLICY_KEYS,
      file_path,
      policy_label,
      json_path,
      "UNKNOWN_POLICY_FIELD",
      findings,
  )
  action_type = _lint_action(
      policy, file_path, policy_label, json_path, findings
  )

  has_cond = policy.get("condition") is not None
  has_mrv = policy.get("mostRecentVersions") is not None
  if not has_cond and not has_mrv:
    findings.append(
        _finding(
            file_path,
            "ERROR",
            "MISSING_CONDITION_TYPE",
            policy_label,
            json_path,
            "Policy must define either 'condition' or 'mostRecentVersions'.",
        )
    )
    return action_type

  if has_cond and has_mrv:
    findings.append(
        _finding(
            file_path,
            "ERROR",
            "BOTH_CONDITION_AND_MOST_RECENT",
            policy_label,
            json_path,
            (
                "Policy cannot define both 'condition' and"
                " 'mostRecentVersions'."
            ),
        )
    )

  if has_mrv:
    _lint_most_recent_versions(
        policy["mostRecentVersions"],
        action_type,
        file_path,
        policy_label,
        json_path,
        findings,
        scoped_mrv_policies,
    )
  if has_cond:
    _lint_condition(
        policy["condition"],
        action_type,
        file_path,
        policy_label,
        json_path,
        findings,
        broad_delete_names,
    )
  return action_type


def lint_policies_data(
    data: Any, file_path: str = "<input>"
) -> list[dict[str, str]]:
  """Validates parsed JSON cleanup policy data and returns findings."""
  findings: list[dict[str, str]] = []
  if not isinstance(data, list):
    findings.append(
        _finding(
            file_path,
            "ERROR",
            "TOP_LEVEL_NOT_LIST",
            "<root>",
            "$",
            "Cleanup policy JSON must be a top-level array of policy objects.",
        )
    )
    return findings

  if not data:
    findings.append(
        _finding(
            file_path,
            "WARNING",
            "EMPTY_POLICY_LIST",
            "<root>",
            "$",
            (
                "Policy array is empty. Applying an empty list removes all"
                " existing cleanup policies from the repository."
            ),
        )
    )
    return findings

  if len(data) > _MAX_POLICIES:
    findings.append(
        _finding(
            file_path,
            "ERROR",
            "TOO_MANY_POLICIES",
            "<root>",
            "$",
            (
                f"Found {len(data)} policies; Artifact Registry allows at most"
                f" {_MAX_POLICIES} cleanup policies per repository."
            ),
            _DOC_OVERVIEW,
        )
    )

  seen_names: set[str] = set()
  delete_count = 0
  keep_count = 0
  broad_delete_names: list[str] = []
  scoped_mrv_policies: list[str] = []

  for idx, policy in enumerate(data):
    action_type = _lint_single_policy(
        policy,
        idx,
        file_path,
        seen_names,
        findings,
        broad_delete_names,
        scoped_mrv_policies,
    )
    if action_type == "delete":
      delete_count += 1
    elif action_type == "keep":
      keep_count += 1

  if keep_count > 0 and delete_count == 0:
    findings.append(
        _finding(
            file_path,
            "WARNING",
            "KEEP_ONLY_NO_DELETE",
            "<root>",
            "$",
            (
                "File defines Keep policy(ies) with zero Delete policies. Keep"
                " policies alone never delete artifacts and produce no dry-run"
                " BatchDeleteVersions audit logs."
            ),
            _DOC_OVERVIEW,
        )
    )

  if scoped_mrv_policies and broad_delete_names:
    findings.append(
        _finding(
            file_path,
            "WARNING",
            "MOST_RECENT_PACKAGE_PREFIX_SCOPE",
            ", ".join(scoped_mrv_policies),
            "$",
            (
                "Keep mostRecentVersions with packageNamePrefixes retains"
                " versions only for matching package prefixes; packages outside"
                " those prefixes remain eligible for Delete policy(ies):"
                f" {', '.join(broad_delete_names)}."
            ),
        )
    )

  return findings


def main(argv: list[str] | None = None) -> int:
  parser = argparse.ArgumentParser(
      description=(
          "Offline linter for Google Cloud Artifact Registry cleanup policy"
          " JSON files."
      )
  )
  parser.add_argument(
      "paths",
      nargs="+",
      help="Path(s) to cleanup policy JSON files (use '-' to read from stdin).",
  )
  args = parser.parse_args(argv)

  all_findings: list[dict[str, str]] = []
  for path in args.paths:
    try:
      if path == "-":
        raw = sys.stdin.read()
        label = "<stdin>"
      else:
        if not os.path.isfile(path):
          print(f"Error: file not found: {path}", file=sys.stderr)
          return 2
        with open(path, "r", encoding="utf-8") as fh:
          raw = fh.read()
        label = path
      data = json.loads(raw)
    except (OSError, UnicodeDecodeError) as exc:
      print(f"Error reading {path}: {exc}", file=sys.stderr)
      return 2
    except json.JSONDecodeError as exc:
      print(f"Invalid JSON in {path}: {exc}", file=sys.stderr)
      return 2

    all_findings.extend(lint_policies_data(data, label))

  errors = sum(1 for f in all_findings if f["severity"] == "ERROR")
  warnings = sum(1 for f in all_findings if f["severity"] == "WARNING")
  infos = sum(1 for f in all_findings if f["severity"] == "INFO")

  report = {
      "summary": {
          "files": len(args.paths),
          "errors": errors,
          "warnings": warnings,
          "info": infos,
      },
      "findings": all_findings,
  }
  print(json.dumps(report, indent=2))
  return 1 if errors > 0 else 0


if __name__ == "__main__":
  sys.exit(main())
