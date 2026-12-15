#!/usr/bin/env python3
r"""Finds the region of an Assured Workloads violation when none is given.

This is `violation.find`: read the violation in every applicable region, a few
at a time, with the user's own Google Cloud CLI (`gcloud`), and stop at the
first hit. Every read runs `gcloud ... --format=json --quiet` directly, without
a shell. The script only reads, and writes nothing to disk.

Order: Google Cloud Data Boundary monitoring in every Data Boundary region
first (skipped with --workload or --view=assured-workloads), then Assured
Workloads monitoring in every Assured Workloads region. Without a workload ID,
it lists the workloads in every region first, and stops to ask if there are
more than --max-workloads.

Output is JSON on stdout:
  found             {view, location, workload, name} of the hit, or null.
  violation         The violation as read, when found.
  notFound          Reads that answered NOT_FOUND: clean misses.
  unchecked         Reads that failed any other way, with the error. The
                    violation may be in one of these regions.
  dataBoundary      "checked", "skipped", or "unavailable" (the installed
                    gcloud has no --view, so Data Boundary was not read).
  tooManyWorkloads  The workload count, when the search stopped to ask.

Exit codes:
  0  The search ran (whether or not the violation was found).
  1  gcloud could not be started.
  2  Usage error (missing flag or an ID that is not valid).
"""

# This script runs on the user's machine with a plain `python3` and only the
# standard library, so it uses argparse rather than absl.
import argparse
from collections.abc import Callable, Sequence
import concurrent.futures
import enum
import json
import math
import re
import shutil
import subprocess
import sys
import threading
from typing import Any

# The supported regions. This is the only copy of these lists in the skill;
# everything else points here. DB_REGIONS (Data Boundary monitoring) is a
# strict subset of AW_REGIONS (Assured Workloads monitoring). `us`, `europe`
# and `ca` are aggregate locations. Published list:
# https://cloud.google.com/assured-workloads/docs/locations
DB_REGIONS = tuple(
    (
        "africa-south1 asia-east1 asia-northeast1 asia-northeast2"
        " australia-southeast2 europe europe-central2 europe-north2"
        " europe-southwest1 europe-west1 europe-west2 europe-west3 europe-west4"
        " europe-west6 europe-west10 europe-west12 me-central1 me-west1"
        " northamerica-northeast2 southamerica-east1 southamerica-west1 us"
        " us-central1 us-east1 us-east4 us-east5 us-south1 us-west1 us-west2"
        " us-west3 us-west4"
    ).split()
)
AW_REGIONS = DB_REGIONS + tuple(
    (
        "asia-east2 asia-northeast3 asia-south1 asia-south2 asia-southeast1"
        " asia-southeast2 australia-southeast1 ca europe-north1 europe-west8"
        " europe-west9 me-central2 northamerica-northeast1 us-east7"
    ).split()
)

DATA_BOUNDARY = "data-boundary"
ASSURED_WORKLOADS = "assured-workloads"


@enum.unique
class Status(enum.Enum):
  """The outcome of one `gcloud` CLI read."""

  HIT = "hit"  # The describe returned the violation.
  OK = "ok"  # A list returned a JSON array.
  NOT_FOUND = "not_found"  # A clean miss.
  UNAVAILABLE = "unavailable"  # The installed gcloud has no --view.
  ERROR = "error"  # Any other failure; the violation may still be there.


_ORG_ID = re.compile(r"^\d+$")
_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")

# Longest error line kept in the output.
_MAX_ERROR_CHARS = 300
# Most reads run at the same time, whatever --workers says.
_MAX_WORKERS = 16
_DEFAULT_WORKERS = 8
_DEFAULT_MAX_WORKLOADS = 50
_DEFAULT_TIMEOUT_S = 180

_EXAMPLES = """\
examples:
  python3 scripts/find_violation.py --organization=123456789 \\
      --violation=v-123
  python3 scripts/find_violation.py --organization=123456789 \\
      --violation=v-123 --workload=my-workload-id
  python3 scripts/find_violation.py --organization=123456789 \\
      --violation=v-123 --view=assured-workloads
"""

# One read: takes a `gcloud` CLI argv (without --format and --quiet) and
# returns everything the `gcloud` CLI printed, stdout then stderr.
Call = Callable[[Sequence[str]], str]


def build_argv(command: Sequence[str]) -> list[str]:
  """Returns the full argv for one read: JSON output, never a prompt.

  Args:
    command: The `gcloud` CLI argv, without --format and --quiet.

  Returns:
    The argv with `--format=json --quiet` added.
  """
  return list(command) + ["--format=json", "--quiet"]


def subprocess_call(timeout: float) -> Call:
  """Returns a Call that runs gcloud with subprocess, without a shell.

  Args:
    timeout: Seconds to wait for one command before giving up on it.

  Returns:
    A Call that returns stdout then stderr, or an `ERROR:` line if the command
    timed out or could not start.
  """

  def call(command: Sequence[str]) -> str:
    argv = build_argv(command)
    try:
      done = subprocess.run(
          argv, capture_output=True, text=True, timeout=timeout, check=False
      )
    except subprocess.TimeoutExpired:
      return f"ERROR: no answer after {int(timeout)} seconds"
    except OSError as e:
      return f"ERROR: could not start {argv[0]}: {e}"
    return f"{done.stdout}\n{done.stderr}"

  return call


def _first_json(text: str) -> Any:
  """Returns the first JSON value that starts a line, or None.

  gcloud can print a line such as "Using endpoint [...]" first, and stderr
  follows the JSON, so text before and after the value is ignored.

  Args:
    text: Command output.

  Returns:
    The parsed value, or None if no line starts valid JSON.
  """
  decoder = json.JSONDecoder()
  line_starts = [0] + [match.end() for match in re.finditer(r"\n", text)]
  for line_start in line_starts:
    rest = text[line_start:].lstrip(" \t")
    if rest[:1] in ("[", "{"):
      try:
        return decoder.raw_decode(rest)[0]
      except ValueError:
        # Not JSON from this line on; try the next line.
        continue
  return None


def _error_line(message: str) -> str:
  """Returns the first line that says ERROR, else the first line, shortened."""
  lines = [line.strip() for line in message.splitlines() if line.strip()]
  picked = next(
      (line for line in lines if "ERROR" in line), lines[0] if lines else ""
  )
  return picked[:_MAX_ERROR_CHARS] or "no output"


def classify(text: str, violation_id: str | None = None) -> tuple[Status, Any]:
  """Sorts one `gcloud` CLI response into a `Status`.

  Args:
    text: Everything gcloud printed.
    violation_id: For a describe, the ID a hit must end with. None for a list.

  Returns:
    (status, value): the parsed body for HIT and OK, the error line otherwise.
  """
  body = _first_json(text)
  if violation_id is not None:
    if isinstance(body, dict) and str(body.get("name", "")).endswith(
        f"/violations/{violation_id}"
    ):
      return Status.HIT, body
  elif isinstance(body, list):
    return Status.OK, body
  if "unrecognized arguments" in text and "--view" in text:
    return Status.UNAVAILABLE, _error_line(text)
  if "NOT_FOUND" in text:
    return Status.NOT_FOUND, _error_line(text)
  return Status.ERROR, _error_line(text)


def _db_read(org: str, location: str, violation_id: str) -> list[str]:
  """Returns the command that reads a Data Boundary violation in a region."""
  return [
      "gcloud",
      "assured",
      "workloads",
      "violations",
      "describe",
      (
          f"organizations/{org}/locations/{location}/workloads/-/violations/"
          f"{violation_id}"
      ),
      f"--view={DATA_BOUNDARY}",
  ]


def _aw_read(
    org: str, location: str, workload: str, violation_id: str
) -> list[str]:
  """Returns the command that reads a workload's violation in a region."""
  return [
      "gcloud",
      "assured",
      "workloads",
      "violations",
      "describe",
      (
          f"organizations/{org}/locations/{location}/workloads/{workload}/"
          f"violations/{violation_id}"
      ),
  ]


def _workloads_list(org: str, location: str) -> list[str]:
  """Returns the command that lists the workloads in a region."""
  return [
      "gcloud",
      "assured",
      "workloads",
      "list",
      f"--organization={org}",
      f"--location={location}",
  ]


def _search(
    reads: Sequence[tuple[dict[str, str], list[str]]],
    violation_id: str,
    call: Call,
    workers: int,
    result: dict[str, Any],
) -> list[Status]:
  """Runs the reads in parallel and stops at the first hit.

  Args:
    reads: (where, argv) pairs; where is {view, location, workload}.
    violation_id: The violation to look for.
    call: Runs one command.
    workers: How many reads run at once.
    result: Updated with found, violation, notFound and unchecked.

  Returns:
    The statuses of the reads that finished.
  """
  stop = threading.Event()

  def one(command: list[str]) -> tuple[Status, Any] | None:
    """Runs one read unless another read has already found the violation."""
    if stop.is_set():
      return None
    answer = classify(call(command), violation_id)
    if answer[0] == Status.HIT:
      stop.set()
    return answer

  statuses = []
  # Not a `with` block: leaving one waits for in-flight reads before returning.
  # shutdown(wait=False, cancel_futures=True) drops queued reads; Python still
  # joins in-flight worker threads at process exit, bounded by --timeout.
  pool = concurrent.futures.ThreadPoolExecutor(max_workers=workers)
  try:
    futures = {pool.submit(one, command): where for where, command in reads}
    for future in concurrent.futures.as_completed(futures):
      answer = future.result()
      if answer is None:
        continue
      status, value = answer
      where = futures[future]
      statuses.append(status)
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
  return statuses


def find(
    org: str,
    violation_id: str,
    call: Call,
    workload: str | None = None,
    view: str = "auto",
    workers: int = _DEFAULT_WORKERS,
    max_workloads: int = _DEFAULT_MAX_WORKLOADS,
) -> dict[str, Any]:
  """Searches every applicable region for the violation.

  Args:
    org: The organization ID.
    violation_id: The violation ID to look for.
    call: Runs one gcloud command and returns everything it printed.
    workload: The workload ID, if known. If None, the Assured Workloads search
      lists the workloads in each region first and tries the violation in each
      one, and stops (setting `tooManyWorkloads`) if there are more than
      `max_workloads`.
    view: "data-boundary" searches only Data Boundary regions,
      "assured-workloads" only Assured Workloads regions, and "auto" tries Data
      Boundary first (skipped when `workload` is given), then Assured Workloads.
    workers: The most reads to run at the same time.
    max_workloads: The most workloads to search when `workload` is None.

  Returns:
    A dict with `found` (the hit, or None), `violation` (when found),
    `notFound` and `unchecked` (regions), `dataBoundary` ("checked",
    "skipped" or "unavailable") and `tooManyWorkloads`, as described in the
    module docstring.
  """
  result: dict[str, Any] = {
      "found": None,
      "notFound": [],
      "unchecked": [],
      "dataBoundary": "skipped",
  }
  if view == DATA_BOUNDARY or (view == "auto" and not workload):
    reads = [
        (
            {"view": DATA_BOUNDARY, "location": location, "workload": "-"},
            _db_read(org, location, violation_id),
        )
        for location in DB_REGIONS
    ]
    statuses = _search(reads, violation_id, call, workers, result)
    if statuses and all(status == Status.UNAVAILABLE for status in statuses):
      result["dataBoundary"] = "unavailable"
    else:
      result["dataBoundary"] = "checked"
    if result["found"] or view == DATA_BOUNDARY:
      return _sorted(result)

  if workload:
    pairs = [(location, workload) for location in AW_REGIONS]
  else:
    pairs = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
      answers = pool.map(
          lambda location: classify(call(_workloads_list(org, location))),
          AW_REGIONS,
      )
      for location, (status, value) in zip(AW_REGIONS, answers, strict=True):
        if status == Status.OK:
          pairs += [
              (location, _workload_id(listed))
              for listed in value
              if isinstance(listed, dict) and listed.get("name")
          ]
        else:
          result["unchecked"].append({
              "view": ASSURED_WORKLOADS,
              "location": location,
              "workload": "*",
              "error": value,
          })
    if len(pairs) > max_workloads:
      result["tooManyWorkloads"] = len(pairs)
      return _sorted(result)
  reads = [
      (
          {
              "view": ASSURED_WORKLOADS,
              "location": location,
              "workload": workload_id,
          },
          _aw_read(org, location, workload_id, violation_id),
      )
      for location, workload_id in pairs
  ]
  _search(reads, violation_id, call, workers, result)
  return _sorted(result)


def _workload_id(workload: dict[str, Any]) -> str:
  """Returns the last segment of a listed workload's name."""
  return str(workload.get("name", "")).rsplit("/", 1)[-1]


def _where_key(where: dict[str, str]) -> tuple[str, str, str]:
  """Sort key for a {view, location, workload} record."""
  return where["view"], where["location"], where["workload"]


def _sorted(result: dict[str, Any]) -> dict[str, Any]:
  """Sorts the notFound and unchecked lists in place and returns `result`."""
  result["notFound"].sort(key=_where_key)
  result["unchecked"].sort(key=_where_key)
  return result


def _parser() -> argparse.ArgumentParser:
  """Builds the command-line parser."""
  parser = argparse.ArgumentParser(
      description=__doc__.splitlines()[0],
      epilog=_EXAMPLES,
      formatter_class=argparse.RawDescriptionHelpFormatter,
  )
  parser.add_argument(
      "--organization", required=True, help="Organization ID (a number)."
  )
  parser.add_argument(
      "--violation", required=True, help="Violation ID, for example v-123."
  )
  parser.add_argument(
      "--workload",
      help="Workload ID, if known. Skips the Data Boundary search.",
  )
  parser.add_argument(
      "--view",
      choices=("auto", ASSURED_WORKLOADS, DATA_BOUNDARY),
      default="auto",
      help=(
          "Search only one monitoring view (default: both, Data Boundary "
          "first)."
      ),
  )
  parser.add_argument(
      "--workers",
      type=int,
      default=_DEFAULT_WORKERS,
      help=(
          f"Reads run at once, 1 to {_MAX_WORKERS} "
          f"(default: {_DEFAULT_WORKERS})."
      ),
  )
  parser.add_argument(
      "--timeout",
      type=float,
      default=_DEFAULT_TIMEOUT_S,
      help=f"Seconds to wait for one read (default: {_DEFAULT_TIMEOUT_S}).",
  )
  parser.add_argument(
      "--max-workloads",
      type=int,
      default=_DEFAULT_MAX_WORKLOADS,
      help=(
          "Stop and ask above this many workloads "
          f"(default: {_DEFAULT_MAX_WORKLOADS})."
      ),
  )
  return parser


def main(argv: Sequence[str] | None = None, call: Call | None = None) -> int:
  """Runs the search and returns the process exit code."""
  parser = _parser()
  args = parser.parse_args(argv)
  if not _ORG_ID.match(args.organization):
    parser.error(f"--organization must be numeric: {args.organization!r}")
  for flag_name, value in (
      ("--violation", args.violation),
      ("--workload", args.workload),
  ):
    if value is not None and not _ID.match(value):
      parser.error(f"{flag_name} is not a valid ID: {value!r}")
  if not math.isfinite(args.timeout) or args.timeout <= 0:
    parser.error(f"--timeout must be positive: {args.timeout!r}")
  if call is None:
    if shutil.which("gcloud") is None:
      print(
          "error: gcloud not found. Install the Google Cloud CLI.",
          file=sys.stderr,
      )
      return 1
    call = subprocess_call(args.timeout)
  result = find(
      args.organization,
      args.violation,
      call,
      workload=args.workload,
      view=args.view,
      workers=max(1, min(args.workers, _MAX_WORKERS)),
      max_workloads=args.max_workloads,
  )
  json.dump(result, sys.stdout, indent=1)
  sys.stdout.write("\n")
  return 0


if __name__ == "__main__":
  sys.exit(main())
