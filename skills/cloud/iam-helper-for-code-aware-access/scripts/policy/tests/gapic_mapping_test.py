import shutil
import tempfile

from absl.testing import absltest
from fakes import policyassist
from policyassist import cache
from policyassist import gapic_mapping


class PermissionsMappingClientTest(absltest.TestCase):

  def setUp(self):
    super().setUp()
    self.fake = policyassist.FakePolicyAssistSession()
    self.fake.client_method_mappings = (
        policyassist.load_client_method_mappings()
    )
    base_dir = tempfile.mkdtemp()
    self.addCleanup(shutil.rmtree, base_dir, ignore_errors=True)
    self.client = gapic_mapping.PermissionsMappingClient(
        cloud_project_id="my-project",
        items_cache=cache.Cache(system="mappings", base_dir=base_dir),
        session=self.fake,
    )

  def test_fetch_all_permissions(self):
    result = self.client.fetch_all_permissions()

    self.assertEqual(
        {fqn: m.permissions for fqn, m in result.items()},
        {
            m["methodFqn"]: m["permissions"]
            for m in policyassist.load_client_method_mappings()
        },
    )
    (request,) = self.fake.requests
    self.assertEqual(
        request.url,
        "https://policyassist.googleapis.com/v1:fetchClientMethodPermissions",
    )

  def test_fetch_all_permissions_uses_cache(self):
    first = self.client.fetch_all_permissions()

    second = self.client.fetch_all_permissions()

    self.assertEqual(second, first)
    self.assertEqual(
        [r.params for r in self.fake.requests],
        [{}, {"etag": self.fake.server_etag}],
    )


if __name__ == "__main__":
  absltest.main()
