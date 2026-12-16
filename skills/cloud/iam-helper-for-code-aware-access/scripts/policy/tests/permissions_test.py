import unittest

from absl.testing import parameterized
from fakes import policyassist
from generation import permissions
from generation import status
from policyassist import gapic_mapping
from policyassist import mcp_mapping
from scan_results_proto import scan_results_pb2


def _create_dummy_mappings() -> dict[str, gapic_mapping.PermissionsMapping]:
  return {
      "google.cloud.storage.Client.create_bucket": (
          gapic_mapping.PermissionsMapping(
              fqn="google.cloud.storage.Client.create_bucket",
              permissions=[],
          )
      ),
      "google.cloud.pubsub_v1.PublisherClient.publish": (
          gapic_mapping.PermissionsMapping(
              fqn="google.cloud.pubsub_v1.PublisherClient.publish",
              permissions=["pubsub.topics.publish"],
          )
      ),
  }


def _load_mcp_mappings() -> dict[str, mcp_mapping.McpServerMapping]:
  """Returns host -> server mapping for the fake's MCP fixture."""
  mappings = {}
  for data in policyassist.load_mcp_server_mappings():
    server = mcp_mapping.McpServerMapping.model_validate(data)
    for host in server.host_names:
      mappings[host] = server
  return mappings


def _toolset(url: str, *tool_filters: str) -> scan_results_pb2.McpToolset:
  return scan_results_pb2.McpToolset(url=url, tool_filters=tool_filters)


class TestPermissions(parameterized.TestCase):

  def test_fqn_to_permission_matches_remote_mapping(self):
    dummy_mappings = _create_dummy_mappings()

    self.assertEqual(
        permissions.fqn_to_permission(
            "google.cloud.storage.Client.create_bucket",
            dummy_mappings,
        ),
        permissions.PermissionLookupResult(
            status=status.LookupStatus.OK, permissions=[]
        ),
    )
    self.assertEqual(
        permissions.fqn_to_permission(
            "google.cloud.pubsub_v1.PublisherClient.publish",
            dummy_mappings,
        ),
        permissions.PermissionLookupResult(
            status=status.LookupStatus.OK, permissions=["pubsub.topics.publish"]
        ),
    )

  @parameterized.parameters(
      "google.cloud.storage.Client.unknown_method",
      # ADK agents are reported separately by the scanner, not mapped by FQN.
      "google.adk.agents.llm_agent.LlmAgent",
  )
  def test_fqn_to_permission_not_found(self, fqn: str):
    dummy_mappings = _create_dummy_mappings()
    self.assertEqual(
        permissions.fqn_to_permission(fqn, dummy_mappings),
        permissions.PermissionLookupResult(
            status=status.LookupStatus.NOT_FOUND, permissions=[]
        ),
    )

  def test_agent_to_permission_returns_base_agent_permissions(self):
    agent = scan_results_pb2.AdkAgent(
        agent_class="google.adk.agents.llm_agent.LlmAgent"
    )
    result = permissions.agent_to_permission(agent)
    self.assertEqual(result.status, status.LookupStatus.OK)
    self.assertCountEqual(
        result.permissions,
        ["aiplatform.endpoints.predict"],
    )

  def test_toolset_to_permissions_all_tools_of_toolset(self):
    self.assertEqual(
        permissions.toolset_to_permissions(
            _toolset("https://aiplatform.googleapis.com/mcp/predict"),
            _load_mcp_mappings(),
        ),
        permissions.PermissionLookupResult(
            status=status.LookupStatus.OK,
            permissions=["aiplatform.endpoints.predict"],
        ),
    )

  def test_toolset_to_permissions_tool_filters(self):
    self.assertEqual(
        permissions.toolset_to_permissions(
            _toolset(
                "https://logging.googleapis.com/mcp", "get_bucket", "get_view"
            ),
            _load_mcp_mappings(),
        ),
        permissions.PermissionLookupResult(
            status=status.LookupStatus.OK,
            permissions=["logging.buckets.get", "logging.views.get"],
        ),
    )

  def test_toolset_to_permissions_filtered_tool_not_in_toolset(self):
    # `predict` is in /mcp/predict, not /mcp/models.
    self.assertEqual(
        permissions.toolset_to_permissions(
            _toolset(
                "https://aiplatform.googleapis.com/mcp/models",
                "get_model",
                "predict",
            ),
            _load_mcp_mappings(),
        ),
        permissions.PermissionLookupResult(
            status=status.LookupStatus.PARTIAL,
            permissions=["aiplatform.models.get"],
        ),
    )

  def test_toolset_to_permissions_tool_without_permissions(self):
    self.assertEqual(
        permissions.toolset_to_permissions(
            _toolset("https://bigquery.googleapis.com/mcp", "execute_sql"),
            _load_mcp_mappings(),
        ),
        permissions.PermissionLookupResult(
            status=status.LookupStatus.OK, permissions=[]
        ),
    )

  @parameterized.named_parameters(
      (
          "regional_host",
          "https://us-central1-aiplatform.googleapis.com/mcp/predict",
      ),
      ("trailing_slash", "https://aiplatform.googleapis.com/mcp/predict/"),
  )
  def test_toolset_to_permissions_url_variants_match(self, url: str):
    self.assertEqual(
        permissions.toolset_to_permissions(
            _toolset(url, "predict"), _load_mcp_mappings()
        ),
        permissions.PermissionLookupResult(
            status=status.LookupStatus.OK,
            permissions=["aiplatform.endpoints.predict"],
        ),
    )

  @parameterized.named_parameters(
      ("unknown_host", "https://unknown.googleapis.com/mcp"),
      ("unknown_path", "https://aiplatform.googleapis.com/mcp/unknown"),
  )
  def test_toolset_to_permissions_unknown_toolset(self, url: str):
    self.assertEqual(
        permissions.toolset_to_permissions(_toolset(url), _load_mcp_mappings()),
        permissions.PermissionLookupResult(
            status=status.LookupStatus.NOT_FOUND, permissions=[]
        ),
    )


if __name__ == "__main__":
  unittest.main()
