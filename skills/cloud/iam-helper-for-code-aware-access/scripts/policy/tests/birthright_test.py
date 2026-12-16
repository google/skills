from absl.testing import absltest
from absl.testing import parameterized
from generation import birthright

_SA = "serviceAccount:sa@my-project.iam.gserviceaccount.com"


class RolesTest(parameterized.TestCase):

  @parameterized.named_parameters(
      (
          "cloud_run",
          birthright.Runtime.CLOUD_RUN,
          _SA,
          (
              "roles/cloudtrace.agent",
              "roles/logging.logWriter",
              "roles/monitoring.metricWriter",
          ),
      ),
      (
          "gke",
          birthright.Runtime.GKE,
          _SA,
          (),
      ),
      (
          "agent_runtime",
          birthright.Runtime.AGENT_RUNTIME,
          "principal://agents.global.proj-123.system.id.goog/resources/x",
          (),
      ),
      ("user", birthright.Runtime.CLOUD_RUN, "user:alice@example.com", ()),
      (
          "workload_identity",
          birthright.Runtime.CLOUD_RUN,
          "principal://iam.googleapis.com/projects/123/locations/global/workloadIdentityPools/pool/subject/workload",
          (
              "roles/cloudtrace.agent",
              "roles/logging.logWriter",
              "roles/monitoring.metricWriter",
          ),
      ),
      (
          "workforce_user",
          birthright.Runtime.CLOUD_RUN,
          "principal://iam.googleapis.com/locations/global/workforcePools/pool/subject/alice",
          (),
      ),
      (
          "service_agent",
          birthright.Runtime.CLOUD_RUN,
          "serviceAccount:service-123@serverless-robot-prod.iam.gserviceaccount.com",
          (),
      ),
      (
          "legacy_service_agent",
          birthright.Runtime.CLOUD_RUN,
          "serviceAccount:123@cloudservices.gserviceaccount.com",
          (),
      ),
      ("no_runtime", None, _SA, ()),
  )
  def test_roles(self, runtime, principal, expected):
    self.assertEqual(birthright.roles(runtime, principal), expected)


if __name__ == "__main__":
  absltest.main()
