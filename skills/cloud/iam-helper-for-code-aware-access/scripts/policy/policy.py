r"""GCP IAM Policy Generator.

========================

Problem Statement:
------------------
This script consumes the `ScanResults` text proto output from the Python GAPIC
analyzer, maps the detected API calls to their required IAM permissions, and
generates consolidated GCP IAM Policies (V1).

How It Works:
-------------
1. Ingests a `ScanResults` text proto (`scan_results_proto/scan_results.proto`) from
the input file.
2. Maps each fully qualified method name to its required IAM permissions using
`permissions.py`, and grants detected ADK agents the base agent permissions.
3. Resolves the target principal (e.g., Service Account, User, or Impersonated
SA) based on credential provenance.
4. Consolidates permissions by attachment point (e.g., project or regional
location) and outputs IAM Policies.

How to Run:
-----------
    uv run policy.py scan_results.txtpb \
        --principal my-sa@project.iam.gserviceaccount.com \
        --project my-project-id
"""

import argparse
import enum
import json
import logging
import os
import sys
import tempfile
from generation import birthright
from generation import generator
from generation import resolver
from generation import status
from generation import validator
from google.protobuf import text_format
from policyassist import client
from scan_results_proto import scan_results_pb2

# Env var for default PolicyAssist URL - used only if no flag is provided.
_POLICYASSIST_URL_ENV = "IAM_CODE_TO_POLICY_POLICYASSIST_URL"

# Placeholder project to attach policies to when --project is not set.
_DEFAULT_PROJECT = "{{PROJECT}}"


class ResponseType(enum.StrEnum):
  """The type of response to generate."""

  ALLOW_POLICY = "allow_policy"
  PERMISSIONS = "permissions"


def _principal_arg(value: str) -> str:
  """Parses the --principal flag, reporting invalid values as usage errors."""
  try:
    return resolver.parse_principal(value)
  except ValueError as e:
    raise argparse.ArgumentTypeError(str(e)) from e


def _parse_args() -> argparse.Namespace:
  """Parses command-line arguments."""
  parser = argparse.ArgumentParser(
      description="Generate GCP IAM Allow Policies from analyzer output."
  )
  parser.add_argument(
      "input_file",
      type=str,
      help="Path to the analyzer ScanResults text proto (.txtpb) file.",
  )
  parser.add_argument(
      "--principal",
      type=_principal_arg,
      default=None,
      help=(
          "Principal to bind ADC-authenticated findings to: a service account"
          " email or a fully-qualified principal (e.g. user:alice@example.com)."
          " Required for --response_type=allow_policy."
      ),
  )
  parser.add_argument(
      "--project",
      type=str,
      default=None,
      help=(
          "GCP Project ID to attach the generated policies to. Defaults to a"
          f" {_DEFAULT_PROJECT} placeholder."
      ),
  )
  parser.add_argument(
      "--quota_project",
      type=str,
      default=None,
      help=(
          "GCP Project ID to bill PolicyAssist API calls to. Defaults to the"
          " quota project of Application Default Credentials."
      ),
  )
  parser.add_argument(
      "--policyassist_url",
      type=str,
      default=os.environ.get(
          _POLICYASSIST_URL_ENV, "https://policyassist.googleapis.com/v1"
      ),
      help=(
          "PolicyAssist API base url (ending in version path). Defaults to"
          f" ${_POLICYASSIST_URL_ENV} if set, else prod."
      ),
  )
  parser.add_argument(
      "--debug",
      action=argparse.BooleanOptionalAction,
      default=False,
      help=(
          "When True, gathers additional debugging output. Useful for"
          " troubleshooting any calls that may have been ignored."
      ),
  )
  parser.add_argument(
      "--response_type",
      type=ResponseType,
      default=ResponseType.ALLOW_POLICY,
      choices=list(ResponseType),
      help="Type of response to generate. Defaults to allow_policy.",
  )
  parser.add_argument(
      "--runtime",
      type=birthright.Runtime,
      default=None,
      choices=list(birthright.Runtime),
      help=(
          "Runtime the code is deployed to. If set, --principal is also granted"
          " the roles it needs to run on it. Only for allow_policy."
      ),
  )
  args = parser.parse_args()
  if args.response_type == ResponseType.ALLOW_POLICY and args.principal is None:
    parser.error("--principal is required for --response_type=allow_policy")
  if args.response_type == ResponseType.PERMISSIONS and args.runtime:
    parser.error("--runtime is not supported for --response_type=permissions")
  return args


def main() -> None:
  """Main function to parse arguments and generate IAM policies."""
  args = _parse_args()

  try:
    with open(args.input_file, "r", encoding="utf-8") as f:
      data = text_format.Parse(f.read(), scan_results_pb2.ScanResults())
    validator.validate(data)
  except OSError:
    logging.exception("Error reading file: %s", args.input_file)
    sys.exit(1)
  except text_format.ParseError:
    logging.exception("Error parsing text proto input: %s", args.input_file)
    sys.exit(1)
  except validator.ValidationError:
    logging.exception("Invalid scan results: %s", args.input_file)
    sys.exit(1)

  try:
    session = client.default_session(quota_project=args.quota_project)
  except client.PolicyAssistAuthError as e:
    print(e, file=sys.stderr)
    sys.exit(1)

  response_generator = generator.PolicyGenerator.create(
      args.principal,
      project_id=args.project or _DEFAULT_PROJECT,
      runtime=args.runtime,
      policyassist_url=args.policyassist_url,
      session=session,
  )
  try:
    res = response_generator.generate(
        data,
        skip_roles=args.response_type == ResponseType.PERMISSIONS,
    )
  except client.PolicyAssistError as e:
    print(e, file=sys.stderr)
    sys.exit(1)

  if args.debug:
    # Write any scanner results that were not fully resolved.
    unresolved = res.statuses.with_status(
        status.LookupStatus.NOT_FOUND,
        status.LookupStatus.PARTIAL,
        status.PrincipalStatus.UNKNOWN,
        status.PrincipalStatus.UNSUPPORTED,
    )
    try:
      with tempfile.NamedTemporaryFile(
          mode="w+t", suffix=".json", delete=False
      ) as f:
        f.write(unresolved.model_dump_json(indent=2))
      print(f"Unknown and unsupported findings written to: {f.name}")
    except (OSError, ValueError):
      logging.exception("Failed to write debug output")

  # Nothing to grant.
  if not res.permissions:
    print("No required permissions found.")
    return

  print("Generated output:")
  match args.response_type:
    case ResponseType.ALLOW_POLICY:
      policies = {
          attachment: policy.to_json()
          for attachment, policy in sorted(res.policies.items())
      }
      print(json.dumps(policies, indent=2))
      if res.unresolved_permissions:
        print("Unresolved permissions (not granted by any role above):")
        print(json.dumps(res.unresolved_permissions, indent=2))
    case ResponseType.PERMISSIONS:
      print(json.dumps(res.permissions, indent=2))
    case _:
      raise ValueError(f"Unsupported response type: {args.response_type}")


if __name__ == "__main__":
  main()
