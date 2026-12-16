"""Minimal in-memory fake of the PolicyAssist REST API for tests."""

import dataclasses
import enum
import json as json_lib
import pathlib
from typing import Any
import urllib.parse

_CLIENT_METHOD_MAPPINGS_FIXTURE = (
    pathlib.Path(__file__).parent / "client_method_mappings.json"
)
_MCP_SERVER_MAPPINGS_FIXTURE = (
    pathlib.Path(__file__).parent / "mcp_server_mappings.json"
)


class PolicyAssistFakeError(Exception):
  """Base exception for PolicyAssist fakes."""


class _Endpoint(enum.StrEnum):
  """PolicyAssist custom methods (the `:<method>` suffix of the URL path)."""

  CLIENT_METHODS = "fetchClientMethodPermissions"
  MCP_TOOLS = "fetchMcpToolPermissions"
  RESOLVE_ROLES = "resolveIamRoles"


def load_client_method_mappings(
    path: pathlib.Path = _CLIENT_METHOD_MAPPINGS_FIXTURE,
) -> list[dict[str, Any]]:
  """Loads the `methodMappings` items of a fixture in REST wire format."""
  with open(path, encoding="utf-8") as f:
    return json_lib.load(f)["methodMappings"]


def load_mcp_server_mappings(
    path: pathlib.Path = _MCP_SERVER_MAPPINGS_FIXTURE,
) -> list[dict[str, Any]]:
  """Loads the `serverMappings` items of a fixture in REST wire format."""
  with open(path, encoding="utf-8") as f:
    return json_lib.load(f)["serverMappings"]


@dataclasses.dataclass(frozen=True)
class Request:
  """A request recorded by the fake."""

  method: str
  url: str
  headers: dict[str, str]
  params: dict[str, str]
  json: Any


@dataclasses.dataclass(frozen=True)
class FakeResponse:
  """The subset of `requests.Response` the PolicyAssist clients use."""

  status_code: int
  body: Any = None
  text: str = ""

  def json(self) -> Any:
    return self.body


class FakePolicyAssistSession:
  """Serves configured mappings and resolved roles.

  Attributes:
    client_method_mappings: List of client method mappings to serve.
    mcp_server_mappings: List of MCP server mappings to serve.
    server_etag: Preferred etag that the server will return for new requests.
    retained_etags: Older etags retained to serve in-flight pagination or
      trigger a refresh on page 1 without returning 404.
    page_size: Number of mappings to return per page.
    resolve_roles_responses: List of responses to serve, in order.
    error_response: If set, the response to return for all requests.
    requests: List of requests made to the fake.
  """

  def __init__(self):
    self.client_method_mappings: list[dict[str, Any]] = []
    self.mcp_server_mappings: list[dict[str, Any]] = []
    self.server_etag = "fake-etag"
    self.retained_etags: set[str] = set()
    self.page_size = 0
    self.resolve_roles_responses: list[dict[str, Any]] = []
    self.error_response: FakeResponse | None = None
    self.requests: list[Request] = []
    self._routes = {
        ("GET", _Endpoint.CLIENT_METHODS): self._fetch_client_method_mappings,
        ("GET", _Endpoint.MCP_TOOLS): self._fetch_mcp_server_mappings,
        ("POST", _Endpoint.RESOLVE_ROLES): self._resolve_roles,
    }

  def get(self, url, headers=None, params=None, timeout=None) -> FakeResponse:
    """HTTP GET request against the fake PolicyAssist API."""
    del timeout  # Unused.
    return self._handle(
        Request("GET", url, dict(headers or {}), dict(params or {}), None)
    )

  def post(self, url, headers=None, json=None, timeout=None) -> FakeResponse:
    """HTTP POST request against the fake PolicyAssist API."""
    del timeout  # Unused.
    return self._handle(Request("POST", url, dict(headers or {}), {}, json))

  def _handle(self, request: Request) -> FakeResponse:
    """Records the request and routes it on (HTTP method, endpoint)."""
    self.requests.append(request)
    # Endpoints are custom methods: the path ends in `:<endpoint>`.
    endpoint = urllib.parse.urlsplit(request.url).path.rpartition(":")[2]
    handler = self._routes.get((request.method, endpoint))
    if handler is None:
      raise PolicyAssistFakeError(f"No route {request.method} : {request.url}")
    return self.error_response or handler(request)

  def _fetch_client_method_mappings(self, request: Request) -> FakeResponse:
    """Handles GET fetchClientMethodPermissions."""
    return self._paginate(
        request, self.client_method_mappings, "methodMappings"
    )

  def _fetch_mcp_server_mappings(self, request: Request) -> FakeResponse:
    """Handles GET fetchMcpToolPermissions."""
    return self._paginate(request, self.mcp_server_mappings, "serverMappings")

  def _resolve_roles(self, request: Request) -> FakeResponse:
    """Handles POST resolveIamRoles."""
    if not self.resolve_roles_responses:
      raise PolicyAssistFakeError(f"No responses left for {request.json}")
    return FakeResponse(200, self.resolve_roles_responses.pop(0))

  def _paginate(
      self, request: Request, items: list[dict[str, Any]], items_key: str
  ) -> FakeResponse:
    """Serves one page of etag-versioned mapping items."""
    params = request.params
    req_etag = params.get("etag")
    page_token = params.get("pageToken")

    if (
        req_etag
        and req_etag != self.server_etag
        and req_etag not in self.retained_etags
    ):
      return FakeResponse(404, text=f'dataset etag "{req_etag}" not found')

    # If etag is current on page 1, send no items.
    # 200 is non-standard, but is what is returned by the real server.
    if not page_token and req_etag == self.server_etag:
      return FakeResponse(200, {"etag": self.server_etag})

    response_etag = (
        req_etag if (page_token and req_etag) else self.server_etag
    )
    start = int(page_token or 0)
    end = start + self.page_size if self.page_size else len(items)
    body = {items_key: items[start:end], "etag": response_etag}
    if end < len(items):
      body["nextPageToken"] = str(end)
    return FakeResponse(200, body)
