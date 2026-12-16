import unittest

from absl.testing import parameterized
from generation import resolver
from generation import status
from scan_results_proto import scan_results_pb2


class TestResolver(parameterized.TestCase):

  def setUp(self):
    super().setUp()
    self.res = resolver.Resolver(
        default_principal="sa@project.iam.gserviceaccount.com",
        project_id="my-proj",
    )

  @parameterized.named_parameters(
      (
          "unspecified",
          scan_results_pb2.Credentials(),
          resolver.PrincipalResult(
              "serviceAccount:sa@project.iam.gserviceaccount.com",
              status.PrincipalStatus.OK,
          ),
      ),
      (
          "sa_default",
          scan_results_pb2.Credentials(
              provenance=scan_results_pb2.PROVENANCE_SA_DEFAULT
          ),
          resolver.PrincipalResult(
              "serviceAccount:sa@project.iam.gserviceaccount.com",
              status.PrincipalStatus.OK,
          ),
      ),
      (
          "implicit",
          scan_results_pb2.Credentials(
              provenance=scan_results_pb2.PROVENANCE_IMPLICIT
          ),
          resolver.PrincipalResult(
              "serviceAccount:sa@project.iam.gserviceaccount.com",
              status.PrincipalStatus.OK,
          ),
      ),
      (
          "oauth_user",
          scan_results_pb2.Credentials(
              provenance=scan_results_pb2.PROVENANCE_OAUTH_USER
          ),
          resolver.PrincipalResult(
              "{{UNKNOWN OAUTH USER}}", status.PrincipalStatus.UNKNOWN
          ),
      ),
      (
          "oauth_flow",
          scan_results_pb2.Credentials(
              provenance=scan_results_pb2.PROVENANCE_OAUTH_FLOW
          ),
          resolver.PrincipalResult(
              "{{UNKNOWN OAUTH USER}}", status.PrincipalStatus.UNKNOWN
          ),
      ),
      (
          "dwd",
          scan_results_pb2.Credentials(
              provenance=scan_results_pb2.PROVENANCE_DWD
          ),
          resolver.PrincipalResult("", status.PrincipalStatus.UNSUPPORTED),
      ),
      (
          "impersonation_with_target",
          scan_results_pb2.Credentials(
              provenance=scan_results_pb2.PROVENANCE_IMPERSONATION,
              source="target_principal='test@project.iam.gserviceaccount.com'",
          ),
          resolver.PrincipalResult(
              "serviceAccount:test@project.iam.gserviceaccount.com",
              status.PrincipalStatus.OK,
          ),
      ),
      (
          "impersonation_without_target",
          scan_results_pb2.Credentials(
              provenance=scan_results_pb2.PROVENANCE_IMPERSONATION,
              source="impersonated_credentials()",
          ),
          resolver.PrincipalResult(
              "{{UNKNOWN SERVICE ACCOUNT}}", status.PrincipalStatus.UNKNOWN
          ),
      ),
      (
          "sa_explicit",
          scan_results_pb2.Credentials(
              provenance=scan_results_pb2.PROVENANCE_SA_EXPLICIT
          ),
          resolver.PrincipalResult(
              "{{UNKNOWN EXPLICIT SERVICE ACCOUNT}}",
              status.PrincipalStatus.UNKNOWN,
          ),
      ),
      (
          "unknown",
          scan_results_pb2.Credentials(
              provenance=scan_results_pb2.PROVENANCE_UNKNOWN
          ),
          resolver.PrincipalResult(
              "serviceAccount:sa@project.iam.gserviceaccount.com",
              status.PrincipalStatus.OK,
          ),
      ),
  )
  def test_resolve_principal(
      self,
      credentials: scan_results_pb2.Credentials,
      expected: resolver.PrincipalResult,
  ):
    self.assertEqual(self.res.resolve_principal(credentials), expected)

  def test_resolve_principal_unexpected_provenance_raises(self):
    with self.assertRaises(ValueError):
      self.res.resolve_principal(scan_results_pb2.Credentials(provenance=99))

  def test_resolve_principal_without_default_principal_raises(self):
    res = resolver.Resolver(default_principal=None, project_id="my-proj")
    with self.assertRaises(ValueError):
      res.resolve_principal(scan_results_pb2.Credentials())

  def test_resolve_principal_without_default_principal_non_default(self):
    res = resolver.Resolver(default_principal=None, project_id="my-proj")
    self.assertEqual(
        res.resolve_principal(
            scan_results_pb2.Credentials(
                provenance=scan_results_pb2.PROVENANCE_OAUTH_USER
            )
        ),
        resolver.PrincipalResult(
            "{{UNKNOWN OAUTH USER}}", status.PrincipalStatus.UNKNOWN
        ),
    )

  def test_resolve_agent_principal_without_default_principal_raises(self):
    res = resolver.Resolver(default_principal=None, project_id="my-proj")
    with self.assertRaises(ValueError):
      res.resolve_agent_principal(scan_results_pb2.AdkAgent())

  def test_init_project_id_with_projects_prefix_raises(self):
    with self.assertRaises(ValueError):
      resolver.Resolver(
          default_principal="sa@project.iam.gserviceaccount.com",
          project_id="projects/my-proj",
      )

  @parameterized.parameters(
      "vertexai.preview.reasoning_engines.ReasoningEngine.create",
      "aiplatform.reasoningEngines.predict",
      "google.cloud.storage.Client.get_bucket",
  )
  def test_resolve_attachment_point(self, fqn: str):
    self.assertEqual(
        self.res.resolve_attachment_point(
            scan_results_pb2.GapicCall(fullname=fqn)
        ),
        "projects/my-proj",
    )

  def test_resolve_agent_principal(self):
    self.assertEqual(
        self.res.resolve_agent_principal(scan_results_pb2.AdkAgent()),
        resolver.PrincipalResult(
            "serviceAccount:sa@project.iam.gserviceaccount.com",
            status.PrincipalStatus.OK,
        ),
    )

  @parameterized.parameters(
      (
          "sa@p.iam.gserviceaccount.com",
          "serviceAccount:sa@p.iam.gserviceaccount.com",
      ),
      (
          "1-compute@developer.gserviceaccount.com",
          "serviceAccount:1-compute@developer.gserviceaccount.com",
      ),
      (
          "serviceAccount:sa@p.iam.gserviceaccount.com",
          "serviceAccount:sa@p.iam.gserviceaccount.com",
      ),
      (
          "user:alice@example.com",
          "user:alice@example.com",
      ),
      (
          "serviceAccount:1-compute@developer.gserviceaccount.com",
          "serviceAccount:1-compute@developer.gserviceaccount.com",
      ),
      (
          "group:team@example.com",
          "group:team@example.com",
      ),
      (
          "domain:example.com",
          "domain:example.com",
      ),
      (
          "principal://iam.googleapis.com/x",
          "principal://iam.googleapis.com/x",
      ),
      (
          "principalSet://iam.googleapis.com/x",
          "principalSet://iam.googleapis.com/x",
      ),
  )
  def test_parse_principal(self, value: str, want: str):
    self.assertEqual(resolver.parse_principal(value), want)

  @parameterized.parameters(
      "alice@example.com",
      "example.com",
      "not a principal",
      "",
  )
  def test_parse_principal_rejects_ambiguous(self, value: str):
    with self.assertRaises(ValueError):
      resolver.parse_principal(value)


if __name__ == "__main__":
  unittest.main()
