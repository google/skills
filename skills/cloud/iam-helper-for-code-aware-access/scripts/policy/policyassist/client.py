"""Base client for the PolicyAssist API."""

from collections.abc import Mapping
from typing import Any
from typing import ClassVar

import backoff
import google.auth
from google.auth import exceptions as auth_exceptions
import google.auth.transport.requests
import pydantic
from pydantic import alias_generators
import requests

DEFAULT_URL = "https://policyassist.googleapis.com/v1"

# https://developers.google.com/identity/protocols/oauth2/scopes#policyassist
_POLICY_ASSIST_API_SCOPE = "https://www.googleapis.com/auth/policyassist"
_DEFAULT_TIMEOUT = 15  # Seconds.
_RATE_LIMIT_BACKOFF_FACTOR = 5  # Seconds.


class PolicyAssistError(Exception):
  """Raised when a PolicyAssist API call fails."""

  # How to fix the failure, appended to the message.
  HINT: ClassVar[str] = ""

  def __init__(self, message: str, *, status_code: int | None = None):
    """Initializes the error."""
    super().__init__(f"{message}\nHint: {self.HINT}" if self.HINT else message)
    self.status_code = status_code


class PolicyAssistAuthError(PolicyAssistError):
  """Raised when Application Default Credentials are missing or expired."""

  HINT = "Run `gcloud auth application-default login`."


class PolicyAssistRequestError(PolicyAssistError):
  """Raised when a request is rejected, e.g. for the projects it uses."""

  HINT = (
      "Check the quota project (`gcloud auth application-default"
      " set-quota-project`) and the project of the request (`gcloud config set"
      " project`)."
  )


class PolicyAssistRateLimitError(PolicyAssistError):
  """Raised when the PolicyAssist API returns a 429 response."""

  HINT = "Resource exhausted. Try again later."


class PolicyAssistUnavailableError(PolicyAssistError):
  """Raised when the PolicyAssist API is unavailable."""

  HINT = "Try again later."


def default_session(
    quota_project: str | None = None,
) -> google.auth.transport.requests.AuthorizedSession:
  """Returns a session authorized with Application Default Credentials.

  The credentials are refreshed immediately instead of lazily on the first
  request.

  Args:
    quota_project: The project to bill API requests to. Defaults to the quota
      project of the credentials, if any.

  Raises:
    PolicyAssistAuthError: If the credentials cannot be fetched or refreshed.
  """
  try:
    creds, _ = google.auth.default(scopes=[_POLICY_ASSIST_API_SCOPE])
    if quota_project:
      creds = creds.with_quota_project(quota_project)
    creds.refresh(google.auth.transport.requests.Request())
  except auth_exceptions.GoogleAuthError as e:
    raise PolicyAssistAuthError(
        f"GCP Application Default Credentials are missing or expired: {e}"
    ) from e
  return google.auth.transport.requests.AuthorizedSession(creds)


def default_project() -> str | None:
  """Returns the project of Application Default Credentials, if any."""
  try:
    _, project = google.auth.default(scopes=[_POLICY_ASSIST_API_SCOPE])
  except auth_exceptions.GoogleAuthError:
    return None
  return project


class ApiModel(pydantic.BaseModel):
  """Base for immutable PolicyAssist API messages."""

  model_config = pydantic.ConfigDict(
      frozen=True,
      validate_by_name=True,
      alias_generator=alias_generators.to_camel,
  )


class PolicyAssistClient:
  """Sends typed requests to the PolicyAssist REST API."""

  def __init__(
      self,
      cloud_project_id: str,
      policyassist_url: str = DEFAULT_URL,
      session: requests.Session | None = None,
  ):
    """Initializes the client.

    Args:
      cloud_project_id: The project of requests that need one, with or without
        the `projects/` prefix.
      policyassist_url: PolicyAssist API base url (ending in version path).
      session: The HTTP session for API requests. Defaults to a session
        authorized with Application Default Credentials, which also determine
        the quota project.
    """
    self._cloud_project_id = cloud_project_id.removeprefix("projects/")
    self._base_url = policyassist_url.rstrip("/")
    self._session = session or default_session()

  def _get[R: pydantic.BaseModel](
      self,
      path: str,
      response_type: type[R],
      params: Mapping[str, str] | None = None,
      timeout: float = _DEFAULT_TIMEOUT,
  ) -> R:
    """Sends a GET request for `<base url><path>`."""
    response = self._session.get(
        f"{self._base_url}{path}",
        headers=self._headers(),
        params=dict(params or {}),
        timeout=timeout,
    )
    return self._parse(response, response_type)

  # Vertex quota refills in ~5s buckets, so start the backoff there.
  @backoff.on_exception(
      backoff.expo,
      PolicyAssistRateLimitError,
      max_tries=3,
      factor=_RATE_LIMIT_BACKOFF_FACTOR,
  )
  def _post[R: pydantic.BaseModel](
      self,
      path: str,
      body: Mapping[str, Any],
      response_type: type[R],
      timeout: float = _DEFAULT_TIMEOUT,
  ) -> R:
    """Sends a POST request with a JSON body for `<base url><path>`."""
    response = self._session.post(
        f"{self._base_url}{path}",
        headers=self._headers(),
        json=dict(body),
        timeout=timeout,
    )
    return self._parse(response, response_type)

  def _headers(self) -> dict[str, str]:
    return {"Content-Type": "application/json"}

  def _parse[R: pydantic.BaseModel](
      self, response: requests.Response, response_type: type[R]
  ) -> R:
    """Parses the response into the given type."""
    if response.status_code != 200:
      match response.status_code:
        case 400 | 401 | 403:
          error = PolicyAssistRequestError
        case 429:
          error = PolicyAssistRateLimitError
        case code if code >= 500:
          error = PolicyAssistUnavailableError
        case _:
          error = PolicyAssistError
      raise error(
          f"PolicyAssist API Error {response.status_code}: {response.text}",
          status_code=response.status_code,
      )
    try:
      return response_type.model_validate(response.json())
    except ValueError as e:
      raise PolicyAssistError(f"Malformed PolicyAssist response: {e}") from e
