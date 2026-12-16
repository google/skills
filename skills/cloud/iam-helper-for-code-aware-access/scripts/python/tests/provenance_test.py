import unittest

from scan_results_proto import scan_results_pb2
from static_analysis.detectors import provenance


class ProvenanceTest(unittest.TestCase):

  def test_classify_provenance_by_fqn(self):
    self.assertEqual(
        provenance.classify_provenance(
            "",
            "google.oauth2.service_account.Credentials."
            "from_service_account_file",
        ),
        scan_results_pb2.PROVENANCE_SA_EXPLICIT,
    )
    self.assertEqual(
        provenance.classify_provenance("", "google.auth.default"),
        scan_results_pb2.PROVENANCE_SA_DEFAULT,
    )
    self.assertEqual(
        provenance.classify_provenance(
            "", "google.auth.compute_engine.Credentials"
        ),
        scan_results_pb2.PROVENANCE_SA_DEFAULT,
    )
    self.assertEqual(
        provenance.classify_provenance(
            "", "google.auth.impersonated_credentials.Credentials"
        ),
        scan_results_pb2.PROVENANCE_IMPERSONATION,
    )

  def test_classify_provenance_by_source(self):
    self.assertEqual(
        provenance.classify_provenance(
            "service_account.Credentials.from_service_account_file('key.json')"
        ),
        scan_results_pb2.PROVENANCE_SA_EXPLICIT,
    )
    self.assertEqual(
        provenance.classify_provenance("google.auth.default()"),
        scan_results_pb2.PROVENANCE_SA_DEFAULT,
    )

  def test_classify_provenance_default_special_boundary(self):
    # "default" should only match if it relates to google.auth/auth.default
    self.assertEqual(
        provenance.classify_provenance("default()"),
        scan_results_pb2.PROVENANCE_UNKNOWN,
    )
    self.assertEqual(
        provenance.classify_provenance("google.auth.default()"),
        scan_results_pb2.PROVENANCE_SA_DEFAULT,
    )
    self.assertEqual(
        provenance.classify_provenance("auth.default()"),
        scan_results_pb2.PROVENANCE_SA_DEFAULT,
    )

  def test_credentials_maps_identity(self):
    self.assertEqual(
        provenance.credentials("f()", scan_results_pb2.PROVENANCE_OAUTH_USER),
        scan_results_pb2.Credentials(
            source="f()",
            provenance=scan_results_pb2.PROVENANCE_OAUTH_USER,
            identity=scan_results_pb2.IDENTITY_USER,
        ),
    )

  def test_implicit(self):
    self.assertEqual(
        provenance.implicit(),
        scan_results_pb2.Credentials(
            source="default/implicit",
            provenance=scan_results_pb2.PROVENANCE_IMPLICIT,
            identity=scan_results_pb2.IDENTITY_APP,
        ),
    )


if __name__ == "__main__":
  unittest.main()
