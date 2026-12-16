"""Permission lookup status of a scanner result item."""

import enum

import pydantic
from scan_results_proto import scan_results_pb2

_ScannerResultTypes = (
    scan_results_pb2.GapicCall
    | scan_results_pb2.AdkAgent
    | scan_results_pb2.McpToolset
)


class LookupStatus(enum.StrEnum):
  """The status of a permission lookup."""

  # The item was found in the mapping (but may have no permissions).
  OK = "OK"
  # Not found in the mapping. The scanner result or mappings are incorrect.
  NOT_FOUND = "NOT_FOUND"
  # Partial result was returned and will be used, e.g. tool filters not in maps.
  PARTIAL = "PARTIAL"


class PrincipalStatus(enum.StrEnum):
  """The status of principal resolution for a scanner result item."""

  OK = "OK"
  UNKNOWN = "UNKNOWN"
  UNSUPPORTED = "UNSUPPORTED"


class Status(pydantic.BaseModel):
  """The permission lookup status of a single scanner result item."""

  model_config = pydantic.ConfigDict(frozen=True)

  # Where the item was found, as `<file path>:<line>`.
  reference: str
  # The GAPIC method FQN, ADK agent class, or MCP toolset URL.
  identifier: str
  # The status of the permission lookup.
  status: LookupStatus
  # The status of the principal resolution.
  principal_status: PrincipalStatus = PrincipalStatus.OK
  # The principal the item is bound to, e.g. `{{UNKNOWN OAUTH USER}}`.
  principal: str = ""


class StatusList(pydantic.RootModel[list[Status]]):
  """The statuses of every scanner result item."""

  root: list[Status] = []

  def add(
      self,
      item: _ScannerResultTypes,
      lookup_status: LookupStatus,
      principal_status: PrincipalStatus = PrincipalStatus.OK,
      principal: str = "",
  ) -> None:
    """Adds the status of a scanner result item."""
    if isinstance(item, scan_results_pb2.GapicCall):
      identifier = item.fullname
    elif isinstance(item, scan_results_pb2.AdkAgent):
      identifier = item.agent_class
    elif isinstance(item, scan_results_pb2.McpToolset):
      identifier = item.url
    else:
      raise ValueError(f"Unexpected item type: {type(item)}")

    location = item.source_location
    self.root.append(
        Status(
            reference=f"{location.file_path}:{location.line}",
            identifier=identifier,
            status=lookup_status,
            principal_status=principal_status,
            principal=principal,
        )
    )

  def with_status(
      self, *by_type: LookupStatus | PrincipalStatus
  ) -> "StatusList":
    """Returns the statuses matching any of `by_type` (all if none given)."""
    if not by_type:
      return StatusList(list(self.root))
    matches = []
    for s in self.root:
      if s.status in by_type or s.principal_status in by_type:
        matches.append(s)
    return StatusList(matches)
