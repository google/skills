#!/usr/bin/env python3
"""Parallel multi-region read-only helper for Assured Workloads violations.

Uses the user's own `gcloud` CLI for Assured Workloads monitoring
(`gcloud assured workloads violations list/describe` and
`gcloud assured workloads list`) and the publicly documented Assured Workloads
v1 REST API (`view=VIOLATION_VIEW_DATA_BOUNDARY` via `curl --config -` with a
token from `gcloud auth print-access-token`) for Data Boundary monitoring,
since `gcloud` does not publicly expose a Data Boundary view flag.

Writes a single JSON bundle to stdout or `--output`. Never invokes a shell,
never mutates cloud state, and never passes bearer tokens on the command line.

Subcommands:
  list   Fan out violation reads across regions for Assured Workloads and/or
         Data Boundary views, plus workload metadata for regions with Assured
         Workloads violations.
  find   Search regions in parallel for one violation ID and stop at the first
         hit.

Exit codes:
  0  Success (for `find`, whether or not the violation was found).
  1  Required tool (`gcloud` / `curl`) could not be started or failed.
  2  Usage error (invalid flag, identifier, or token format).
  3  PERMISSION_DENIED (halted immediately; never retried).
"""

# Runs on the user's machine with plain `python3` and only the standard
# library, so it uses argparse rather than absl.
from __future__ import annotations

import argparse
from collections.abc import Callable, Sequence
import concurrent.futures
import enum
import json
import math
import os
import re
import shutil
import subprocess
import sys
import threading
from typing import Any
import urllib.parse

# Supported production regions. This is the only copy of these lists in the
# skill; everything else points here. DB_REGIONS (Data Boundary, 39) is a
# strict subset of AW_REGIONS (Assured Workloads, 45). Published list:
# https://docs.cloud.google.com/assured-workloads/docs/locations.md
DB_REGIONS: tuple[str, ...] = (
    "africa-south1",
    "asia-east1",
    "asia-east2",
    "asia-northeast1",
    "asia-northeast2",
    "asia-northeast3",
    "asia-south1",
    "asia-south2",
    "asia-southeast1",
    "asia-southeast2",
    "australia-southeast2",
    "ca",
    "europe",
    "europe-central2",
    "europe-north1",
    "europe-north2",
    "europe-southwest1",
    "europe-west1",
    "europe-west2",
    "europe-west3",
    "europe-west4",
    "europe-west6",
    "europe-west10",
    "europe-west12",
    "me-central1",
    "me-central2",
    "me-west1",
    "northamerica-northeast1",
    "northamerica-northeast2",
    "southamerica-east1",
    "southamerica-west1",
    "us",
    "us-east1",
    "us-east4",
    "us-east5",
    "us-south1",
    "us-west2",
    "us-west3",
    "us-west4",
)

AW_ONLY_REGIONS: tuple[str, ...] = (
    "australia-southeast1",
    "europe-west8",
    "europe-west9",
    "us-central1",
    "us-east7",
    "us-west1",
)

AW_REGIONS: tuple[str, ...] = tuple(sorted(DB_REGIONS + AW_ONLY_REGIONS))

ASSURED_WORKLOADS = "assured-workloads"
DATA_BOUNDARY = "data-boundary"
VIEWS: tuple[str, ...] = (ASSURED_WORKLOADS, DATA_BOUNDARY)
WORKLOAD_WILDCARD = "-"
_REST_HOST = "assuredworkloads.googleapis.com"
_REST_VIEW_DB = "VIOLATION_VIEW_DATA_BOUNDARY"

_ORG_RE = re.compile(r"^\d{1,32}$")
_LOCATION_RE = re.compile(r"^[a-z][a-z0-9-]{0,62}$")
_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_PROJECT_RE = re.compile(r"^[a-z0-9][a-z0-9:.-]{0,62}$")
_TOKEN_RE = re.compile(r"^[\x21\x23-\x5b\x5d-\x7e]+$")
_UA_RE = re.compile(r"^[\x20-\x21\x23-\x5b\x5d-\x7e]{1,256}$")

_MAX_ERROR_CHARS = 300
_MAX_WORKERS = 16
_DEFAULT_WORKERS = 8
_DEFAULT_LIMIT = 5000
_DEFAULT_PAGE_SIZE = 250
_DEFAULT_TIMEOUT_S = 180.0
_DEFAULT_MAX_WORKLOADS = 50

_EXAMPLES = """\
examples:
  WORKDIR=$(mktemp -d)
  python3 scripts/fetch_violations.py list --organization=123456789 \\
      --output="$WORKDIR/violations.json"
  python3 scripts/fetch_violations.py list --organization=123456789 \\
      --location=us-central1,europe-west3 --view=both
  python3 scripts/fetch_violations.py find --organization=123456789 \\
      --violation=v-123
"""

# Runs one gcloud argv (without --format/--quiet) and returns stdout + stderr.
Call = Callable[[Sequence[str]], str]
# Performs one authenticated GET request to a Data Boundary REST URL and returns
# (http_status, parsed_json_or_none, raw_text).
HttpGet = Callable[[str], tuple[int, Any, str]]


@enum.unique
class Status(enum.Enum):
  """Outcome of one read invocation."""

  OK = "ok"
  HIT = "hit"
  NOT_FOUND = "not_found"
  PERMISSION_DENIED = "permission_denied"
  ERROR = "error"


class PermissionDeniedError(Exception):
  """A read returned PERMISSION_DENIED (HTTP 403)."""

  def __init__(self, view: str, location: str, message: str):
    """Initializes the error with the view, region, and error message."""
    super().__init__(message)
    self.view = view
    self.location = location
    self.message = message


def build_argv(
    command: Sequence[str], billing_project: str | None = None
) -> list[str]:
  """Returns a read-only `gcloud` argv with JSON output and no prompts."""
  argv = list(command)
  if billing_project:
    argv.append(f"--billing-project={billing_project}")
  argv.extend(["--format=json", "--quiet"])
  return argv


def subprocess_call(
    timeout: float, billing_project: str | None = None
) -> Call:
  """Returns a Call that invokes `gcloud` directly without a shell."""

  def call(command: Sequence[str]) -> str:
    argv = build_argv(command, billing_project=billing_project)
    try:
      completed = subprocess.run(
          argv, capture_output=True, text=True, timeout=timeout, check=False
      )
    except subprocess.TimeoutExpired:
      return f"ERROR: no answer after {int(timeout)} seconds"
    except OSError as e:
      return f"ERROR: could not start {argv[0]}: {e}"
    return f"{completed.stdout}\n{completed.stderr}"

  return call


def _curl_config(
    token: str,
    billing_project: str | None = None,
    user_agent: str | None = None,
) -> str:
  """Builds a `curl --config -` stdin payload so secrets never appear in argv."""
  if not _TOKEN_RE.match(token):
    raise ValueError("access token contains disallowed characters")
  lines = [f'header = "Authorization: Bearer {token}"']
  if billing_project:
    if not _PROJECT_RE.match(billing_project):
      raise ValueError(f"invalid --billing-project: {billing_project!r}")
    lines.append(f'header = "x-goog-user-project: {billing_project}"')
  if user_agent and _UA_RE.match(user_agent):
    lines.append(f'header = "User-Agent: {user_agent}"')
  return "\n".join(lines) + "\n"


def get_access_token(timeout: float) -> str:
  """Obtains an OAuth bearer token from `gcloud auth print-access-token`."""
  try:
    completed = subprocess.run(
        ["gcloud", "auth", "print-access-token", "--quiet"],
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
  except subprocess.TimeoutExpired as e:
    raise RuntimeError(
        "timed out running gcloud auth print-access-token"
    ) from e
  except OSError as e:
    raise RuntimeError(f"could not start gcloud: {e}") from e
  token = completed.stdout.strip()
  if completed.returncode != 0 or not token:
    detail = _error_line(completed.stderr or completed.stdout)
    raise RuntimeError(f"gcloud auth print-access-token failed: {detail}")
  if not _TOKEN_RE.match(token):
    raise ValueError("gcloud returned an access token with invalid characters")
  return token


def _default_billing_project(timeout: float) -> str | None:
  """Returns the active `gcloud` core/project if configured, else None."""
  try:
    completed = subprocess.run(
        ["gcloud", "config", "get-value", "core/project", "--quiet"],
        capture_output=True,
        text=True,
        timeout=min(timeout, 30.0),
        check=False,
    )
  except (subprocess.TimeoutExpired, OSError):
    return None
  value = completed.stdout.strip()
  if completed.returncode == 0 and value and _PROJECT_RE.match(value):
    return value
  return None


def curl_http_get(
    token: str,
    timeout: float,
    billing_project: str | None = None,
) -> HttpGet:
  """Returns an HttpGet backed by `curl --config -` (no shell, token on stdin)."""
  user_agent = os.environ.get(
      "CLOUDSDK_METRICS_REQUEST_ATTRIBUTION", ""
  ).strip()
  config_text = _curl_config(
      token, billing_project=billing_project, user_agent=user_agent or None
  )

  def fetch(url: str) -> tuple[int, Any, str]:
    argv = [
        "curl",
        "-sS",
        "--max-time",
        str(max(1, int(timeout))),
        "--write-out",
        "\n%{http_code}",
        "--config",
        "-",
        url,
    ]
    try:
      completed = subprocess.run(
          argv,
          input=config_text,
          capture_output=True,
          text=True,
          timeout=timeout + 5.0,
          check=False,
      )
    except subprocess.TimeoutExpired:
      return 0, None, f"ERROR: no answer after {int(timeout)} seconds"
    except OSError as e:
      return 0, None, f"ERROR: could not start curl: {e}"
    stdout = completed.stdout
    body_text, _, status_str = stdout.rstrip("\r\n").rpartition("\n")
    try:
      http_code = int(status_str.strip())
    except ValueError:
      return 0, None, _error_line(completed.stderr or stdout)
    parsed = _first_json(body_text)
    return http_code, parsed, body_text or completed.stderr

  return fetch


def _first_json(text: str) -> Any:
  """Returns the first JSON value starting a line in `text`, or None."""
  decoder = json.JSONDecoder()
  line_starts = [0] + [match.end() for match in re.finditer(r"\n", text)]
  for start in line_starts:
    rest = text[start:].lstrip(" \t")
    if rest[:1] in ("[", "{"):
      try:
        return decoder.raw_decode(rest)[0]
      except ValueError:
        continue
  return None


_QUOTA_ERROR_MARKERS: tuple[str, ...] = (
    "SERVICE_DISABLED",
    "USER_PROJECT_DENIED",
    "quota project",
)


def _error_line(message: str) -> str:
  """Returns the first ERROR line (or first non-empty line), truncated."""
  lines = [line.strip() for line in message.splitlines() if line.strip()]
  picked = next(
      (line for line in lines if "ERROR" in line), lines[0] if lines else ""
  )
  return picked[:_MAX_ERROR_CHARS] or "no output"


def _permission_denied_message(text: str) -> str:
  """Returns the 403 summary line while preserving multi-line quota reasons."""
  summary = _error_line(text)
  for marker in _QUOTA_ERROR_MARKERS:
    if marker in text and marker not in summary:
      return f"{summary} ({marker})"
  return summary


def classify(text: str, violation_id: str | None = None) -> tuple[Status, Any]:
  """Classifies one `gcloud` response into a `(Status, payload_or_error)`."""
  body = _first_json(text)
  if violation_id is not None:
    if isinstance(body, dict) and str(body.get("name", "")).endswith(
        f"/violations/{violation_id}"
    ):
      return Status.HIT, body
  elif isinstance(body, list):
    return Status.OK, body
  elif isinstance(body, dict) and isinstance(body.get("violations"), list):
    return Status.OK, body["violations"]
  if any(
      marker in text
      for marker in (
          "PERMISSION_DENIED",
          "SERVICE_DISABLED",
          "USER_PROJECT_DENIED",
          "HTTPError 403",
          "HTTP 403",
          '"code": 403',
      )
  ):
    return Status.PERMISSION_DENIED, _permission_denied_message(text)
  if "NOT_FOUND" in text:
    return Status.NOT_FOUND, _error_line(text)
  return Status.ERROR, _error_line(text)


def classify_http(
    http_code: int,
    body: Any,
    raw_text: str,
    violation_id: str | None = None,
) -> tuple[Status, Any]:
  """Classifies one Data Boundary REST response into `(Status, value)`."""
  if http_code == 200:
    if violation_id is not None:
      if isinstance(body, dict) and str(body.get("name", "")).endswith(
          f"/violations/{violation_id}"
      ):
        return Status.HIT, body
      return Status.ERROR, _error_line(raw_text)
    if isinstance(body, dict):
      return Status.OK, body
    if isinstance(body, list):
      return Status.OK, {"violations": body}
    return Status.OK, {"violations": []}

  err_msg = raw_text
  if isinstance(body, dict) and isinstance(body.get("error"), dict):
    err = body["error"]
    err_msg = str(err.get("message") or raw_text)
    for detail in err.get("details", ()):
      if isinstance(detail, dict) and detail.get("reason"):
        reason = str(detail["reason"])
        if reason not in err_msg:
          err_msg = f"{err_msg} ({reason})"

  if http_code == 403 or any(
      marker in err_msg
      for marker in ("PERMISSION_DENIED", *_QUOTA_ERROR_MARKERS)
  ):
    return Status.PERMISSION_DENIED, _permission_denied_message(err_msg)
  if http_code == 404 or "NOT_FOUND" in err_msg:
    return Status.NOT_FOUND, _error_line(err_msg)
  prefix = f"HTTP {http_code}: " if http_code else ""
  return Status.ERROR, f"{prefix}{_error_line(err_msg)}"[:_MAX_ERROR_CHARS]


def normalize_name(name: str) -> str:
  """Restores the `workloads/-/` segment omitted in Data Boundary list names."""
  if "/violations/" in name and "/workloads/" not in name:
    return name.replace("/violations/", "/workloads/-/violations/", 1)
  return name


def _aw_list_cmd(
    org: str,
    location: str,
    workload: str,
    limit: int,
    page_size: int,
) -> list[str]:
  """Builds the public `gcloud assured workloads violations list` command."""
  return [
      "gcloud",
      "assured",
      "workloads",
      "violations",
      "list",
      f"--organization={org}",
      f"--location={location}",
      f"--workload={workload}",
      f"--limit={limit}",
      f"--page-size={page_size}",
  ]


def _aw_describe_cmd(
    org: str, location: str, workload: str, violation_id: str
) -> list[str]:
  """Builds the public `gcloud assured workloads violations describe` command."""
  name = (
      f"organizations/{org}/locations/{location}/workloads/"
      f"{workload}/violations/{violation_id}"
  )
  return ["gcloud", "assured", "workloads", "violations", "describe", name]


def _workloads_list_cmd(org: str, location: str) -> list[str]:
  """Builds the public `gcloud assured workloads list` command."""
  return [
      "gcloud",
      "assured",
      "workloads",
      "list",
      f"--organization={org}",
      f"--location={location}",
  ]


def db_list_url(
    org: str, location: str, page_size: int, page_token: str = ""
) -> str:
  """Builds the public v1 REST URL for Data Boundary `violations.list`."""
  params: dict[str, Any] = {
      "view": _REST_VIEW_DB,
      "pageSize": page_size,
  }
  if page_token:
    params["pageToken"] = page_token
  query = urllib.parse.urlencode(params)
  return (
      f"https://{location}-{_REST_HOST}/v1/organizations/{org}/"
      f"locations/{location}/workloads/-/violations?{query}"
  )


def db_get_url(org: str, location: str, violation_id: str) -> str:
  """Builds the public v1 REST URL for Data Boundary `violations.get`."""
  query = urllib.parse.urlencode({"view": _REST_VIEW_DB})
  return (
      f"https://{location}-{_REST_HOST}/v1/organizations/{org}/"
      f"locations/{location}/workloads/-/violations/{violation_id}?{query}"
  )


def _list_db_region(
    org: str,
    location: str,
    http_get: HttpGet,
    limit: int,
    page_size: int,
) -> tuple[Status, Any, bool]:
  """Paginates Data Boundary `violations.list` for one region up to `limit`."""
  rows: list[dict[str, Any]] = []
  page_token = ""
  reached = False
  while True:
    remaining = max(1, limit - len(rows))
    url = db_list_url(
        org, location, min(page_size, remaining), page_token=page_token
    )
    http_code, body, raw = http_get(url)
    status, value = classify_http(http_code, body, raw)
    if status != Status.OK:
      return status, value, reached
    page_items = value.get("violations", []) if isinstance(value, dict) else []
    if isinstance(page_items, list):
      rows.extend(item for item in page_items if isinstance(item, dict))
    next_token = str(value.get("nextPageToken") or "")
    if len(rows) >= limit:
      rows = rows[:limit]
      reached = bool(next_token) or len(rows) >= limit
      break
    if not next_token:
      break
    page_token = next_token
  return Status.OK, rows, reached


def _regions_for_view(view: str, locations: Sequence[str] | None) -> list[str]:
  """Returns the regions to query for `view`."""
  if locations:
    return list(locations)
  return list(DB_REGIONS if view == DATA_BOUNDARY else AW_REGIONS)


def _fetch_workloads_metadata(
    org: str, locations: Sequence[str], call: Call, workers: int
) -> dict[str, dict[str, str]]:
  """Fetches public workload display names and regimes for active regions."""
  if not locations:
    return {}
  workloads: dict[str, dict[str, str]] = {}
  with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
    future_map = {
        pool.submit(call, _workloads_list_cmd(org, loc)): loc
        for loc in locations
    }
    for future in concurrent.futures.as_completed(future_map):
      status, value = classify(future.result())
      if status != Status.OK:
        continue
      for item in value:
        if not isinstance(item, dict) or not item.get("name"):
          continue
        workload_id = str(item["name"]).rsplit("/", 1)[-1]
        entry: dict[str, str] = {}
        if item.get("displayName"):
          entry["displayName"] = str(item["displayName"])
        if item.get("complianceRegime"):
          entry["complianceRegime"] = str(item["complianceRegime"])
        if entry:
          workloads[workload_id] = entry
  return workloads


def list_violations(
    org: str,
    call: Call,
    http_get: HttpGet | None = None,
    workload: str = WORKLOAD_WILDCARD,
    locations: Sequence[str] | None = None,
    views: Sequence[str] = VIEWS,
    limit: int = _DEFAULT_LIMIT,
    page_size: int = _DEFAULT_PAGE_SIZE,
    workers: int = _DEFAULT_WORKERS,
) -> dict[str, Any]:
  """Fans out violation reads across views and regions."""
  locations_queried: dict[str, list[str]] = {}
  views_output: dict[str, dict[str, Any]] = {}
  aw_active_locations: set[str] = set()

  for view in views:
    regions = _regions_for_view(view, locations)
    locations_queried[view] = regions
    stop = threading.Event()
    deduped: dict[str, dict[str, Any]] = {}
    regional_errors: dict[str, str] = {}
    limit_reached: list[str] = []

    def run_region(
        loc: str,
        *,
        active_view: str = view,
        stop_event: threading.Event = stop,
    ) -> tuple[Status, Any, bool] | None:
      if stop_event.is_set():
        return None
      if active_view == DATA_BOUNDARY:
        if http_get is None:
          return (
              Status.ERROR,
              "REST client unavailable for Data Boundary",
              False,
          )
        outcome = _list_db_region(org, loc, http_get, limit, page_size)
      else:
        status, value = classify(
            call(_aw_list_cmd(org, loc, workload, limit, page_size))
        )
        reached = status == Status.OK and len(value) >= limit
        outcome = (status, value, reached)
      if outcome[0] == Status.PERMISSION_DENIED:
        stop_event.set()
      return outcome

    pool = concurrent.futures.ThreadPoolExecutor(max_workers=workers)
    try:
      future_map = {pool.submit(run_region, loc): loc for loc in regions}
      for future in concurrent.futures.as_completed(future_map):
        if future.cancelled():
          continue
        answer = future.result()
        if answer is None:
          continue
        status, value, reached = answer
        loc = future_map[future]
        if status == Status.PERMISSION_DENIED:
          raise PermissionDeniedError(view, loc, str(value))
        if status == Status.OK:
          if reached:
            limit_reached.append(loc)
          if value and view == ASSURED_WORKLOADS:
            aw_active_locations.add(loc)
          for item in value:
            if not isinstance(item, dict):
              continue
            record = dict(item)
            name = normalize_name(str(record.get("name") or ""))
            if name:
              record["name"] = name
              deduped[name] = record
        elif status == Status.ERROR:
          regional_errors[loc] = str(value)
    finally:
      pool.shutdown(wait=False, cancel_futures=True)

    views_output[view] = {
        "violations": list(deduped.values()),
        "regionalErrors": dict(sorted(regional_errors.items())),
        "limitReached": sorted(limit_reached),
    }

  workloads = _fetch_workloads_metadata(
      org, sorted(aw_active_locations), call, workers
  )
  return {
      "scope": {
          "organization": org,
          "workload": workload,
          "locationsQueried": locations_queried,
      },
      "views": views_output,
      "workloads": workloads,
  }


def _search_reads(
    reads: Sequence[tuple[dict[str, str], Callable[[], tuple[Status, Any]]]],
    workers: int,
    result: dict[str, Any],
) -> None:
  """Runs violation lookup reads in parallel, stopping on first hit or 403."""
  stop = threading.Event()

  def run_one(
      read_fn: Callable[[], tuple[Status, Any]],
  ) -> tuple[Status, Any] | None:
    if stop.is_set():
      return None
    outcome = read_fn()
    if outcome[0] in (Status.HIT, Status.PERMISSION_DENIED):
      stop.set()
    return outcome

  pool = concurrent.futures.ThreadPoolExecutor(max_workers=workers)
  try:
    future_map = {pool.submit(run_one, fn): where for where, fn in reads}
    for future in concurrent.futures.as_completed(future_map):
      if future.cancelled():
        continue
      answer = future.result()
      if answer is None:
        continue
      status, value = answer
      where = future_map[future]
      if status == Status.PERMISSION_DENIED:
        raise PermissionDeniedError(
            where["view"], where["location"], str(value)
        )
      if status == Status.HIT:
        result["found"] = dict(where, name=value["name"])
        result["violation"] = value
        break
      if status == Status.NOT_FOUND:
        result["notFound"].append(where)
      elif status == Status.ERROR:
        result["unchecked"].append(dict(where, error=value))
  finally:
    pool.shutdown(wait=False, cancel_futures=True)


def find_violation(
    org: str,
    violation_id: str,
    call: Call,
    http_get: HttpGet | None = None,
    workload: str = WORKLOAD_WILDCARD,
    locations: Sequence[str] | None = None,
    views: Sequence[str] = VIEWS,
    workers: int = _DEFAULT_WORKERS,
    max_workloads: int = _DEFAULT_MAX_WORKLOADS,
) -> dict[str, Any]:
  """Finds one violation across regions and views, stopping at the first hit."""
  result: dict[str, Any] = {
      "found": None,
      "violation": None,
      "notFound": [],
      "unchecked": [],
  }

  # When no workload is specified, check Data Boundary first (it needs no
  # workloads.list pre-pass). When a workload ID is given, check Assured
  # Workloads first.
  view_order = (
      tuple(v for v in (DATA_BOUNDARY, ASSURED_WORKLOADS) if v in views)
      if workload == WORKLOAD_WILDCARD
      else tuple(v for v in (ASSURED_WORKLOADS, DATA_BOUNDARY) if v in views)
  )

  for view in view_order:
    if view == DATA_BOUNDARY:
      if http_get is None:
        continue
      db_regions = _regions_for_view(DATA_BOUNDARY, locations)

      def _make_db_reader(loc: str) -> Callable[[], tuple[Status, Any]]:
        url = db_get_url(org, loc, violation_id)
        return lambda: classify_http(*http_get(url), violation_id=violation_id)

      db_reads = [
          (
              {
                  "view": DATA_BOUNDARY,
                  "location": loc,
                  "workload": WORKLOAD_WILDCARD,
              },
              _make_db_reader(loc),
          )
          for loc in db_regions
      ]
      _search_reads(db_reads, workers, result)
      if result["found"]:
        return _sorted_find_result(result)
      continue

    aw_regions = _regions_for_view(ASSURED_WORKLOADS, locations)
    pairs: list[tuple[str, str]] = []
    if workload != WORKLOAD_WILDCARD:
      pairs = [(loc, workload) for loc in aw_regions]
    else:
      stop = threading.Event()

      def list_region_workloads(
          loc: str, *, stop_event: threading.Event = stop
      ) -> tuple[Status, Any] | None:
        if stop_event.is_set():
          return None
        outcome = classify(call(_workloads_list_cmd(org, loc)))
        if outcome[0] == Status.PERMISSION_DENIED:
          stop_event.set()
        return outcome

      pool = concurrent.futures.ThreadPoolExecutor(max_workers=workers)
      try:
        future_map = {
            pool.submit(list_region_workloads, loc): loc for loc in aw_regions
        }
        for future in concurrent.futures.as_completed(future_map):
          if future.cancelled():
            continue
          answer = future.result()
          if answer is None:
            continue
          loc = future_map[future]
          status, value = answer
          if status == Status.PERMISSION_DENIED:
            raise PermissionDeniedError(ASSURED_WORKLOADS, loc, str(value))
          if status == Status.OK:
            for item in value:
              if isinstance(item, dict) and item.get("name"):
                pairs.append((loc, str(item["name"]).rsplit("/", 1)[-1]))
          elif status == Status.ERROR:
            result["unchecked"].append({
                "view": ASSURED_WORKLOADS,
                "location": loc,
                "workload": "*",
                "error": value,
            })
      finally:
        pool.shutdown(wait=False, cancel_futures=True)
      if len(pairs) > max_workloads:
        result["tooManyWorkloads"] = len(pairs)
        return _sorted_find_result(result)
      if not pairs:
        pairs = [(loc, WORKLOAD_WILDCARD) for loc in aw_regions]

    def _make_aw_reader(
        loc: str, wl: str
    ) -> Callable[[], tuple[Status, Any]]:
      cmd = _aw_describe_cmd(org, loc, wl, violation_id)
      return lambda: classify(call(cmd), violation_id=violation_id)

    aw_reads = [
        (
            {"view": ASSURED_WORKLOADS, "location": loc, "workload": wl},
            _make_aw_reader(loc, wl),
        )
        for loc, wl in pairs
    ]
    _search_reads(aw_reads, workers, result)
    if result["found"]:
      return _sorted_find_result(result)

  return _sorted_find_result(result)


def _sorted_find_result(result: dict[str, Any]) -> dict[str, Any]:
  """Sorts `notFound` and `unchecked` deterministically."""
  key = lambda row: (row["view"], row["location"], row["workload"])
  result["notFound"].sort(key=key)
  result["unchecked"].sort(key=key)
  return result


def permission_denied_payload(error: PermissionDeniedError) -> dict[str, Any]:
  """Builds the structured 403 diagnostic JSON payload."""
  other = (
      DATA_BOUNDARY if error.view == ASSURED_WORKLOADS else ASSURED_WORKLOADS
  )
  is_quota_error = any(
      marker in error.message for marker in _QUOTA_ERROR_MARKERS
  )
  required_roles = (
      ["roles/serviceusage.serviceUsageConsumer"]
      if is_quota_error
      else ["roles/assuredworkloads.viewer"]
  )
  return {
      "error": {
          "kind": "PERMISSION_DENIED",
          "failedView": error.view,
          "location": error.location,
          "message": error.message,
          "requiredRoles": required_roles,
          "hint": (
              "Halt: do not retry. If the error mentions SERVICE_DISABLED or a"
              " billing/quota project, pass --billing-project=<PROJECT_ID> for"
              " a project with assuredworkloads.googleapis.com enabled (with"
              " roles/serviceusage.serviceUsageConsumer). If you only have"
              f" access to the other view, re-run with --view={other}."
          ),
      }
  }


def _parse_locations(raw: str | None) -> list[str] | None:
  """Parses and validates a comma-separated `--location` argument."""
  if not raw:
    return None
  values = [part.strip() for part in raw.split(",") if part.strip()]
  if not values or any(v.lower() == "all" for v in values):
    return None
  for loc in values:
    if not _LOCATION_RE.match(loc):
      raise ValueError(f"invalid --location: {loc!r}")
  return values


def _selected_views(view_arg: str) -> tuple[str, ...]:
  """Maps the `--view` CLI flag onto view names."""
  if view_arg == ASSURED_WORKLOADS:
    return (ASSURED_WORKLOADS,)
  if view_arg == DATA_BOUNDARY:
    return (DATA_BOUNDARY,)
  return VIEWS


def _add_common_flags(sub: argparse.ArgumentParser) -> None:
  """Adds flags shared by `list` and `find`."""
  sub.add_argument(
      "--organization", required=True, help="Numeric organization ID."
  )
  sub.add_argument(
      "--workload",
      default=WORKLOAD_WILDCARD,
      help="Workload ID, or '-' for all workloads (default: '-').",
  )
  sub.add_argument(
      "--location",
      help="Region or comma-separated regions; omit to fan out across all.",
  )
  sub.add_argument(
      "--view",
      choices=("both", ASSURED_WORKLOADS, DATA_BOUNDARY),
      default="both",
      help="Monitoring view(s) to query (default: both).",
  )
  sub.add_argument(
      "--billing-project",
      help="Billing/quota project passed to gcloud / x-goog-user-project.",
  )
  sub.add_argument(
      "--workers",
      type=int,
      default=_DEFAULT_WORKERS,
      help=f"Parallel reads, 1..{_MAX_WORKERS} (default: {_DEFAULT_WORKERS}).",
  )
  sub.add_argument(
      "--timeout",
      type=float,
      default=_DEFAULT_TIMEOUT_S,
      help=f"Seconds per request (default: {int(_DEFAULT_TIMEOUT_S)}).",
  )


def _parser() -> argparse.ArgumentParser:
  """Builds the command-line parser."""
  parser = argparse.ArgumentParser(
      description=__doc__.splitlines()[0],
      epilog=_EXAMPLES,
      formatter_class=argparse.RawDescriptionHelpFormatter,
  )
  subs = parser.add_subparsers(dest="subcommand", required=True)

  list_p = subs.add_parser(
      "list", help="Fan out read-only violation list calls across regions."
  )
  _add_common_flags(list_p)
  list_p.add_argument(
      "--limit",
      type=int,
      default=_DEFAULT_LIMIT,
      help=f"Max violations per region (default: {_DEFAULT_LIMIT}).",
  )
  list_p.add_argument(
      "--page-size",
      type=int,
      default=_DEFAULT_PAGE_SIZE,
      help=f"Page size per list call (default: {_DEFAULT_PAGE_SIZE}).",
  )
  list_p.add_argument(
      "--output",
      help="Write JSON output to this file instead of stdout.",
  )

  find_p = subs.add_parser(
      "find", help="Search regions in parallel for one violation ID."
  )
  _add_common_flags(find_p)
  find_p.add_argument(
      "--violation", required=True, help="Violation ID, for example v-123."
  )
  find_p.add_argument(
      "--max-workloads",
      type=int,
      default=_DEFAULT_MAX_WORKLOADS,
      help=(
          "Stop and ask above this many workloads "
          f"(default: {_DEFAULT_MAX_WORKLOADS})."
      ),
  )
  return parser


def main(
    argv: Sequence[str] | None = None,
    call: Call | None = None,
    http_get: HttpGet | None = None,
) -> int:
  """Runs the requested read-only helper subcommand."""
  parser = _parser()
  args = parser.parse_args(argv)

  org = args.organization.removeprefix("organizations/")
  if not _ORG_RE.match(org):
    parser.error(f"--organization must be numeric: {args.organization!r}")
  if args.workload != WORKLOAD_WILDCARD and not _ID_RE.match(args.workload):
    parser.error(f"--workload is not a valid ID: {args.workload!r}")
  if args.billing_project and not _PROJECT_RE.match(args.billing_project):
    parser.error(
        f"--billing-project is not a valid project ID: {args.billing_project!r}"
    )
  if not math.isfinite(args.timeout) or args.timeout <= 0:
    parser.error(f"--timeout must be positive: {args.timeout!r}")
  try:
    locations = _parse_locations(args.location)
  except ValueError as e:
    parser.error(str(e))
  if args.subcommand == "find" and not _ID_RE.match(args.violation):
    parser.error(f"--violation is not a valid ID: {args.violation!r}")

  views = _selected_views(args.view)
  if call is None:
    if shutil.which("gcloud") is None:
      print(
          "error: gcloud not found. Install the Google Cloud CLI.",
          file=sys.stderr,
      )
      return 1
    call = subprocess_call(args.timeout, billing_project=args.billing_project)

  if http_get is None and DATA_BOUNDARY in views:
    if shutil.which("curl") is None:
      print("error: curl not found on PATH.", file=sys.stderr)
      return 1
    try:
      token = get_access_token(args.timeout)
      billing = args.billing_project or _default_billing_project(args.timeout)
      http_get = curl_http_get(token, args.timeout, billing_project=billing)
    except ValueError as e:
      print(f"error: {e}", file=sys.stderr)
      return 2
    except RuntimeError as e:
      print(f"error: {e}", file=sys.stderr)
      return 1

  workers = max(1, min(args.workers, _MAX_WORKERS))
  try:
    if args.subcommand == "list":
      payload = list_violations(
          org,
          call,
          http_get=http_get,
          workload=args.workload,
          locations=locations,
          views=views,
          limit=max(1, args.limit),
          page_size=max(1, args.page_size),
          workers=workers,
      )
    else:
      payload = find_violation(
          org,
          args.violation,
          call,
          http_get=http_get,
          workload=args.workload,
          locations=locations,
          views=views,
          workers=workers,
          max_workloads=max(1, args.max_workloads),
      )
  except PermissionDeniedError as e:
    print(json.dumps(permission_denied_payload(e), indent=2))
    print(
        f"PERMISSION_DENIED ({e.view}, {e.location}): {e.message}",
        file=sys.stderr,
    )
    return 3

  text = json.dumps(payload, indent=2) + "\n"
  if args.subcommand == "list" and args.output:
    with open(args.output, "w", encoding="utf-8") as f:
      f.write(text)
  else:
    sys.stdout.write(text)
  return 0


if __name__ == "__main__":
  sys.exit(main())
