"""MCP toolset detection for Python code scanning.

Collection of MCP toolsets is based on the use of OneMCP toolsets as a
connection param, and the toolset definition.
"""

import ast
import logging
import re

from scan_results_proto import scan_results_pb2

from .. import base
from .. import call_site
from .. import resolve
from . import credentials

_TOOLSET_NAMES = ("McpToolset", "MCPToolset")

# Connection params for remote servers. Stdio servers run locally, so they need
# no cloud access and are ignored.
_REMOTE_CONNS = frozenset({
    "google.adk.tools.mcp_tool.mcp_session_manager.SseConnectionParams",
    "google.adk.tools.mcp_tool.mcp_session_manager.StreamableHTTPConnectionParams",
})

# Google-managed MCP servers, the ones that need IAM roles. Matches e.g.
# https://bigquery.googleapis.com/mcp,
# https://us-central1-aiplatform.googleapis.com/mcp/generate,
# https://storage.googleapis.com/storage/mcp,
# https://example.googleapis.com/v1/projects/p/locations/l/mcp.
_GOOGLE_MCP_URL = re.compile(
    r"https://[\w.-]+\.googleapis\.com(?:/[\w-]+)*/mcp(?:/[\w-]+)*/?"
)


class McpDetector(base.Detector):
  """Detects MCP toolset connections to remote servers."""

  imports = ("google.adk.tools",)

  def collect(
      self, site: call_site.CallSite, results: scan_results_pb2.ScanResults
  ) -> bool:
    if not _is_toolset(site):
      return False
    params = resolve.kwarg_value(site.node, "connection_params", self.file)
    if not isinstance(params, ast.Call):
      # Silently claim - no connection params found.
      logging.warning(
          "Unresolved MCP connection_params at %s", site.location("jedi")
      )
      return True
    params_site = call_site.CallSite(params, self.file)
    if not any(i.full_name in _REMOTE_CONNS for i in params_site.inferences):
      # Silently claim - likely a local / stdio server.
      return True
    url = _resolve_url(resolve.kwarg(params, "url"), self.file)
    if url is None:
      logging.warning("Unresolved MCP toolset URL at %s", site.location("jedi"))
      return True

    results.mcp_toolsets.append(
        scan_results_pb2.McpToolset(
            url=url,
            tool_filters=_tool_filters(
                resolve.kwarg(site.node, "tool_filter"), self.file
            ),
            source_location=site.location("jedi"),
            credentials=credentials.extract(site.node, params, self.file),
        )
    )
    return True


def _is_toolset(site: call_site.CallSite) -> bool:
  """Whether the call is named like an MCP toolset, e.g. `McpToolset(...)`."""
  func = site.node.func
  if isinstance(func, ast.Name):
    return func.id in _TOOLSET_NAMES
  if isinstance(func, ast.Attribute):
    return func.attr in _TOOLSET_NAMES
  return False


def _resolve_url(
    expr: ast.expr | None, file: call_site.FileContext
) -> str | None:
  """Returns the url of a string literal, or of a name assigned one."""
  value = resolve.resolve_str(expr, file)
  return value if _is_url(value) else None


def _is_url(value: str | None) -> bool:
  """Whether the value is a Google-managed MCP server URL."""
  return value is not None and bool(_GOOGLE_MCP_URL.fullmatch(value))


def _tool_filters(
    tool_filter: ast.expr | None, file: call_site.FileContext
) -> list[str]:
  """Returns the tool names of a list filter, or of a name assigned one."""
  tool_filter = resolve.value(tool_filter, file)
  # ADK accepts only lists and predicates. We can't support predicates.
  if not isinstance(tool_filter, ast.List):
    return []
  names = [resolve.resolve_str(elt, file) for elt in tool_filter.elts]
  if None in names:
    # Partially resolved list, conservatively we return no filters.
    return []
  return names
