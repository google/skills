#!/usr/bin/env python3
"""Offline JSON aggregator and filter for Assured Workloads violations.

Reads violation lists saved by `gcloud assured workloads violations list
--format=json` or `scripts/fetch_violations.py list` and produces:
  * `scorecards`  Violation scorecards per queried view (Org Policy and
                  Resource) with UNRESOLVED / EXCEPTION / RESOLVED counts,
                  severity breakdown, top-5 quick-filter counts per dimension,
                  and the 10 most recent violations — capped under 48 KB.
  * `related`     One violation plus its child resource violations (for
                  ORG_POLICY) or parent org policy violation and other
                  violations on the same resource (for RESOURCE).

This script calls no API, invokes no external binary, and needs no credentials.

Exit codes:
  0  Success.
  1  Bad input: missing file, invalid JSON, or wrapped command failure.
  2  Usage error (invalid flag or unknown `--state` value).
"""

# Runs on the user's machine with plain `python3` and only the standard
# library, so it uses argparse rather than absl.
from __future__ import annotations

import argparse
import collections
from collections.abc import Iterable, Mapping, Sequence
import copy
import json
import re
import sys
from typing import Any

VIEW_ASSURED_WORKLOADS = "VIOLATION_VIEW_ASSURED_WORKLOADS"
VIEW_DATA_BOUNDARY = "VIOLATION_VIEW_DATA_BOUNDARY"
VIEWS: tuple[str, ...] = (VIEW_ASSURED_WORKLOADS, VIEW_DATA_BOUNDARY)

VIEW_FLAG_TO_ENUM: Mapping[str, str] = {
    "assured-workloads": VIEW_ASSURED_WORKLOADS,
    "data-boundary": VIEW_DATA_BOUNDARY,
    VIEW_ASSURED_WORKLOADS: VIEW_ASSURED_WORKLOADS,
    VIEW_DATA_BOUNDARY: VIEW_DATA_BOUNDARY,
}
VIEW_LABELS: Mapping[str, str] = {
    VIEW_ASSURED_WORKLOADS: "Assured Workloads",
    VIEW_DATA_BOUNDARY: "Assured Workloads (new)",
}
VIOLATION_TYPES: tuple[str, ...] = ("ORG_POLICY", "RESOURCE")
STATE_ORDER: tuple[str, ...] = ("UNRESOLVED", "EXCEPTION", "RESOLVED")
SEVERITY_ORDER: tuple[str, ...] = (
    "CRITICAL",
    "HIGH",
    "MEDIUM",
    "LOW",
    "UNSPECIFIED",
)
STATE_ALIASES: Mapping[str, tuple[str, ...]] = {
    "UNRESOLVED": ("UNRESOLVED",),
    "EXCEPTION": ("EXCEPTION",),
    "EXCEPTED": ("EXCEPTION",),
    "ACKNOWLEDGED": ("EXCEPTION",),
    "RESOLVED": ("RESOLVED",),
    "ACTIVE": ("UNRESOLVED", "EXCEPTION"),
}
AW_QUICK_FILTER_DIMENSIONS: tuple[str, ...] = (
    "state",
    "orgPolicyConstraint",
    "category",
    "complianceType",
    "workloadDisplayName",
    "resourceType",
    "project",
)
DB_QUICK_FILTER_DIMENSIONS: tuple[str, ...] = (
    "state",
    "orgPolicyConstraint",
    "category",
    "complianceType",
    "workloadDisplayName",
    "resourceType",
)
FUZZY_DIMENSIONS: frozenset[str] = frozenset({"category", "complianceType"})
_CATEGORY_SYNONYM_GROUPS: tuple[frozenset[str], ...] = (
    frozenset({"access", "publicaccess", "iampolicy"}),
)

TOP_QUICK_FILTERS_LIMIT = 5
MOST_RECENT_LIMIT = 10
MAX_OUTPUT_BYTES = 48 * 1024

_ORGPOLICY_PREFIX = "//orgpolicy.googleapis.com/"
_SCOPE_PREFIXES: tuple[str, ...] = ("organizations/", "folders/", "projects/")
_FAILURE_MARKERS: tuple[str, ...] = (
    "ERROR:",
    "CRITICAL:",
    "Traceback (most recent call last)",
)
_SEPARATOR_RE = re.compile(r"[\s_\-]+")

_EXAMPLES = """\
examples:
  WORKDIR=$(mktemp -d)
  python3 scripts/summarize_violations.py scorecards "$WORKDIR/violations.json"
  python3 scripts/summarize_violations.py scorecards "$WORKDIR/violations.json" \\
      --state=UNRESOLVED --category=Location \\
      --org-policy-constraint=gcp.resourceLocations
  python3 scripts/summarize_violations.py scorecards \\
      --aw-file=aw.json --db-file=db.json
  python3 scripts/summarize_violations.py related --violation-id=v-0001 \\
      --violation-file="$WORKDIR/violation.json" "$WORKDIR/violations.json"
"""


class UsageError(ValueError):
  """Invalid CLI flag or filter value."""


def parse_json(text: str) -> Any:
  """Parses JSON, skipping leading notice lines and unwrapping envelopes.

  `gcloud` can print lines like `Using endpoint [...]` before JSON, and some
  tool runners wrap output in `{"response": {"stdout": ..., "stderr": ...}}`.

  Args:
    text: Raw command output or file contents.

  Returns:
    Parsed JSON value.

  Raises:
    ValueError: If no JSON is found or a wrapped command reported an error.
  """
  decoder = json.JSONDecoder()
  line_starts = [0] + [match.end() for match in re.finditer(r"\n", text)]
  for start in line_starts:
    rest = text[start:].lstrip(" \t")
    if rest[:1] in ("[", "{"):
      try:
        parsed = decoder.raw_decode(rest)[0]
      except ValueError:
        continue
      return _unwrap_envelope(parsed)
  raise ValueError("no JSON found")


def _unwrap_envelope(parsed: Any) -> Any:
  """Unwraps `{"response": {"stdout": ..., "stderr": ...}}` tool envelopes."""
  if not isinstance(parsed, dict) or not isinstance(
      parsed.get("response"), dict
  ):
    return parsed
  response = parsed["response"]
  stdout = str(response.get("stdout") or "")
  stderr = str(response.get("stderr") or "")
  if any(marker in stderr for marker in _FAILURE_MARKERS):
    raise ValueError(f"wrapped command failed: {stderr.strip()}")
  return parse_json(stdout) if stdout.strip() else []


def normalize_name(name: str) -> str:
  """Restores the `workloads/-/` segment omitted in Data Boundary list names."""
  if "/violations/" in name and "/workloads/" not in name:
    return name.replace("/violations/", "/workloads/-/violations/", 1)
  return name


def short_violation_id(violation: Mapping[str, Any]) -> str:
  """Returns the short violation ID (last path segment)."""
  if violation.get("violationId"):
    return str(violation["violationId"])
  name = str(violation.get("name") or "")
  if "/violations/" in name:
    return name.rsplit("/violations/", 1)[-1]
  return name or "unknown"


def location_of(violation: Mapping[str, Any]) -> str:
  """Extracts the region segment from `violation['name']`, or empty string."""
  parts = str(violation.get("name") or "").split("/")
  if len(parts) >= 4 and parts[2] == "locations":
    return parts[3]
  return ""


def workload_id_of(violation: Mapping[str, Any]) -> str:
  """Extracts the workload ID segment from `violation['name']`, or ''."""
  parts = normalize_name(str(violation.get("name") or "")).split("/")
  if len(parts) >= 6 and parts[4] == "workloads" and parts[5] != "-":
    return parts[5]
  return ""


def infer_view(violation: Mapping[str, Any]) -> str:
  """Infers monitoring view when a raw violation file has no view wrapper."""
  explicit = str(violation.get("_view") or "")
  if explicit in VIEW_FLAG_TO_ENUM:
    return VIEW_FLAG_TO_ENUM[explicit]
  if violation.get("affectedFrameworks") or violation.get(
      "remediationMarkdown"
  ):
    return VIEW_DATA_BOUNDARY
  name = str(violation.get("name") or "")
  if "/workloads/-/" in name or (
      "/violations/" in name and "/workloads/" not in name
  ):
    return VIEW_DATA_BOUNDARY
  return VIEW_ASSURED_WORKLOADS


def split_policy(policy: str) -> tuple[str, str]:
  """Returns `(scope, constraint)` from a `nonCompliantOrgPolicy` value.

  Handles `folders/1/policies/C`, the `//orgpolicy.googleapis.com/` prefix, and
  Data Boundary paths that append `/policies/{cloudControl}` after the
  constraint. Returns `("", "")` for non-orgpolicy `//...` resource URIs.

  Args:
    policy: Value of `nonCompliantOrgPolicy`.

  Returns:
    `(scope, constraint)` tuple, or `("", "")` when no policy path is present.
  """
  if policy.startswith(_ORGPOLICY_PREFIX):
    policy = policy[len(_ORGPOLICY_PREFIX) :]
  elif policy.startswith("//"):
    return "", ""
  head, sep, tail = policy.partition("/policies/")
  if not sep:
    return "", ""
  parts = head.split("/")
  if len(parts) != 2 or not head.startswith(_SCOPE_PREFIXES):
    return "", ""
  return head, tail.split("/", 1)[0]


def org_policy_constraint(violation: Mapping[str, Any]) -> str:
  """Extracts the org policy constraint name without `constraints/`."""
  raw_policy = str(violation.get("nonCompliantOrgPolicy") or "")
  _, constraint = split_policy(raw_policy)
  if constraint:
    return constraint.removeprefix("constraints/")
  raw = str(violation.get("orgPolicyConstraint") or "")
  return raw.removeprefix("constraints/")


def violation_type(violation: Mapping[str, Any]) -> str:
  """Returns `ORG_POLICY` or `RESOURCE`."""
  explicit = str(violation.get("violationType") or "").upper()
  if explicit in VIOLATION_TYPES:
    return explicit
  if violation.get("resourceName") or violation.get("resourceType"):
    return "RESOURCE"
  return "ORG_POLICY"


def normalize_state(state: Any) -> str:
  """Normalizes an API state string to UNRESOLVED, EXCEPTION, or RESOLVED."""
  upper = str(state or "").upper()
  if upper in ("EXCEPTION", "EXCEPTED", "ACKNOWLEDGED"):
    return "EXCEPTION"
  if upper == "RESOLVED":
    return "RESOLVED"
  return "UNRESOLVED"


def normalize_severity(severity: Any) -> str:
  """Normalizes severity onto CRITICAL/HIGH/MEDIUM/LOW/UNSPECIFIED."""
  upper = str(severity or "").upper()
  if upper in SEVERITY_ORDER:
    return upper
  return "UNSPECIFIED"


def compliance_type(violation: Mapping[str, Any]) -> str:
  """Returns affected frameworks (Data Boundary) or workload regime."""
  frameworks = violation.get("affectedFrameworks")
  if isinstance(frameworks, list) and frameworks:
    return ", ".join(str(item) for item in frameworks)
  for key in ("complianceType", "complianceRegime", "framework"):
    if violation.get(key):
      return str(violation[key])
  return ""


def workload_display_name(violation: Mapping[str, Any]) -> str:
  """Returns workload display name, falling back to workload ID in `name`."""
  for key in ("workloadDisplayName", "workloadName"):
    if violation.get(key):
      return str(violation[key])
  return workload_id_of(violation)


def project_of(violation: Mapping[str, Any]) -> str:
  """Extracts the project number or ID associated with a violation."""
  if violation.get("parentProjectNumber"):
    return str(violation["parentProjectNumber"])
  if violation.get("project"):
    return str(violation["project"]).removeprefix("projects/")
  scope, _ = split_policy(str(violation.get("nonCompliantOrgPolicy") or ""))
  if scope.startswith("projects/"):
    return scope.split("/", 1)[1]
  resource = str(violation.get("resourceName") or "")
  if "/projects/" in resource:
    return resource.split("/projects/", 1)[1].split("/", 1)[0]
  return ""


def dimension_value(violation: Mapping[str, Any], dimension: str) -> str:
  """Returns the value of a quick-filter or filter dimension."""
  if dimension == "state":
    return normalize_state(violation.get("state"))
  if dimension == "orgPolicyConstraint":
    return org_policy_constraint(violation)
  if dimension == "category":
    return str(violation.get("category") or "")
  if dimension == "complianceType":
    return compliance_type(violation)
  if dimension == "workloadDisplayName":
    return workload_display_name(violation)
  if dimension == "resourceType":
    return str(violation.get("resourceType") or "")
  if dimension == "project":
    return project_of(violation)
  if dimension == "violationType":
    return violation_type(violation)
  if dimension == "resourceName":
    return str(violation.get("resourceName") or "")
  if dimension == "associatedOrgPolicyViolationId":
    return str(violation.get("associatedOrgPolicyViolationId") or "")
  if dimension == "violationId":
    return short_violation_id(violation)
  return str(violation.get(dimension) or "")


def _canonical(value: str) -> str:
  """Lowercases, strips `constraints/`, and removes whitespace/separators."""
  cleaned = value.strip().lower().removeprefix("constraints/")
  return _SEPARATOR_RE.sub("", cleaned)


def parse_states(raw_values: Sequence[str]) -> list[str]:
  """Expands and validates `--state` values, rejecting unknown states."""
  expanded: list[str] = []
  for raw in raw_values:
    key = raw.strip().upper()
    if key not in STATE_ALIASES:
      raise UsageError(
          f"unknown --state {raw!r}; expected one of: "
          "UNRESOLVED, EXCEPTION, RESOLVED, ACTIVE."
      )
    for state in STATE_ALIASES[key]:
      if state not in expanded:
        expanded.append(state)
  return expanded


def split_csv(values: Sequence[str] | None) -> list[str]:
  """Splits repeatable or comma-separated flag values."""
  if not values:
    return []
  out: list[str] = []
  for item in values:
    out.extend(part.strip() for part in item.split(",") if part.strip())
  return out


def values_match(dimension: str, actual: str, wanted: str) -> bool:
  """Matches a violation dimension against a user filter value."""
  if dimension == "state":
    return normalize_state(actual) == normalize_state(wanted)
  if dimension == "violationType":
    return actual.upper() == wanted.strip().upper()
  if dimension in (
      "orgPolicyConstraint",
      "workloadDisplayName",
      "resourceType",
  ):
    return _canonical(actual) == _canonical(wanted)
  if dimension in FUZZY_DIMENSIONS:
    norm_actual, norm_wanted = _canonical(actual), _canonical(wanted)
    if not norm_wanted or norm_actual == norm_wanted:
      return True
    if dimension == "category" and any(
        norm_actual in group and norm_wanted in group
        for group in _CATEGORY_SYNONYM_GROUPS
    ):
      return True
    return bool(norm_actual) and (
        norm_actual.startswith(norm_wanted)
        or norm_wanted.startswith(norm_actual)
        or norm_wanted in norm_actual
    )
  if dimension == "project":
    return actual.strip().removeprefix("projects/") == (
        wanted.strip().removeprefix("projects/")
    )
  return actual.strip() == wanted.strip()


def matches_filters(
    violation: Mapping[str, Any], filters: Mapping[str, Sequence[str]]
) -> bool:
  """Returns True when `violation` satisfies all active filters."""
  for dimension, values in filters.items():
    if not values:
      continue
    effective = parse_states(values) if dimension == "state" else values
    candidates = [dimension_value(violation, dimension)]
    if dimension == "workloadDisplayName":
      wid = workload_id_of(violation)
      if wid and wid not in candidates:
        candidates.append(wid)
    matched = False
    for actual in candidates:
      if any(values_match(dimension, actual, wanted) for wanted in effective):
        matched = True
        break
    if not matched:
      return False
  return True


def filter_violations(
    violations: Iterable[Mapping[str, Any]],
    filters: Mapping[str, Sequence[str]],
) -> list[dict[str, Any]]:
  """Filters violations locally according to `filters`."""
  return [dict(v) for v in violations if matches_filters(v, filters)]


def _enrich_from_workloads(
    violation: dict[str, Any], workloads: Mapping[str, Mapping[str, str]]
) -> dict[str, Any]:
  """Fills missing `workloadDisplayName`/`complianceRegime` from workloads."""
  workload_id = workload_id_of(violation)
  meta = workloads.get(workload_id)
  if not meta:
    return violation
  enriched = dict(violation)
  if not enriched.get("workloadDisplayName") and meta.get("displayName"):
    enriched["workloadDisplayName"] = meta["displayName"]
  if not enriched.get("complianceRegime") and meta.get("complianceRegime"):
    enriched["complianceRegime"] = meta["complianceRegime"]
  return enriched


def _read_text(path: str) -> str:
  """Reads UTF-8 text from a file path or stdin (`-`)."""
  if path == "-":
    return sys.stdin.read()
  with open(path, encoding="utf-8") as f:
    return f.read()


def load_bundle(
    files: Sequence[str] = (),
    aw_files: Sequence[str] = (),
    db_files: Sequence[str] = (),
) -> dict[str, Any]:
  """Loads and merges violation inputs into a normalized bundle.

  Accepts `fetch_violations.py list` JSON bundles, raw `gcloud` JSON arrays,
  REST `{"violations": [...]}` pages, or tool-runner envelopes.

  Args:
    files: Positional files (auto-detected view or bundle). Defaults to stdin
      when all three file sequences are empty.
    aw_files: Raw list files explicitly tagged as Assured Workloads view.
    db_files: Raw list files explicitly tagged as Data Boundary view.

  Returns:
    Normalized dict with `scope`, `views`, `regionalErrors`, `limitReached`,
    and `dataBoundary` status.

  Raises:
    ValueError: If an input holds no JSON, an API error, or bad structure.
    OSError: If a file cannot be opened.
  """
  tagged: list[tuple[str, str | None]] = []
  tagged.extend((p, VIEW_ASSURED_WORKLOADS) for p in aw_files)
  tagged.extend((p, VIEW_DATA_BOUNDARY) for p in db_files)
  tagged.extend((p, None) for p in files)
  if not tagged:
    tagged = [("-", None)]

  scope: dict[str, Any] = {}
  views_by_enum: dict[str, dict[str, dict[str, Any]]] = {}
  regional_errors: dict[str, dict[str, str]] = {}
  limit_reached: dict[str, list[str]] = {}
  workloads: dict[str, dict[str, str]] = {}
  data_boundary_status: str | None = None

  for path, forced_view in tagged:
    text = _read_text(path)
    if not text.strip():
      continue
    source = "stdin" if path == "-" else path
    try:
      parsed = parse_json(text)
    except ValueError as e:
      raise ValueError(f"{e} ({source})") from e

    if isinstance(parsed, dict) and "error" in parsed:
      err = parsed["error"]
      msg = err.get("message", err) if isinstance(err, dict) else err
      raise ValueError(f"API error response: {msg} ({source})")

    # Case 1: fetch_violations.py list bundle.
    if isinstance(parsed, dict) and isinstance(parsed.get("views"), dict):
      if isinstance(parsed.get("scope"), dict):
        scope.update(parsed["scope"])
      if isinstance(parsed.get("workloads"), dict):
        for wid, meta in parsed["workloads"].items():
          if isinstance(meta, dict):
            workloads[str(wid)] = {str(k): str(v) for k, v in meta.items()}
      for raw_view, view_data in parsed["views"].items():
        view_enum = VIEW_FLAG_TO_ENUM.get(raw_view)
        if not view_enum or not isinstance(view_data, dict):
          continue
        bucket = views_by_enum.setdefault(view_enum, {})
        for item in view_data.get("violations", []):
          if isinstance(item, dict):
            _add_violation(bucket, item, view_enum)
        errs = view_data.get("regionalErrors")
        if isinstance(errs, dict) and errs:
          regional_errors.setdefault(view_enum, {}).update(errs)
        reached = view_data.get("limitReached")
        if isinstance(reached, list) and reached:
          existing = limit_reached.setdefault(view_enum, [])
          for loc in reached:
            if loc not in existing:
              existing.append(str(loc))
        if view_enum == VIEW_DATA_BOUNDARY and view_data.get("dataBoundary"):
          data_boundary_status = str(view_data["dataBoundary"])
      continue

    # Case 2: raw gcloud array or REST {"violations": [...]} page.
    items = parsed.get("violations", []) if isinstance(parsed, dict) else parsed
    if not isinstance(items, list) or not all(
        isinstance(item, dict) for item in items
    ):
      raise ValueError(f"expected a list of violation objects ({source})")
    if forced_view:
      views_by_enum.setdefault(forced_view, {})
    for item in items:
      target_view = forced_view or infer_view(item)
      bucket = views_by_enum.setdefault(target_view, {})
      _add_violation(bucket, item, target_view)

  enriched_views: dict[str, list[dict[str, Any]]] = {}
  for view_enum, bucket in views_by_enum.items():
    enriched_views[view_enum] = [
        _enrich_from_workloads(v, workloads) for v in bucket.values()
    ]
  return {
      "scope": scope,
      "views": enriched_views,
      "workloads": workloads,
      "regionalErrors": regional_errors,
      "limitReached": limit_reached,
      "dataBoundary": data_boundary_status,
  }


def _add_violation(
    bucket: dict[str, dict[str, Any]],
    item: Mapping[str, Any],
    view_enum: str,
) -> None:
  """Adds a normalized violation to `bucket`, deduplicating by name."""
  record = dict(item)
  record["name"] = normalize_name(str(record.get("name") or ""))
  record["_view"] = view_enum
  key = record["name"] or short_violation_id(record)
  bucket[key] = record


def brief(violation: Mapping[str, Any]) -> dict[str, Any]:
  """Returns a concise summary dict for `mostRecent10` and related lists."""
  vtype = violation_type(violation)
  out: dict[str, Any] = {
      "violationId": short_violation_id(violation),
      "name": str(violation.get("name") or ""),
      "violationType": vtype,
      "state": normalize_state(violation.get("state")),
      "severity": normalize_severity(violation.get("severity")),
      "category": str(violation.get("category") or ""),
      "orgPolicyConstraint": org_policy_constraint(violation),
      "complianceType": compliance_type(violation),
      "workloadDisplayName": workload_display_name(violation),
      "beginTime": str(violation.get("beginTime") or ""),
      "updateTime": str(violation.get("updateTime") or ""),
  }
  if vtype == "RESOURCE":
    out["resourceName"] = str(violation.get("resourceName") or "")
    out["resourceType"] = str(violation.get("resourceType") or "")
    out["project"] = project_of(violation)
    if violation.get("associatedOrgPolicyViolationId"):
      out["associatedOrgPolicyViolationId"] = str(
          violation["associatedOrgPolicyViolationId"]
      )
  else:
    out["nonCompliantOrgPolicy"] = str(
        violation.get("nonCompliantOrgPolicy") or ""
    )
    out["childResourceViolationCount"] = violation.get(
        "childResourceViolationCount", 0
    )
  return out


def top_quick_filters(
    violations: Sequence[Mapping[str, Any]],
    view: str,
    limit: int = TOP_QUICK_FILTERS_LIMIT,
) -> dict[str, list[dict[str, Any]]]:
  """Computes top-N values with counts for each quick-filter dimension."""
  dimensions = (
      DB_QUICK_FILTER_DIMENSIONS
      if view == VIEW_DATA_BOUNDARY
      else AW_QUICK_FILTER_DIMENSIONS
  )
  out: dict[str, list[dict[str, Any]]] = {}
  for dimension in dimensions:
    counter: collections.Counter[str] = collections.Counter()
    for violation in violations:
      value = dimension_value(violation, dimension)
      if value:
        counter[value] += 1
    out[dimension] = [
        {"value": value, "count": count}
        for value, count in counter.most_common(limit)
    ]
  return out


def most_recent(
    violations: Sequence[Mapping[str, Any]], limit: int = MOST_RECENT_LIMIT
) -> list[dict[str, Any]]:
  """Returns up to `limit` newest violations ordered descending by time."""
  ordered = sorted(
      violations,
      key=lambda v: str(v.get("beginTime") or v.get("updateTime") or ""),
      reverse=True,
  )
  return [brief(v) for v in ordered[:limit]]


def build_scorecard(
    view: str, vtype: str, violations: Sequence[Mapping[str, Any]]
) -> dict[str, Any]:
  """Builds one scorecard entry for a monitoring view and violation type."""
  subset = [v for v in violations if violation_type(v) == vtype]
  by_state = {state: 0 for state in STATE_ORDER}
  by_severity = {sev: 0 for sev in SEVERITY_ORDER}
  for violation in subset:
    state = normalize_state(violation.get("state"))
    by_state[state] += 1
    if state in ("UNRESOLVED", "EXCEPTION"):
      by_severity[normalize_severity(violation.get("severity"))] += 1
  label = "Org Policy" if vtype == "ORG_POLICY" else "Resource"
  return {
      "title": f"{VIEW_LABELS[view]} — {label} Violations",
      "view": view,
      "violationType": vtype,
      "total": len(subset),
      "byState": by_state,
      "active": by_state["UNRESOLVED"] + by_state["EXCEPTION"],
      "bySeverity": by_severity,
      "quickFiltersTop5": top_quick_filters(subset, view),
      "mostRecent10": most_recent(subset),
  }


def build_report(
    bundle: Mapping[str, Any],
    filters: Mapping[str, Sequence[str]],
    selected_views: Sequence[str] | None = None,
) -> dict[str, Any]:
  """Builds the JSON scorecard report for only the queried views."""
  views_map: Mapping[str, list[dict[str, Any]]] = bundle["views"]
  if selected_views:
    active_views = [v for v in VIEWS if v in selected_views and v in views_map]
  else:
    active_views = [v for v in VIEWS if v in views_map]

  scorecards: list[dict[str, Any]] = []
  for view in active_views:
    filtered = filter_violations(views_map[view], filters)
    for vtype in VIOLATION_TYPES:
      scorecards.append(build_scorecard(view, vtype, filtered))

  scope = dict(bundle.get("scope") or {})
  workload = str(scope.get("workload") or "-")
  if workload != "-" and VIEW_DATA_BOUNDARY in active_views:
    scope["dataBoundaryScope"] = (
        "Data Boundary scorecards cover the whole organization: that view is"
        " not scoped to a workload, so --workload only narrows the Assured"
        " Workloads scorecards."
    )

  regional_errors = {
      v: errs
      for v, errs in (bundle.get("regionalErrors") or {}).items()
      if v in active_views and errs
  }
  limit_reached = {
      v: locs
      for v, locs in (bundle.get("limitReached") or {}).items()
      if v in active_views and locs
  }
  report: dict[str, Any] = {
      "mode": "scorecards",
      "scope": scope,
      "queriedViews": active_views,
      "appliedFilters": {k: list(v) for k, v in filters.items() if v},
      "totals": {
          "all": sum(card["total"] for card in scorecards),
          "active": sum(card["active"] for card in scorecards),
      },
      "scorecards": scorecards,
      "regionalErrors": regional_errors,
      "limitReached": limit_reached,
      "readOnly": True,
  }
  if bundle.get("dataBoundary") == "unavailable" and (
      VIEW_DATA_BOUNDARY in active_views
  ):
    report["dataBoundary"] = "unavailable"
  if limit_reached:
    report["partial"] = (
        "Some regions reached --limit; totals and scorecards are lower bounds"
        " for those regions/views."
    )
  return report


def build_related(
    violation_id: str,
    bundle: Mapping[str, Any],
    described: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
  """Builds a single-violation diagnostic payload with related violations."""
  all_violations: list[dict[str, Any]] = []
  for rows in bundle["views"].values():
    all_violations.extend(rows)

  target: dict[str, Any] | None = None
  if described:
    if isinstance(described.get("violation"), dict):
      target = dict(described["violation"])
      if isinstance(described.get("found"), dict):
        found_view = described["found"].get("view")
        if found_view in VIEW_FLAG_TO_ENUM:
          target["_view"] = VIEW_FLAG_TO_ENUM[found_view]
    elif described.get("name"):
      target = dict(described)

  if target is None:
    target = next(
        (v for v in all_violations if short_violation_id(v) == violation_id),
        None,
    )
  if target is None:
    not_found: dict[str, Any] = {
        "mode": "related",
        "found": False,
        "violationId": violation_id,
        "unchecked": (described or {}).get("unchecked", []),
        "readOnly": True,
    }
    if described and described.get("dataBoundary"):
      not_found["dataBoundary"] = described["dataBoundary"]
    return not_found

  target["name"] = normalize_name(str(target.get("name") or ""))
  listed_match = next(
      (v for v in all_violations if short_violation_id(v) == violation_id),
      None,
  )
  if listed_match:
    for key in ("workloadDisplayName", "complianceRegime"):
      if not target.get(key) and listed_match.get(key):
        target[key] = listed_match[key]
  target = _enrich_from_workloads(target, bundle.get("workloads") or {})
  matched_view = infer_view(target)
  vtype = violation_type(target)
  related: dict[str, Any] = {}

  if vtype == "ORG_POLICY":
    children = [
        brief(v)
        for v in all_violations
        if violation_type(v) == "RESOURCE"
        and str(v.get("associatedOrgPolicyViolationId") or "") == violation_id
    ]
    related["childResourceViolationCount"] = target.get(
        "childResourceViolationCount", len(children)
    )
    related["childResourceViolations"] = children
  else:
    parent_id = str(target.get("associatedOrgPolicyViolationId") or "")
    parent = None
    if parent_id:
      parent = next(
          (v for v in all_violations if short_violation_id(v) == parent_id),
          None,
      )
    related["parentOrgPolicyViolationId"] = parent_id or None
    related["parentOrgPolicyViolation"] = brief(parent) if parent else None
    resource_name = str(target.get("resourceName") or "")
    siblings = [
        brief(v)
        for v in all_violations
        if resource_name
        and violation_type(v) == "RESOURCE"
        and str(v.get("resourceName") or "") == resource_name
        and short_violation_id(v) != violation_id
    ]
    related["otherViolationsOnSameResource"] = siblings

  detail = {k: v for k, v in target.items() if not k.startswith("_")}
  detail["violationId"] = short_violation_id(target)
  detail["violationType"] = vtype
  detail["state"] = normalize_state(target.get("state"))
  detail["severity"] = normalize_severity(target.get("severity"))
  detail["orgPolicyConstraint"] = org_policy_constraint(target)
  detail["complianceType"] = compliance_type(target)
  detail["workloadDisplayName"] = workload_display_name(target)
  detail["project"] = project_of(target)

  return {
      "mode": "related",
      "found": True,
      "matchedView": matched_view,
      "matchedLocation": location_of(target),
      "violation": detail,
      "relatedViolations": related,
      "readOnly": True,
  }


def clamp_payload(
    payload: Mapping[str, Any], max_bytes: int = MAX_OUTPUT_BYTES
) -> str:
  """Serializes `payload` to valid JSON strictly under `max_bytes` UTF-8."""
  text = json.dumps(payload, indent=2)
  if len(text.encode("utf-8")) <= max_bytes:
    return text

  shrunk = copy.deepcopy(dict(payload))
  for keep in (5, 3, 1, 0):
    for card in shrunk.get("scorecards", []):
      card["mostRecent10"] = card.get("mostRecent10", [])[:keep]
    related = shrunk.get("relatedViolations")
    if isinstance(related, dict):
      for key in ("childResourceViolations", "otherViolationsOnSameResource"):
        if key in related and isinstance(related[key], list):
          related[key] = related[key][: max(keep * 2, keep)]
    shrunk["truncated"] = True
    text = json.dumps(shrunk, indent=2)
    if len(text.encode("utf-8")) <= max_bytes:
      return text

  summary = {
      "mode": payload.get("mode"),
      "truncated": True,
      "error": {
          "kind": "OUTPUT_TOO_LARGE",
          "message": (
              f"Output exceeded {max_bytes} bytes; narrow with filters or"
              " --location."
          ),
      },
      "totals": payload.get("totals"),
      "scorecardTotals": [
          {
              "title": c.get("title"),
              "total": c.get("total"),
              "byState": c.get("byState"),
          }
          for c in payload.get("scorecards", [])
      ],
  }
  return json.dumps(summary, indent=2)


def _add_input_flags(sub: argparse.ArgumentParser) -> None:
  """Adds common JSON file input flags."""
  sub.add_argument(
      "files",
      nargs="*",
      help="JSON files from fetch_violations.py or gcloud (default: stdin).",
  )
  sub.add_argument(
      "--aw-file",
      action="append",
      default=[],
      help="Raw gcloud JSON file for Assured Workloads view (repeatable).",
  )
  sub.add_argument(
      "--db-file",
      action="append",
      default=[],
      help="Raw gcloud JSON file for Data Boundary view (repeatable).",
  )


def _parser() -> argparse.ArgumentParser:
  """Builds the command-line parser."""
  parser = argparse.ArgumentParser(
      description=__doc__.splitlines()[0],
      epilog=_EXAMPLES,
      formatter_class=argparse.RawDescriptionHelpFormatter,
  )
  subs = parser.add_subparsers(dest="subcommand", required=True)

  sc = subs.add_parser(
      "scorecards", help="Filter violations and render scorecard JSON."
  )
  _add_input_flags(sc)
  sc.add_argument(
      "--view",
      choices=("both", "assured-workloads", "data-boundary"),
      default="both",
      help="Restrict output to one view if both are in the input.",
  )
  sc.add_argument("--violation-type", choices=VIOLATION_TYPES)
  sc.add_argument(
      "--state",
      action="append",
      help="UNRESOLVED, EXCEPTION, RESOLVED, or ACTIVE (repeatable/CSV).",
  )
  sc.add_argument("--category", action="append")
  sc.add_argument("--org-policy-constraint", action="append")
  sc.add_argument("--compliance-type", action="append")
  sc.add_argument("--workload-display-name", action="append")
  sc.add_argument("--resource-type", action="append")
  sc.add_argument("--resource-name", action="append")
  sc.add_argument("--project-number", action="append")

  rel = subs.add_parser(
      "related", help="Extract one violation and its parent/child/siblings."
  )
  _add_input_flags(rel)
  rel.add_argument("--violation-id", required=True, help="Target violation ID.")
  rel.add_argument(
      "--violation-file",
      help="Optional JSON from `gcloud ... violations describe` or `find`.",
  )
  return parser


def _collect_filters(args: argparse.Namespace) -> dict[str, list[str]]:
  """Collects and validates filter flags for `scorecards`."""
  filters = {
      "violationType": [args.violation_type] if args.violation_type else [],
      "state": split_csv(args.state),
      "category": split_csv(args.category),
      "orgPolicyConstraint": split_csv(args.org_policy_constraint),
      "complianceType": split_csv(args.compliance_type),
      "workloadDisplayName": split_csv(args.workload_display_name),
      "resourceType": split_csv(args.resource_type),
      "resourceName": split_csv(args.resource_name),
      "project": split_csv(args.project_number),
  }
  parse_states(filters["state"])
  return filters


def main(argv: Sequence[str] | None = None) -> int:
  """Runs the offline violation aggregator and returns an exit code."""
  parser = _parser()
  args = parser.parse_args(argv)
  try:
    if args.subcommand == "scorecards":
      filters = _collect_filters(args)
      bundle = load_bundle(args.files, args.aw_file, args.db_file)
      selected = (
          None
          if args.view == "both"
          else (VIEW_FLAG_TO_ENUM[args.view],)
      )
      payload = build_report(bundle, filters, selected_views=selected)
    else:
      described = None
      if args.violation_file:
        parsed_desc = parse_json(_read_text(args.violation_file))
        if not isinstance(parsed_desc, dict):
          raise ValueError(
              f"expected a JSON object in {args.violation_file}"
          )
        if "error" in parsed_desc:
          err = parsed_desc["error"]
          msg = err.get("message", err) if isinstance(err, dict) else err
          raise ValueError(f"API error response: {msg} ({args.violation_file})")
        described = parsed_desc
      has_list_inputs = bool(args.files or args.aw_file or args.db_file)
      if has_list_inputs:
        bundle = load_bundle(args.files, args.aw_file, args.db_file)
      else:
        bundle = {
            "scope": {},
            "views": {},
            "regionalErrors": {},
            "limitReached": {},
        }
      payload = build_related(args.violation_id, bundle, described=described)
  except UsageError as e:
    print(f"error: {e}", file=sys.stderr)
    return 2
  except (ValueError, OSError) as e:
    print(f"error: {e}", file=sys.stderr)
    return 1

  sys.stdout.write(clamp_payload(payload) + "\n")
  return 0


if __name__ == "__main__":
  sys.exit(main())
