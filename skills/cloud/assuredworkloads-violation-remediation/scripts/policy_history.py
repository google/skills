#!/usr/bin/env python3
"""Shows who changed an organization policy, and what each change did.

The agent reads the Admin Activity audit log with `gcloud logging read
--format=json` (or the REST `entries:list` method), saves the entries to a
file and passes it here. This script calls no API and needs no credentials.

Input: JSON files, or stdin when no file (or "-") is given. Each file holds
either the JSON array printed by gcloud, a REST `entries:list` response
(`{"entries": [...]}`), or a tool-runner wrapper of the form
`{"response": {"stdout": "...", "stderr": "..."}}` around either of them.

It keeps only entries for exactly this policy: an Organization Policy entry
whose resource is SCOPE/policies/CONSTRAINT (or, for CreatePolicy, whose
resource is SCOPE and whose request names that policy), or a Resource Manager
`SetOrgPolicy` / `ClearOrgPolicy` entry on SCOPE for this constraint. Edits to
the same constraint on child folders or projects are dropped, because they are
a different policy. Pass `--scope` more than once when the project can appear
as an ID or a number.

Each kept entry is turned into a common shape (allowed and denied values,
allowAll, denyAll, enforce, reset, inheritFromParent, deleted) and compared
with the entry before it. Pass `--previous FILE` with the result of a second
query that ends where the first one starts; its newest kept entry becomes the
baseline (not needed when the oldest change is a CreatePolicy, which shows
"previous": "none: the policy was created here"). Without it the oldest change
shows "previous": "unknown"; with it but no earlier change found, it shows
"previous": "no earlier change in the searched window".

Output is JSON on stdout, oldest change first. Diagnostics go to stderr.

Exit codes:
  0  Success.
  1  Bad input: a file is missing, holds no JSON, or wraps a failed command.
  2  Usage error (missing --scope or --constraint).
"""

# This script runs on the user's machine with a plain `python3` and only the
# standard library, so it uses argparse rather than absl.
import argparse
from collections.abc import Iterable, Mapping, Sequence
import json
import sys
from typing import Any

# violations.py sits next to this script, and Python puts the script's folder on
# the import path, so this works wherever the skill is installed.
import violations

_V2_SERVICE = "orgpolicy.googleapis.com"
_V1_SERVICE = "cloudresourcemanager.googleapis.com"
_ORGPOLICY_PREFIX = "//orgpolicy.googleapis.com/"
# Keys that only a Resource Manager (v1) policy has.
_V1_POLICY_KEYS = ("listPolicy", "booleanPolicy", "restoreDefault")
# Flags compared between two states, besides the allowed and denied values.
_FLAGS = (
    "allowAll",
    "denyAll",
    "enforce",
    "reset",
    "inheritFromParent",
    "deleted",
    "conditional",
)

_EXAMPLES = """\
examples:
  gcloud logging read 'logName:"cloudaudit.googleapis.com%2Factivity"
      AND protoPayload.resourceName:"/policies/gcp.resourceLocations"' \\
      --folder=456 --freshness=90d --limit=100 --format=json --quiet \\
      > entries.json
  python3 scripts/policy_history.py --scope folders/456 \\
      --constraint gcp.resourceLocations entries.json
  python3 scripts/policy_history.py --scope projects/my-proj \\
      --scope projects/123456789012 --constraint gcp.restrictServiceUsage \\
      entries.json --previous earlier.json
"""


def load(paths: Sequence[str]) -> list[dict[str, Any]]:
  """Loads log entries from files or stdin.

  Args:
    paths: File paths; "-" or an empty list reads stdin.

  Returns:
    The log entries.

  Raises:
    ValueError: If an input holds no JSON or wraps a failed command.
    OSError: If a file cannot be read.
  """
  if not paths:
    paths = ["-"]
  entries: list[dict[str, Any]] = []
  for path in paths:
    if path == "-":
      text = sys.stdin.read()
    else:
      with open(path, encoding="utf-8") as f:
        text = f.read()
    if not text.strip():
      continue
    try:
      parsed = violations.parse_json(text)
    except ValueError as e:
      source = "stdin" if path == "-" else path
      raise ValueError(f"{e} ({source})") from e
    if isinstance(parsed, dict):
      entries.extend(parsed.get("entries", []))
    else:
      entries.extend(parsed)
  return entries


def _strip_prefix(name: str) -> str:
  """Returns the name without the `//orgpolicy.googleapis.com/` prefix."""
  return name.removeprefix(_ORGPOLICY_PREFIX)


def _constraint_matches(value: str, constraint: str) -> bool:
  """True if `value` names `constraint`, with or without `constraints/`."""
  return value.removeprefix("constraints/") == constraint


def is_this_policy(
    entry: Mapping[str, Any], scopes: Sequence[str], constraint: str
) -> bool:
  """True if the entry changed exactly this policy at one of the scopes.

  Args:
    entry: One audit log entry.
    scopes: The policy's scope, as one or more names.
    constraint: The constraint name, without `constraints/`.

  Returns:
    Whether the entry is a change to SCOPE/policies/CONSTRAINT.
  """
  payload = entry.get("protoPayload", {})
  service = payload.get("serviceName", "")
  resource = _strip_prefix(payload.get("resourceName", ""))
  policy_names = [f"{scope}/policies/{constraint}" for scope in scopes]
  if service == _V2_SERVICE:
    if resource in policy_names:
      return True
    # CreatePolicy logs the parent scope as resourceName; the policy name is
    # only in the request.
    request_policy = payload.get("request", {}).get("policy", {})
    named = _strip_prefix(request_policy.get("name", ""))
    return resource in scopes and named in policy_names
  if service == _V1_SERVICE:
    method = payload.get("methodName", "")
    if "SetOrgPolicy" not in method and "ClearOrgPolicy" not in method:
      return False
    request = payload.get("request", {})
    named = request.get("policy", {}).get("constraint")
    if not named:
      named = request.get("constraint", "")
    return resource in scopes and _constraint_matches(named, constraint)
  return False


def _empty_state() -> dict[str, Any]:
  """Returns a policy state dict with default values."""
  return {
      "allowed": [],
      "denied": [],
      "allowAll": False,
      "denyAll": False,
      "enforce": None,
      "reset": False,
      "inheritFromParent": False,
      "deleted": False,
      "conditional": False,
  }


def _parse_v1_policy(policy: Mapping[str, Any]) -> dict[str, Any]:
  """Parses a Resource Manager (v1) policy dict into a common state."""
  state = _empty_state()
  list_policy = policy.get("listPolicy", {})
  state["allowed"] = sorted(list_policy.get("allowedValues", []))
  state["denied"] = sorted(list_policy.get("deniedValues", []))
  state["allowAll"] = list_policy.get("allValues") == "ALLOW"
  state["denyAll"] = list_policy.get("allValues") == "DENY"
  state["inheritFromParent"] = bool(
      list_policy.get("inheritFromParent", False)
  )
  if "booleanPolicy" in policy:
    state["enforce"] = bool(policy["booleanPolicy"].get("enforced", False))
  state["reset"] = "restoreDefault" in policy
  return state


def _parse_v2_policy(policy: Mapping[str, Any]) -> dict[str, Any]:
  """Parses an Organization Policy (v2) policy dict into a common state."""
  state = _empty_state()
  spec = policy.get("spec", {})
  state["reset"] = bool(spec.get("reset", False))
  state["inheritFromParent"] = bool(spec.get("inheritFromParent", False))
  allowed: set[str] = set()
  denied: set[str] = set()
  unconditional_enforce: bool | None = None
  conditional_enforce: bool | None = None
  for rule in spec.get("rules", []):
    is_conditional = "condition" in rule
    if is_conditional:
      state["conditional"] = True
    values = rule.get("values", {})
    allowed.update(values.get("allowedValues", []))
    denied.update(values.get("deniedValues", []))
    if rule.get("allowAll"):
      state["allowAll"] = True
    if rule.get("denyAll"):
      state["denyAll"] = True
    if "enforce" in rule:
      if is_conditional:
        conditional_enforce = bool(rule["enforce"])
      else:
        unconditional_enforce = bool(rule["enforce"])
  if unconditional_enforce is not None:
    state["enforce"] = unconditional_enforce
  elif conditional_enforce is not None:
    state["enforce"] = conditional_enforce
  state["allowed"] = sorted(allowed)
  state["denied"] = sorted(denied)
  return state


def state_of(entry: Mapping[str, Any]) -> dict[str, Any]:
  """Turns an audit log entry into a common description of the policy.

  Args:
    entry: One audit log entry for this policy.

  Returns:
    The allowed and denied values and the flags in `_FLAGS`, plus
    `unreadable` when the entry has no policy in its request.
  """
  payload = entry.get("protoPayload", {})
  method = payload.get("methodName", "")
  request = payload.get("request", {})
  if "DeletePolicy" in method or "ClearOrgPolicy" in method:
    state = _empty_state()
    state["deleted"] = True
    return state
  policy = request.get("policy")
  if policy is None:
    state = _empty_state()
    state["unreadable"] = True
    return state

  if any(key in policy for key in _V1_POLICY_KEYS):
    return _parse_v1_policy(policy)
  return _parse_v2_policy(policy)


def diff(
    before: Mapping[str, Any] | None,
    after: Mapping[str, Any],
    *,
    searched_earlier: bool = False,
) -> dict[str, Any]:
  """Describes what changed between two states.

  Args:
    before: The state before this change, or None if it is not known.
    after: The state after this change.
    searched_earlier: True if an earlier window was searched and held no change
      to this policy, so the missing baseline is a finding, not a gap.

  Returns:
    The added and removed values and flipped flags, or why there is no diff.
  """
  if after.get("unreadable"):
    return {"unreadable": True}
  if before is None:
    if searched_earlier:
      return {"previous": "no earlier change in the searched window"}
    return {"previous": "unknown"}
  if before.get("unreadable"):
    return {"previous": "unreadable"}
  delta: dict[str, Any] = {}
  for key in ("allowed", "denied"):
    added = sorted(set(after[key]) - set(before[key]))
    removed = sorted(set(before[key]) - set(after[key]))
    if added:
      delta[f"{key}Added"] = added
    if removed:
      delta[f"{key}Removed"] = removed
  for key in _FLAGS:
    if before.get(key) != after.get(key):
      delta[key] = {"from": before.get(key), "to": after.get(key)}
  return delta


def _timestamp(entry: Mapping[str, Any]) -> str:
  """Returns the entry's timestamp, for sorting."""
  return entry.get("timestamp", "")


def _filter_and_sort(
    entries: Iterable[Mapping[str, Any]],
    scopes: Sequence[str],
    constraint: str,
) -> list[Mapping[str, Any]]:
  """Returns entries for this policy, sorted oldest first."""
  return sorted(
      (entry for entry in entries if is_this_policy(entry, scopes, constraint)),
      key=_timestamp,
  )


def history(
    entries: Iterable[Mapping[str, Any]],
    scopes: Sequence[str],
    constraint: str,
    *,
    previous: Iterable[Mapping[str, Any]] | None = None,
) -> list[dict[str, Any]]:
  """Returns the changes to this policy, oldest first.

  Args:
    entries: Log entries from the main window.
    scopes: The policy's scope, as one or more names.
    constraint: The constraint name, with or without `constraints/`.
    previous: Entries from a search that ends where the main window starts, or
      None if no such search was run.

  Returns:
    One record per change, oldest first.
  """
  constraint = constraint.removeprefix("constraints/")
  kept = _filter_and_sort(entries, scopes, constraint)
  earlier = (
      _filter_and_sort(previous, scopes, constraint)
      if previous is not None
      else []
  )
  before = state_of(earlier[-1]) if earlier else None
  searched_earlier = previous is not None
  changes = []
  for entry in kept:
    payload = entry.get("protoPayload", {})
    after = state_of(entry)
    if before is None and "CreatePolicy" in payload.get("methodName", ""):
      # A create means no policy was set at this scope before it, so there is
      # no earlier state to look for.
      change = {"previous": "none: the policy was created here"}
    else:
      change = diff(before, after, searched_earlier=searched_earlier)
    changes.append({
        "timestamp": entry.get("timestamp"),
        "principal": (
            payload.get("authenticationInfo", {}).get("principalEmail")
        ),
        "method": payload.get("methodName"),
        "resourceName": payload.get("resourceName"),
        "state": after,
        "change": change,
    })
    before = after
  return changes


def _parser() -> argparse.ArgumentParser:
  """Builds the command-line parser."""
  parser = argparse.ArgumentParser(
      description=__doc__.splitlines()[0],
      epilog=_EXAMPLES,
      formatter_class=argparse.RawDescriptionHelpFormatter,
  )
  parser.add_argument(
      "--scope",
      action="append",
      required=True,
      help=(
          "folders/ID, organizations/ID, projects/ID or projects/NUMBER. "
          "Repeat for a project known by both ID and number."
      ),
  )
  parser.add_argument(
      "--constraint",
      required=True,
      help="For example gcp.resourceLocations (constraints/ is optional).",
  )
  parser.add_argument(
      "--previous",
      help=(
          "Optional log entries from an earlier time window, used as the"
          " baseline state before FILES."
      ),
  )
  parser.add_argument(
      "files", nargs="*", help="Saved log entries (default: stdin)."
  )
  return parser


def main(argv: Sequence[str] | None = None) -> int:
  """Runs the command and returns the process exit code."""
  args = _parser().parse_args(argv)
  try:
    previous = load([args.previous]) if args.previous else None
    entries = load(args.files)
  except (OSError, ValueError) as e:
    print(f"error: {e}", file=sys.stderr)
    return 1
  constraint = args.constraint.removeprefix("constraints/")
  changes = history(entries, args.scope, constraint, previous=previous)
  result = {
      "scopes": args.scope,
      "constraint": constraint,
      "count": len(changes),
      "changes": changes,
  }
  json.dump(result, sys.stdout, indent=1)
  sys.stdout.write("\n")
  return 0


if __name__ == "__main__":
  sys.exit(main())
