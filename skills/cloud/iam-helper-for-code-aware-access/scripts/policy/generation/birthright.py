"""Birthright roles: the roles a workload needs to run on its runtime."""

from collections.abc import Mapping
import enum
import re


class Runtime(enum.StrEnum):
  """The runtime a workload is deployed to."""

  CLOUD_RUN = "cloud_run"
  GKE = "gke"
  AGENT_RUNTIME = "agent_runtime"


_ROLES: Mapping[Runtime, tuple[str, ...]] = {
    Runtime.CLOUD_RUN: (
        "roles/cloudtrace.agent",
        "roles/logging.logWriter",
        "roles/monitoring.metricWriter",
    ),
    Runtime.GKE: (),
    Runtime.AGENT_RUNTIME: (),
}

# Principals a workload can run as.
_WORKLOAD_PRINCIPAL_PREFIXES = ("serviceAccount:", "principal://")

# Workforce identity federation users, which are humans, not workloads.
_WORKFORCE_PRINCIPAL_PREFIX = (
    "principal://iam.googleapis.com/locations/global/workforcePools/"
)

# Google-managed service agents, which are granted their roles by Google.
_SERVICE_AGENT_RE = re.compile(
    r"^serviceAccount:(service-\d+@.+\.iam|\d+@cloudservices)\.gserviceaccount\.com$"
)


def roles(runtime: Runtime | None, principal: str) -> tuple[str, ...]:
  """Returns the birthright roles of `principal` on `runtime`.

  Args:
    runtime: The runtime the workload is deployed to, if known.
    principal: The fully-qualified principal the workload runs as.

  Returns:
    The birthright roles, or an empty tuple if none are required.
  """
  if runtime is None or not principal.startswith(_WORKLOAD_PRINCIPAL_PREFIXES):
    return ()
  if principal.startswith(_WORKFORCE_PRINCIPAL_PREFIX):
    return ()
  if _SERVICE_AGENT_RE.match(principal):
    return ()
  return _ROLES[runtime]
