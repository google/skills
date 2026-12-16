"""Unit tests for the GAPIC detector utils.py."""

import unittest

from absl.testing import parameterized
from static_analysis.detectors.gapic import utils


class TestGapicUtils(parameterized.TestCase):

  @parameterized.parameters(
      ("google.cloud", True),
      ("google.cloud.storage.Client", True),
      ("google.cloud.storage.Client.list_buckets", True),
      ("google.pubsub_v1.PublisherClient", True),
      ("vertexai.generative_models.GenerativeModel", True),
      ("google.cloudhelpers.module", False),
      ("logging.Logger", False),
      ("", False),
      (None, False),
  )
  def test_in_gapic_package(self, fqn, expected):
    self.assertEqual(utils.in_gapic_package(fqn), expected)

  @parameterized.parameters(
      "google.cloud.storage",
      "google.cloud.storage.Client.create_bucket",
      "google.cloud.batch_v1.BatchServiceAsyncClient.get_job",
      "google.cloud.storage.bucket.Bucket.create",
      "google.cloud.pubsub.serialize",
      "google.genai.models",
      "vertexai.preview",
      "google.pubsub_v1.PublisherClient.publish",
  )
  def test_is_relevant_fqn_relevant(self, fqn):
    self.assertTrue(utils.is_relevant_fqn(fqn))

  @parameterized.parameters(
      # Proto message helpers.
      "google.cloud.storage.types.Bucket.to_dict",
      "google.cloud.storage.types.Bucket.from_dict",
      # Constructors.
      "google.cloud.storage.Client.__init__",
      "google.cloud.storage.Client.create_bucket.__init__",
      # Bare constructors.
      "google.cloud.storage.Client",
      "google.cloud.aiplatform.jobs.CustomJob",
      "google.cloud.exceptions.GoogleCloudError",
      "google.cloud.exceptions.Google_Service",
      "google.cloud.bigquery.table._EmptyRowIterator",
      "google.pubsub_v1.PublisherClient",
      # Private methods.
      "google.cloud.storage.Client._connection",
      "google.cloud.storage.bucket.Bucket._patch_property",
      # FQNs outside the expected import roots.
      "google.auth",
      "google.cloudhelpers.module",
      "os.path",
      "random.module",
      "other.google.genai",
      "google.adk.some_module",
      "google.adk.agents.LlmAgent",
      "",
      None,
  )
  def test_is_relevant_fqn_not_relevant(self, fqn):
    self.assertFalse(utils.is_relevant_fqn(fqn))

  def test_clean_gapic_fqn(self):
    self.assertEqual(
        utils.clean_gapic_fqn(
            "google.cloud.container_v1.services.cluster_manager."
            "client.ClusterManagerClient"
        ),
        "google.cloud.container_v1.ClusterManagerClient",
    )
    self.assertEqual(
        utils.clean_gapic_fqn(
            "google.cloud.batch_v1.services.batch_service."
            "async_client.BatchServiceAsyncClient.get_job"
        ),
        "google.cloud.batch_v1.BatchServiceAsyncClient.get_job",
    )
    self.assertEqual(
        utils.clean_gapic_fqn("some.client.Client"),
        "some.Client",
    )
    self.assertEqual(
        utils.clean_gapic_fqn("foo.bar.baz"),
        "foo.bar.baz",
    )


if __name__ == "__main__":
  unittest.main()
