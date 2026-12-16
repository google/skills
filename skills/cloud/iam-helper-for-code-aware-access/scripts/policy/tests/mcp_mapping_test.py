import shutil
import tempfile

from absl.testing import absltest
from fakes import policyassist
from policyassist import cache
from policyassist import mcp_mapping

# Hosts of the servers in the fake's MCP server mappings fixture.
_FIXTURE_HOSTS = (
    "aiplatform.googleapis.com",
    "bigquery.googleapis.com",
    "logging.googleapis.com",
    "us-central1-aiplatform.googleapis.com",
)


class McpServerMappingTest(absltest.TestCase):

  def test_lookups(self):
    server = mcp_mapping.McpServerMapping.model_validate({
        "service": "logging.googleapis.com",
        "hostNames": ["logging.googleapis.com"],
        "toolsets": [{"path": "/mcp/", "tools": ["get_bucket", "get_view"]}],
        "allTools": [
            {"toolName": "get_bucket", "permissions": ["logging.buckets.get"]},
            {"toolName": "get_view"},
        ],
    })

    self.assertEqual(server.tools_by_path, {"/mcp": ["get_bucket", "get_view"]})
    self.assertEqual(
        server.permissions_by_tool,
        {"get_bucket": ["logging.buckets.get"], "get_view": []},
    )


class McpMappingClientTest(absltest.TestCase):

  def setUp(self):
    super().setUp()
    self.fake = policyassist.FakePolicyAssistSession()
    self.fake.mcp_server_mappings = policyassist.load_mcp_server_mappings()
    base_dir = tempfile.mkdtemp()
    self.addCleanup(shutil.rmtree, base_dir, ignore_errors=True)
    self.client = mcp_mapping.McpMappingClient(
        cloud_project_id="my-project",
        items_cache=cache.Cache(
            system="mcp_mappings", base_dir=base_dir, filename="mcp.json"
        ),
        session=self.fake,
    )

  def test_fetch_all_indexes_by_host(self):
    mappings = self.client.fetch_all()

    self.assertCountEqual(mappings, _FIXTURE_HOSTS)
    self.assertEqual(
        mappings["logging.googleapis.com"].permissions_by_tool["get_bucket"],
        ["logging.buckets.get"],
    )
    (request,) = self.fake.requests
    self.assertEqual(
        request.url,
        "https://policyassist.googleapis.com/v1:fetchMcpToolPermissions",
    )

  def test_fetch_all_uses_cache(self):
    first = self.client.fetch_all()

    second = self.client.fetch_all()

    self.assertEqual(second, first)
    self.assertEqual(
        [r.params for r in self.fake.requests],
        [{}, {"etag": self.fake.server_etag}],
    )


if __name__ == "__main__":
  absltest.main()
