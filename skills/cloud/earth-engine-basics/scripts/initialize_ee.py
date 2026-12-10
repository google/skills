#!/usr/bin/env python3
"""Initializes Earth Engine using stored credentials.

Verifies that Earth Engine can be initialized in the current environment and,
if it cannot, prints the exact commands or links needed to fix missing or
expired credentials, a missing project, a disabled API, missing IAM
permissions, or an unregistered project.

Credentials are found the same way `ee.Initialize()` finds them: the Earth
Engine credentials file written by `earthengine authenticate`, then Application
Default Credentials (ADC), which include `gcloud auth application-default
login` and attached service accounts.

Run directly as a pre-flight check, with the Python interpreter where
earthengine-api is installed:

  <python> scripts/initialize_ee.py [--project PROJECT_ID]

Or import `initialize_ee()` from scripts that need an initialized session.

Exit code is 0 on success and 1 on failure. All messages, including the
success message, go to stderr so that importing scripts can keep stdout for
data.

Requires: earthengine-api>=1.7,<2 and google-auth>=2,<3.
"""

import argparse
import json
import shutil
import sys

# The import is guarded so a missing client library produces install guidance
# instead of a traceback, without exiting a script that imports this module.
# pylint: disable=g-import-not-at-top
try:
  import ee
except ImportError:
  ee = None
# pylint: enable=g-import-not-at-top

_RULE = "=" * 80
_REGISTER_URL = (
    "https://console.cloud.google.com/earth-engine/configuration/"
    "manage-registration?project={project}"
)


def _err(*lines):
  print("\n".join(lines), file=sys.stderr)


def _has_gcloud():
  return shutil.which("gcloud") is not None


def _using_ee_credentials_file():
  """Returns True if `earthengine authenticate` credentials are stored."""
  try:
    with open(ee.oauth.get_credentials_path()) as f:
      return bool(json.load(f).get("refresh_token"))
  except (OSError, ValueError):
    return False


def _report_missing_credentials():
  if _has_gcloud():
    login = ["     gcloud auth application-default login\n"]
  else:
    login = [
        "     earthengine authenticate\n",
        "If that fails (for example, there is no web browser on this",
        "machine), install the Google Cloud CLI from",
        "https://docs.cloud.google.com/sdk/docs/install-sdk, then run:\n",
        "     gcloud auth application-default login\n",
    ]
  _err(
      "\n" + _RULE,
      "ERROR: No valid Earth Engine credentials (missing, expired, or"
      " revoked).",
      "Ask the user to run this in their terminal (it opens a browser):\n",
      *login,
      "For headless or production workloads, attach a service account to"
      " the",
      "resource (Cloud Run, Compute Engine) instead.\n",
      "After authenticating, re-run this script!",
      _RULE + "\n",
  )


def _report_missing_project():
  if _using_ee_credentials_file() or not _has_gcloud():
    set_project = "earthengine set_project <YOUR_PROJECT>"
  else:
    set_project = (
        "gcloud auth application-default set-quota-project <YOUR_PROJECT>"
    )
  _err(
      "\n" + _RULE,
      "ERROR: No Cloud project found for Earth Engine.",
      "Earth Engine requires a Cloud Project for billing/quota.",
      "Run this command in your terminal, replacing <YOUR_PROJECT> with"
      " your cloud project ID:\n",
      f"     {set_project}\n",
      "Or pass --project <YOUR_PROJECT> to this script.\n",
      _RULE + "\n",
  )


def _report_initialize_error(e, project):
  """Prints remediation steps for an ee.Initialize() failure."""
  err_lower = str(e).lower()
  if "no project found" in err_lower:
    _report_missing_project()
  elif (
      "not registered" in err_lower
      or "access has expired" in err_lower
      or "signup" in err_lower
      or "not allowed" in err_lower
      or "registration" in err_lower
  ):
    _err(
        "\n" + _RULE,
        "ERROR: Your Google Account or Cloud Project is not registered"
        " for Earth Engine, or its registration has expired.",
        f"Details: {e}\n",
        "To use Earth Engine, your Cloud Project must be registered for",
        "commercial or noncommercial use:\n",
        f"  Register: {_REGISTER_URL.format(project=project or '')}\n",
        "  - Noncommercial & Research Use (academic, research, education,"
        " nonprofit):",
        "     - Free of charge for eligible noncommercial use cases.",
        "     - Eligibility guidelines:"
        " https://earthengine.google.com/noncommercial\n",
        "  - Commercial & Operational Use (business or government"
        " operational workloads):",
        "     - Paid service available through Google Cloud (requires"
        " active Cloud Billing).",
        "     - Pricing and details:"
        " https://earthengine.google.com/commercial\n",
        "Please complete registration in your browser, then re-run this"
        " script!",
        _RULE + "\n",
    )
  elif (
      "earth engine api has not been used" in err_lower
      or "not enabled" in err_lower
  ):
    _err(
        "\n" + _RULE,
        "ERROR: Earth Engine API is not enabled on your Google Cloud"
        " Project.",
        f"Details: {e}\n",
        "Enable the API globally by visiting this link:",
        "https://console.cloud.google.com/apis/library/"
        f"earthengine.googleapis.com?project={project or ''}\n",
        "Or enable via gcloud CLI:",
        "     gcloud services enable earthengine.googleapis.com"
        f" --project={project or '<YOUR_PROJECT>'}\n",
        _RULE + "\n",
    )
  elif (
      "does not have required permission" in err_lower
      or "permission_denied" in err_lower
      or ("permission" in err_lower and "denied" in err_lower)
  ):
    _err(
        "\n" + _RULE,
        "ERROR: The current identity lacks permission to use the Earth"
        " Engine project.",
        f"Details: {e}\n",
        "A project owner must grant these IAM roles to the user or service"
        " account:\n",
        "     roles/serviceusage.serviceUsageConsumer",
        "     roles/earthengine.viewer   (or roles/earthengine.writer to"
        " create assets)\n",
        "Grant them in the Cloud Console IAM page:",
        "https://console.cloud.google.com/iam-admin/iam"
        f"?project={project or ''}\n",
        _RULE + "\n",
    )
  else:
    _err(f"\nERROR: Earth Engine initialization failed: {e}")


def initialize_ee(project=None):
  """Initializes Earth Engine using stored credentials.

  Args:
    project: Optional Cloud project ID. If omitted, Earth Engine uses the
      project set with `earthengine set_project` or the ADC quota project.

  Returns:
    True if Earth Engine initialized successfully, otherwise False.
  """
  if ee is None:
    _err(
        "ERROR: The Earth Engine client library is not installed.",
        "Ask the user before installing, then run (ideally in a"
        " virtualenv):\n",
        '     pip install "earthengine-api>=1.7,<2" "google-auth>=2,<3"\n',
    )
    return False

  try:
    credentials = ee.data.get_persistent_credentials()
  except ee.EEException:
    _report_missing_credentials()
    return False

  # Let ee.Initialize() choose the default project so this check matches what
  # user code calling ee.Initialize() will do.
  project = project or getattr(credentials, "quota_project_id", None)
  try:
    ee.Initialize(credentials=credentials, project=project)
  except ee.EEException as e:
    _report_initialize_error(e, project)
    return False

  suffix = f" (Project: {project})" if project else ""
  _err(f"OK: Earth Engine successfully initialized{suffix}")
  return True


def main():
  parser = argparse.ArgumentParser(
      description=(
          "Initialize Earth Engine with stored credentials and print"
          " remediation steps on failure."
      )
  )
  parser.add_argument(
      "--project",
      help=(
          "Cloud project ID to use. Defaults to the project set with"
          " `earthengine set_project` or the ADC quota project."
      ),
  )
  args = parser.parse_args()
  sys.exit(0 if initialize_ee(args.project) else 1)


if __name__ == "__main__":
  main()
