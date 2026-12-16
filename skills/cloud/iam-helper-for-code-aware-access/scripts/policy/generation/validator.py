"""Lightweight validation of ScanResults read by the policy generator."""

from typing import NoReturn, TypeAlias
from urllib import parse

from google.protobuf import text_format
from scan_results_proto import scan_results_pb2

_REQUIRED_LOCATION_FIELDS = ("file_path", "source_line", "resolution")

# A scanner finding that carries a source_location.
_Finding: TypeAlias = (
    scan_results_pb2.GapicCall
    | scan_results_pb2.AdkAgent
    | scan_results_pb2.McpToolset
)


class ValidationError(ValueError):
  """Raised when ScanResults violates the scanner output contract."""


def _fail(finding: _Finding, reason: str) -> NoReturn:
  raise ValidationError(
      f"Invalid {finding.DESCRIPTOR.name} ({reason}):"
      f" {text_format.MessageToString(finding, as_one_line=True)}"
  )


def _validate_source_location(finding: _Finding) -> None:
  """Validates the source_location of a finding."""
  if not finding.HasField("source_location"):
    _fail(finding, "source_location is required")
  location = finding.source_location
  for field in _REQUIRED_LOCATION_FIELDS:
    if not getattr(location, field):
      _fail(finding, f"source_location.{field} is required")
  if location.line <= 0:
    _fail(finding, "source_location.line must be > 0 (1-indexed)")


def _validate_call(call: scan_results_pb2.GapicCall) -> None:
  """Validates a single GapicCall, raising ValidationError if invalid."""
  if not call.fullname:
    _fail(call, "fullname is required")
  _validate_source_location(call)
  if call.HasField("client_fullname") and not call.client_fullname:
    _fail(call, "client_fullname must be non-empty when set")
  if call.HasField("credentials") and not call.credentials.source:
    _fail(call, "credentials.source is required")


def _validate_agent(agent: scan_results_pb2.AdkAgent) -> None:
  """Validates a single AdkAgent, raising ValidationError if invalid."""
  if not agent.agent_class:
    _fail(agent, "agent_class is required")
  _validate_source_location(agent)


def _validate_toolset(toolset: scan_results_pb2.McpToolset) -> None:
  """Validates a single McpToolset, raising ValidationError if invalid."""
  if not toolset.url:
    _fail(toolset, "url is required")
  parsed_url = parse.urlparse(toolset.url)
  if not parsed_url.scheme or not parsed_url.netloc:
    _fail(toolset, "url must be absolute")
  if parsed_url.path in ("", "/"):
    _fail(toolset, "url must include a toolset path")
  if not all(tool_filter.strip() for tool_filter in toolset.tool_filters):
    _fail(toolset, "tool_filters must not contain empty names")
  _validate_source_location(toolset)


def validate(results: scan_results_pb2.ScanResults) -> None:
  """Validates ScanResults, raising ValidationError on the first bad finding."""
  for call in results.gapic_calls:
    _validate_call(call)
  for agent in results.adk_agents:
    _validate_agent(agent)
  for toolset in results.mcp_toolsets:
    _validate_toolset(toolset)
