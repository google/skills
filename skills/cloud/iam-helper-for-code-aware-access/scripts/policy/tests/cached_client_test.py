import json
import shutil
import tempfile
from unittest import mock

from absl.testing import absltest
from fakes import policyassist
from policyassist import cache
from policyassist import cached_client
from policyassist import client


class _Item(client.ApiModel):
  method_fqn: str
  permissions: list[str] = []


class _ItemsClient(cached_client.CachedPolicyAssistClient[_Item]):
  METHOD = "fetchClientMethodPermissions"
  ITEMS_KEY = "methodMappings"
  ITEM_TYPE = _Item


_ITEMS = [
    {"methodFqn": "a.get", "permissions": ["a.get"]},
    {"methodFqn": "b.list", "permissions": ["b.list"]},
    {"methodFqn": "c.none"},
]


class CachedPolicyAssistClientTest(absltest.TestCase):

  def setUp(self):
    super().setUp()
    self.fake = policyassist.FakePolicyAssistSession()
    self.fake.client_method_mappings = _ITEMS
    base_dir = tempfile.mkdtemp()
    self.addCleanup(shutil.rmtree, base_dir, ignore_errors=True)
    self.cache = cache.Cache(system="items", base_dir=base_dir)

  def _fetch(self) -> list[_Item]:
    return _ItemsClient(
        "my-project", items_cache=self.cache, session=self.fake
    )._fetch_items()

  def test_unexpected_items_raise(self):
    self.fake.client_method_mappings = [{"permissions": "not-a-list"}]

    with self.assertRaisesRegex(client.PolicyAssistError, "Unexpected"):
      _ItemsClient(
          "my-project",
          items_cache=mock.MagicMock(
              spec=cache.Cache, **{"get_current_key.return_value": None}
          ),
          session=self.fake,
      )._fetch_items()

  def test_fetches_and_caches_items(self):
    items = self._fetch()

    self.assertEqual(
        items,
        [
            _Item(method_fqn="a.get", permissions=["a.get"]),
            _Item(method_fqn="b.list", permissions=["b.list"]),
            _Item(method_fqn="c.none"),
        ],
    )
    self.assertEqual([r.params for r in self.fake.requests], [{}])
    self.assertEqual(self.cache.get_current_key(), self.fake.server_etag)

  def test_uses_cache_when_etag_is_current(self):
    first = self._fetch()

    second = self._fetch()

    self.assertEqual(second, first)
    self.assertEqual(
        [r.params for r in self.fake.requests],
        [{}, {"etag": self.fake.server_etag}],
    )

  def test_refetches_when_cached_etag_is_retained_older_version(self):
    self._fetch()
    self.fake.retained_etags.add(self.fake.server_etag)
    self.fake.server_etag = "new-etag"
    self.fake.client_method_mappings = _ITEMS[:1]

    items = self._fetch()

    self.assertEqual(items, [_Item(method_fqn="a.get", permissions=["a.get"])])
    self.assertEqual(
        [r.params for r in self.fake.requests],
        [{}, {"etag": "fake-etag"}],
    )
    self.assertEqual(self.cache.get_current_key(), "new-etag")

  def test_evicts_and_retries_without_etag_when_cached_etag_not_found(self):
    self._fetch()
    self.fake.server_etag = "new-etag"
    self.fake.client_method_mappings = _ITEMS[:1]

    items = self._fetch()

    self.assertEqual(items, [_Item(method_fqn="a.get", permissions=["a.get"])])
    self.assertEqual(
        [r.params for r in self.fake.requests],
        [{}, {"etag": "fake-etag"}, {}],
    )
    self.assertFalse(self.cache.has("fake-etag"))
    self.assertEqual(self.cache.get_current_key(), "new-etag")

  def test_paginates(self):
    self.fake.page_size = 2

    items = self._fetch()

    self.assertLen(items, 3)
    self.assertEqual(
        [r.params for r in self.fake.requests],
        [{}, {"pageToken": "2", "etag": self.fake.server_etag}],
    )

  def test_paginates_pinned_retained_etag_across_rollout(self):
    self.fake.page_size = 2
    get = self.fake.get

    def get_then_rollout_etag(*args, **kwargs):
      response = get(*args, **kwargs)
      self.fake.retained_etags.add("fake-etag")
      self.fake.server_etag = "new-etag"
      return response

    self.fake.get = get_then_rollout_etag

    items = self._fetch()

    self.assertLen(items, 3)
    self.assertEqual(
        [r.params for r in self.fake.requests],
        [{}, {"pageToken": "2", "etag": "fake-etag"}],
    )
    self.assertEqual(self.cache.get_current_key(), "fake-etag")

  def test_etag_change_during_pagination_raises(self):
    self.fake.page_size = 2
    get = self.fake.get

    def get_with_mismatched_page2_etag(*args, **kwargs):
      response = get(*args, **kwargs)
      if kwargs.get("params", {}).get("pageToken"):
        return policyassist.FakeResponse(
            200, {**response.body, "etag": "changed-etag"}
        )
      return response

    self.fake.get = get_with_mismatched_page2_etag

    with self.assertRaisesRegex(client.PolicyAssistError, "Version changed"):
      self._fetch()

  def test_empty_result_is_cached_and_reused(self):
    # E.g. a server that does not serve the items yet.
    self.fake.client_method_mappings = []

    first = self._fetch()
    second = self._fetch()

    self.assertEmpty(first)
    self.assertEmpty(second)
    self.assertEqual(
        [r.params for r in self.fake.requests],
        [{}, {"etag": self.fake.server_etag}],
    )

  def test_malformed_cache_is_evicted_and_refetched(self):
    self._fetch()
    self.cache.write(key=self.fake.server_etag, data=json.dumps({"bad": 1}))

    items = self._fetch()

    self.assertLen(items, 3)
    self.assertEqual(
        [r.params for r in self.fake.requests],
        [{}, {"etag": self.fake.server_etag}, {}],
    )
    self.assertLen(json.loads(self.cache.fetch(self.fake.server_etag)), 3)


if __name__ == "__main__":
  absltest.main()
