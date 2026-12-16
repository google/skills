from unittest import mock

from absl.testing import absltest
from fakes import policyassist
from google.auth import exceptions as auth_exceptions
from policyassist import client

_BASE_URL = "https://policyassist.googleapis.com/v1"


class _Summary(client.ApiModel):
  summary: str = ""


class PolicyAssistClientTest(absltest.TestCase):

  def setUp(self):
    super().setUp()
    self.fake = policyassist.FakePolicyAssistSession()

  def test_get(self):
    pa = client.PolicyAssistClient(
        cloud_project_id="projects/my-project",
        policyassist_url=f"{_BASE_URL}/",
        session=self.fake,
    )

    pa._get(
        ":fetchClientMethodPermissions",
        client.ApiModel,
        params={"pageToken": "1"},
    )

    (request,) = self.fake.requests
    self.assertEqual(request.method, "GET")
    self.assertEqual(request.url, f"{_BASE_URL}:fetchClientMethodPermissions")
    self.assertEqual(request.params, {"pageToken": "1"})
    self.assertEqual(
        request.headers,
        {"Content-Type": "application/json"},
    )

  def test_post(self):
    self.fake.resolve_roles_responses = [{}]
    pa = client.PolicyAssistClient("my-project", session=self.fake)

    pa._post(
        ":resolveIamRoles",
        {"parent": "projects/my-project"},
        client.ApiModel,
    )

    (request,) = self.fake.requests
    self.assertEqual(request.method, "POST")
    self.assertEqual(
        request.url,
        f"{_BASE_URL}:resolveIamRoles",
    )
    self.assertEqual(request.json, {"parent": "projects/my-project"})
    self.assertEqual(
        request.headers,
        {"Content-Type": "application/json"},
    )

  def test_http_error_raises(self):
    self.fake.error_response = policyassist.FakeResponse(403, text="Forbidden")
    pa = client.PolicyAssistClient("my-project", session=self.fake)

    with self.assertRaisesRegex(
        client.PolicyAssistRequestError,
        r"API Error 403: Forbidden\nHint: Check the quota project",
    ) as ctx:
      pa._get(":fetchClientMethodPermissions", client.ApiModel)
    self.assertEqual(ctx.exception.status_code, 403)

  def test_http_error_without_hint_raises(self):
    self.fake.error_response = policyassist.FakeResponse(404, text="Not Found")
    pa = client.PolicyAssistClient("my-project", session=self.fake)

    with self.assertRaisesRegex(
        client.PolicyAssistError, "^PolicyAssist API Error 404: Not Found$"
    ):
      pa._get(":fetchClientMethodPermissions", client.ApiModel)

  def test_malformed_response_raises(self):
    self.fake.resolve_roles_responses = [{"summary": ["not", "a", "str"]}]
    pa = client.PolicyAssistClient("my-project", session=self.fake)

    with self.assertRaisesRegex(
        client.PolicyAssistError, "Malformed PolicyAssist response"
    ):
      pa._post(
          ":resolveIamRoles",
          {},
          _Summary,
      )

  @mock.patch(
      "policyassist.client.google.auth.transport.requests.AuthorizedSession"
  )
  @mock.patch("policyassist.client.google.auth.default")
  def test_default_session(self, mock_auth_default, mock_session_cls):
    mock_creds = mock.MagicMock()
    mock_auth_default.return_value = (mock_creds, "my-project")

    pa = client.PolicyAssistClient(cloud_project_id="my-project")

    mock_auth_default.assert_called_once_with(
        scopes=["https://www.googleapis.com/auth/policyassist"]
    )
    mock_creds.with_quota_project.assert_not_called()
    mock_creds.refresh.assert_called_once()
    mock_session_cls.assert_called_once_with(mock_creds)
    self.assertIs(pa._session, mock_session_cls.return_value)

  @mock.patch(
      "policyassist.client.google.auth.transport.requests.AuthorizedSession"
  )
  @mock.patch("policyassist.client.google.auth.default")
  def test_default_session_quota_project(
      self, mock_auth_default, mock_session_cls
  ):
    mock_creds = mock.MagicMock()
    mock_auth_default.return_value = (mock_creds, "my-project")

    client.default_session(quota_project="quota-project")

    mock_creds.with_quota_project.assert_called_once_with("quota-project")
    quota_creds = mock_creds.with_quota_project.return_value
    quota_creds.refresh.assert_called_once()
    mock_session_cls.assert_called_once_with(quota_creds)

  @mock.patch("policyassist.client.google.auth.default")
  def test_default_session_missing_credentials(self, mock_auth_default):
    mock_auth_default.side_effect = auth_exceptions.DefaultCredentialsError(
        "not found"
    )

    with self.assertRaisesRegex(
        client.PolicyAssistAuthError,
        "not found\nHint: Run `gcloud auth application-default login`",
    ):
      client.default_session()

  @mock.patch("policyassist.client.google.auth.default")
  def test_default_session_expired_credentials(self, mock_auth_default):
    mock_creds = mock.MagicMock()
    mock_creds.refresh.side_effect = auth_exceptions.RefreshError(
        "Reauthentication is needed."
    )
    mock_auth_default.return_value = (mock_creds, "my-project")

    with self.assertRaises(client.PolicyAssistAuthError):
      client.default_session()

  @mock.patch("policyassist.client.google.auth.default")
  def test_default_project(self, mock_auth_default):
    mock_auth_default.return_value = (mock.MagicMock(), "adc-project")

    self.assertEqual(client.default_project(), "adc-project")

  @mock.patch("policyassist.client.google.auth.default")
  def test_default_project_missing_credentials(self, mock_auth_default):
    mock_auth_default.side_effect = auth_exceptions.DefaultCredentialsError(
        "not found"
    )

    self.assertIsNone(client.default_project())

  @mock.patch("time.sleep")
  def test_retry_on_rate_limit_error(self, mock_sleep):
    self.fake.error_response = policyassist.FakeResponse(
        429, text="Too Many Requests"
    )
    pa = client.PolicyAssistClient("my-project", session=self.fake)

    with self.assertRaises(client.PolicyAssistRateLimitError):
      pa._post(
          ":resolveIamRoles",
          {},
          client.ApiModel,
      )
    self.assertLen(self.fake.requests, 3)
    self.assertLen(mock_sleep.call_args_list, 2)


if __name__ == "__main__":
  absltest.main()
