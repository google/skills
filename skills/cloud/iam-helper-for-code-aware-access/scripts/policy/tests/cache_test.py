import os
import shutil
import tempfile
import unittest
from unittest import mock

from policyassist import cache


class TestCache(unittest.TestCase):

  def setUp(self):
    super().setUp()
    self.temp_dir = tempfile.mkdtemp()

  def tearDown(self):
    shutil.rmtree(self.temp_dir, ignore_errors=True)
    super().tearDown()

  def test_initialization_empty_system_raises(self):
    with self.assertRaises(ValueError):
      cache.Cache(system="")

  def test_write_and_fetch_by_key(self):
    c = cache.Cache(
        system="test_system",
        base_dir=self.temp_dir,
        filename="test.json",
    )
    c.write(key="etag_1", data='{"hello": "world"}')

    # Verify file location: <base_dir>/<system>/<key>/<filename>
    expected_path = os.path.join(
        self.temp_dir, "test_system", "etag_1", "test.json"
    )
    self.assertTrue(os.path.isfile(expected_path))

    # Fetch by key
    content = c.fetch(key="etag_1")
    self.assertEqual(content, '{"hello": "world"}')
    self.assertTrue(c.has("etag_1"))
    self.assertEqual(c.get_current_key(), "etag_1")

  def test_write_cleans_up_older_keys(self):
    c = cache.Cache(
        system="test_system",
        base_dir=self.temp_dir,
        filename="test.json",
    )
    c.write(key="etag_1", data="data_1")
    self.assertTrue(c.has("etag_1"))

    c.write(key="etag_2", data="data_2")
    self.assertTrue(c.has("etag_2"))
    # etag_1 should have been evicted
    self.assertFalse(c.has("etag_1"))
    self.assertEqual(c.get_current_key(), "etag_2")

  def test_overwrite_existing_key(self):
    c = cache.Cache(
        system="test_system",
        base_dir=self.temp_dir,
        filename="test.json",
    )
    c.write(key="etag_1", data="data_v1")
    self.assertTrue(c.has("etag_1"))

    # Overwrite the same key
    c.write(key="etag_1", data="data_v2")
    self.assertTrue(c.has("etag_1"))
    self.assertEqual(c.fetch(key="etag_1"), "data_v2")
    self.assertEqual(c.get_current_key(), "etag_1")

  def test_write_empty_key_raises_value_error(self):
    c = cache.Cache(
        system="test_system",
        base_dir=self.temp_dir,
        filename="test.json",
    )
    with self.assertRaises(ValueError):
      c.write(key="", data="data")

  def test_has_empty_key_returns_false(self):
    c = cache.Cache(
        system="test_system",
        base_dir=self.temp_dir,
        filename="test.json",
    )
    self.assertFalse(c.has(""))

  def test_fetch_miss_raises_cache_miss_error(self):
    c = cache.Cache(
        system="test_system",
        base_dir=self.temp_dir,
        filename="test.json",
    )
    with self.assertRaises(cache.CacheMissError):
      c.fetch(key="nonexistent")

  def test_fetch_empty_key_raises_cache_miss_error(self):
    c = cache.Cache(
        system="test_system",
        base_dir=self.temp_dir,
        filename="test.json",
    )
    with self.assertRaises(cache.CacheMissError):
      c.fetch(key="")

  def test_fetch_miss_does_not_evict_existing_data(self):
    c = cache.Cache(
        system="test_system",
        base_dir=self.temp_dir,
        filename="test.json",
    )
    c.write(key="existing_etag", data="data")

    with self.assertRaises(cache.CacheMissError):
      c.fetch(key="other_key")

    # existing_etag remains
    self.assertTrue(c.has("existing_etag"))

  def test_manual_eviction(self):
    c = cache.Cache(
        system="test_system",
        base_dir=self.temp_dir,
        filename="test.json",
    )
    c.write(key="k1", data="d1")
    self.assertTrue(c.has("k1"))

    c.evict(key="k1")
    self.assertFalse(c.has("k1"))

    c.write(key="k2", data="d2")
    c.evict()  # Evict all
    self.assertFalse(c.has("k2"))
    self.assertIsNone(c.get_current_key())

  def test_get_default_base_dir_env_override(self):
    with mock.patch.dict(
        os.environ, {"IAM_CODE_TO_POLICY_CACHE_DIR": "/env/custom/dir"}
    ):
      self.assertEqual(cache.get_default_base_dir(), "/env/custom/dir")

  def test_get_default_base_dir_with_platformdirs(self):
    mock_platformdirs = mock.MagicMock()
    mock_platformdirs.user_cache_dir.return_value = "/platform/base/dir"
    with mock.patch.dict(os.environ, {}, clear=True):
      with mock.patch.object(cache, "platformdirs", mock_platformdirs):
        self.assertEqual(cache.get_default_base_dir(), "/platform/base/dir")
        mock_platformdirs.user_cache_dir.assert_called_once_with(
            appname="iam_code_aware_access_skill", appauthor="Google"
        )


if __name__ == "__main__":
  unittest.main()
