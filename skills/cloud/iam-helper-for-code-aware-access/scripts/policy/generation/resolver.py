"""Helper for resolving principals and attachment points."""

import dataclasses
import re

from scan_results_proto import scan_results_pb2

from . import status as status_lib

# Prefixes for IAM principals.
_PRINCIPAL_PREFIXES = (
    "principal://",
    "principalSet://",
    "serviceAccount:",
    "user:",
    "group:",
    "domain:",
)

# Default values for when a principal cannot be resolved.
_DEFAULT_IMPERSONATED_SA = "{{UNKNOWN SERVICE ACCOUNT}}"
_DEFAULT_OAUTH_USER = "{{UNKNOWN OAUTH USER}}"
_DEFAULT_EXPLICIT_SA = "{{UNKNOWN EXPLICIT SERVICE ACCOUNT}}"

# Any service account email.
_BARE_SERVICE_ACCOUNT_RE = re.compile(r"^.+@.*gserviceaccount\.com$")


# Principal target search for impersonation.
_TARGET_PRINCIPAL_RE = re.compile(r"target_principal\s*=\s*['\"]([^'\"]+)['\"]")


@dataclasses.dataclass(frozen=True)
class PrincipalResult:
  """The result of the resolution of a principal for a scanner result item."""

  principal: str
  status: status_lib.PrincipalStatus


class Resolver:
  """Resolves relevant policy metadata from Gapic calls."""

  def __init__(
      self, default_principal: str | None, project_id: str = "{project_id}"
  ):
    """Initializes the resolver with the default principal and project ID.

    Args:
      default_principal: The principal to bind ADC-authenticated findings
        to, e.g. the workload's service account email. May be None if no
        principals should be resolved.
      project_id: The project ID to bind policies to.

    Raises:
      ValueError: If `project_id` starts with `projects/`.
    """
    if project_id.startswith("projects/"):
      raise ValueError("Project ID must not start with projects/")
    self._project_id = project_id
    self._principal = (
        parse_principal(default_principal) if default_principal else ""
    )

  def resolve_principal(
      self, credentials: scan_results_pb2.Credentials
  ) -> PrincipalResult:
    """Resolves the principal to bind a finding authenticated by credentials.

    Args:
      credentials: The credentials of a GAPIC call or MCP toolset connection.

    Returns:
      The resolved principal and its resolution status.

    Raises:
      ValueError: If the credentials resolve to the default principal, but no
        default principal was provided.
    """
    match credentials.provenance:
      case scan_results_pb2.PROVENANCE_UNSPECIFIED:
        return self._default_principal()

      case scan_results_pb2.PROVENANCE_SA_DEFAULT:
        return self._default_principal()

      case scan_results_pb2.PROVENANCE_IMPLICIT:
        return self._default_principal()

      case scan_results_pb2.PROVENANCE_OAUTH_USER:
        return PrincipalResult(
            _DEFAULT_OAUTH_USER, status_lib.PrincipalStatus.UNKNOWN
        )

      case scan_results_pb2.PROVENANCE_OAUTH_FLOW:
        return PrincipalResult(
            _DEFAULT_OAUTH_USER, status_lib.PrincipalStatus.UNKNOWN
        )

      case scan_results_pb2.PROVENANCE_DWD:
        return PrincipalResult("", status_lib.PrincipalStatus.UNSUPPORTED)

      case scan_results_pb2.PROVENANCE_IMPERSONATION:
        return self._principal_from_impersonation(credentials.source)

      case scan_results_pb2.PROVENANCE_SA_EXPLICIT:
        return PrincipalResult(
            _DEFAULT_EXPLICIT_SA, status_lib.PrincipalStatus.UNKNOWN
        )

      case scan_results_pb2.PROVENANCE_UNKNOWN:
        # We return the user-provided principal here as a fallback.
        return self._default_principal()

      case _:
        raise ValueError(f"Unexpected provenance: {credentials.provenance}")

  def resolve_attachment_point(self, _: scan_results_pb2.GapicCall) -> str:
    """Returns the target container resource path for a call.

    Currently, this is always the provided project.
    """
    return f"projects/{self._project_id}"

  def resolve_agent_principal(
      self, agent: scan_results_pb2.AdkAgent
  ) -> PrincipalResult:
    """Resolves the principal an ADK agent runs as (always the default).

    Args:
      agent: The ADK agent.

    Returns:
      The default principal.

    Raises:
      ValueError: If no default principal was provided.
    """
    del agent  # All ADK agents currently run as the default principal.
    return self._default_principal()

  def _default_principal(self) -> PrincipalResult:
    """Returns the default principal, raising if it was not provided."""
    if not self._principal:
      raise ValueError("A default principal is required to resolve findings.")
    return PrincipalResult(self._principal, status_lib.PrincipalStatus.OK)

  def _principal_from_impersonation(self, source: str) -> PrincipalResult:
    """Returns the target service account of impersonated credentials."""
    if m := _TARGET_PRINCIPAL_RE.search(source):
      return PrincipalResult(
          principal=f"serviceAccount:{m.group(1)}",
          status=status_lib.PrincipalStatus.OK,
      )
    return PrincipalResult(
        principal=_DEFAULT_IMPERSONATED_SA,
        status=status_lib.PrincipalStatus.UNKNOWN,
    )


def parse_principal(principal: str) -> str:
  """Returns `principal` as a fully-qualified IAM principal.

  A bare service account email gets the `serviceAccount:` prefix. Any other
  principal must already be fully qualified.

  Args:
    principal: A fully-qualified IAM principal or a service account email.

  Returns:
    The fully-qualified IAM principal.

  Raises:
    ValueError: If `principal` is neither fully qualified nor a service account
      email.
  """
  if principal.startswith(_PRINCIPAL_PREFIXES):
    return principal
  if _BARE_SERVICE_ACCOUNT_RE.match(principal):
    return f"serviceAccount:{principal}"
  raise ValueError(
      f"{principal!r} must be a service account email or a fully-qualified"
      f" principal starting with one of: {', '.join(_PRINCIPAL_PREFIXES)}"
  )
