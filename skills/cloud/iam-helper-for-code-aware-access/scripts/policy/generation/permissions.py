"""Helper for finding relevant IAM permissions for code artifacts."""

import dataclasses
from typing import Mapping
import urllib.parse

from policyassist import gapic_mapping
from policyassist import mcp_mapping
from scan_results_proto import scan_results_pb2

from . import status as status_lib

# The permissions granted to all ADK agents.
_BASE_AGENT_PERMISSIONS = (
    "aiplatform.endpoints.predict",
)


@dataclasses.dataclass(frozen=True)
class PermissionLookupResult:
  """The result of a permission lookup."""

  status: status_lib.LookupStatus
  permissions: list[str] = dataclasses.field(default_factory=list)


def fqn_to_permission(
    fqn: str,
    remote_mappings: Mapping[str, gapic_mapping.PermissionsMapping],
) -> PermissionLookupResult:
  """Maps fully qualified name (FQN) to required IAM permissions."""
  if (m := remote_mappings.get(fqn)) is None:
    return PermissionLookupResult(status=status_lib.LookupStatus.NOT_FOUND)
  return PermissionLookupResult(
      permissions=list(m.permissions),
      status=status_lib.LookupStatus.OK,
  )


def toolset_to_permissions(
    toolset: scan_results_pb2.McpToolset,
    mcp_mappings: Mapping[str, mcp_mapping.McpServerMapping],
) -> PermissionLookupResult:
  """Maps an MCP toolset connection to the IAM permissions of its tools.

  Args:
    toolset: The scanned MCP toolset connection.
    mcp_mappings: Host (lower case) -> MCP toolset permission mappings.

  Returns:
    The permissions of the toolset filtered tools (or all tools if no filters).
  """
  url = urllib.parse.urlsplit(toolset.url)
  server = mcp_mappings.get(url.hostname or "")
  if server is None:
    return PermissionLookupResult(status=status_lib.LookupStatus.NOT_FOUND)
  tools = server.tools_by_path.get(mcp_mapping.normalize_path(url.path))
  if tools is None:
    return PermissionLookupResult(status=status_lib.LookupStatus.NOT_FOUND)

  permissions_by_tool = server.permissions_by_tool
  names = list(toolset.tool_filters) or list(tools)
  found = [n for n in names if n in tools]
  perm_set = set()
  for name in found:
    perm_set.update(permissions_by_tool.get(name, ()))
  perms = sorted(perm_set)

  if not found:
    return PermissionLookupResult(status=status_lib.LookupStatus.NOT_FOUND)
  if len(found) == len(names):
    return PermissionLookupResult(
        status=status_lib.LookupStatus.OK, permissions=perms
    )
  return PermissionLookupResult(
      status=status_lib.LookupStatus.PARTIAL, permissions=perms
  )


def agent_to_permission(
    agent: scan_results_pb2.AdkAgent,
) -> PermissionLookupResult:
  """Maps an ADK agent to the IAM permissions it requires."""
  del agent  # All ADK agents currently require the same permissions.
  return PermissionLookupResult(
      permissions=list(_BASE_AGENT_PERMISSIONS),
      status=status_lib.LookupStatus.OK,
  )
