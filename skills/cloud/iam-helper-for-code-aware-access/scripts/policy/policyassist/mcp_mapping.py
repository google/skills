"""Fetches and caches the mapping between MCP tools and their permissions."""

from collections.abc import Sequence

from policyassist import cached_client
from policyassist import client


class McpToolset(client.ApiModel):
  """A toolset (URL path, e.g. `/mcp`) of an MCP server and its tools."""

  path: str = ""
  tools: list[str] = []


class McpTool(client.ApiModel):
  """An MCP tool and the IAM permissions it requires."""

  tool_name: str = ""
  permissions: list[str] = []


class McpServerMapping(client.ApiModel):
  """The toolsets and tool permissions of one MCP server (REST format)."""

  service: str = ""
  host_names: list[str] = []
  toolsets: list[McpToolset] = []
  all_tools: list[McpTool] = []

  @property
  def tools_by_path(self) -> dict[str, list[str]]:
    """Normalized toolset path -> names of the tools it exposes."""
    return {normalize_path(t.path): t.tools for t in self.toolsets}

  @property
  def permissions_by_tool(self) -> dict[str, list[str]]:
    """Tool name -> IAM permissions it requires."""
    return {t.tool_name: t.permissions for t in self.all_tools}


class McpMappingClient(
    cached_client.CachedPolicyAssistClient[McpServerMapping]
):
  """Fetches and caches `fetchMcpToolPermissions` server mappings."""

  METHOD = "fetchMcpToolPermissions"
  ITEMS_KEY = "serverMappings"
  ITEM_TYPE = McpServerMapping

  def fetch_all(self) -> dict[str, McpServerMapping]:
    """Returns host (lower case) -> server mapping, using a current cache.

    Raises:
      client.PolicyAssistError: If unable to return the mappings.
    """
    return _by_host(self._fetch_items())


def normalize_path(path: str) -> str:
  """Normalizes a toolset URL path, e.g. `/mcp/` -> `/mcp`."""
  return "/" + path.strip().strip("/")


def _by_host(
    servers: Sequence[McpServerMapping],
) -> dict[str, McpServerMapping]:
  """Indexes server mappings by their (lower case) host names."""
  servers_by_host: dict[str, McpServerMapping] = {}
  for server in servers:
    for host in server.host_names:
      servers_by_host[host.lower()] = server
  return servers_by_host
