"""Unit tests for scanner.py."""

import os
import shutil
import tempfile
import unittest
from unittest import mock

from absl.testing import parameterized
import jedi
from scan_results_proto import scan_results_pb2
from static_analysis import scanner
from static_analysis import traversal
from static_analysis import utils

# Fake libraries the tests import, so Jedi can infer calls into them.
_FAKES_DIR = os.path.join(os.path.dirname(__file__), "fakes")


def _copy(src: str, dst: str) -> None:
  """Copies a `.py.txt` fake to `dst` as `.py`."""
  shutil.copy(src, dst.removesuffix(".txt"))


class TestScanner(parameterized.TestCase):

  def setUp(self):
    super().setUp()
    self.temp_dir = tempfile.TemporaryDirectory()
    self.addCleanup(self.temp_dir.cleanup)
    self.test_file = os.path.join(self.temp_dir.name, "test_code.py")

  def _setup_fake_modules(self) -> None:
    """Copies the fake Google libraries in tests/fakes as importable `.py`."""
    shutil.copytree(
        _FAKES_DIR, self.temp_dir.name, dirs_exist_ok=True, copy_function=_copy
    )

  def test_scan_file(self):
    code = """from google.cloud import container_v1
from google.oauth2 import service_account

credentials = service_account.Credentials.from_service_account_file("k.json")
client = container_v1.ClusterManagerClient(credentials=credentials)
response = client.list_clusters(parent="foo")
"""
    with open(self.test_file, "w") as f:
      f.write(code)

    self._setup_fake_modules()
    project = jedi.Project(self.temp_dir.name)
    results, _, _ = scanner.scan_file(
        self.test_file,
        project,
        jedi.InterpreterEnvironment(),
    )
    calls = results.gapic_calls

    self.assertLen(calls, 1)
    call = calls[0]
    self.assertEqual(
        call.fullname,
        "google.cloud.container_v1.ClusterManagerClient.list_clusters",
    )
    self.assertEqual(
        call.client_fullname,
        "google.cloud.container_v1.ClusterManagerClient",
    )
    self.assertEqual(call.source_location.line, 6)
    self.assertEqual(
        call.source_location.source_line,
        'response = client.list_clusters(parent="foo")',
    )

    self.assertTrue(call.HasField("credentials"))
    self.assertEqual(
        call.credentials.provenance,
        scan_results_pb2.PROVENANCE_SA_EXPLICIT,
    )
    self.assertEqual(call.credentials.identity, scan_results_pb2.IDENTITY_APP)

  def test_scan_file_reports_adk_agents_separately(self):
    self._setup_fake_modules()
    with open(self.test_file, "w") as f:
      f.write(
          "from google.adk.agents.llm_agent import LlmAgent\n"
          "\n"
          'agent = LlmAgent(name="helper")\n'
      )

    project = jedi.Project(self.temp_dir.name)
    results, _, _ = scanner.scan_file(
        self.test_file,
        project,
        jedi.InterpreterEnvironment(),
    )

    self.assertEmpty(results.gapic_calls)
    self.assertLen(results.adk_agents, 1)
    agent = results.adk_agents[0]
    self.assertEqual(agent.agent_class, "google.adk.agents.llm_agent.LlmAgent")
    self.assertEqual(agent.source_location.line, 3)
    self.assertEqual(
        agent.source_location.source_line, 'agent = LlmAgent(name="helper")'
    )

  def test_scan_file_timeout(self):
    code = """import time
# some code to analyze
from google.cloud import storage
client = storage.Client()
client.create_bucket("foo")
"""
    with open(self.test_file, "w") as f:
      f.write(code)

    self._setup_fake_modules()
    project = jedi.Project(self.temp_dir.name)
    _, _, timed_out = scanner.scan_file(
        self.test_file,
        project,
        jedi.InterpreterEnvironment(),
        timeout=1e-9,
    )
    self.assertTrue(timed_out)

  def test_has_relevant_imports(self):
    scenarios = [
        ("foo.py", "import google.cloud.storage", True),
        ("foo.py", "from google.cloud import storage", True),
        ("foo.py", "import google.genai", True),
        ("foo.py", "import vertexai", True),
        ("foo.py", "import google.cloud", True),
        ("foo.py", "import google.cloud.storage as gcs", True),
        ("foo.py", "from google.cloud.storage import Client", True),
        (
            "foo.py",
            "storage = importlib.import_module('google.cloud.storage')",
            True,
        ),
        (
            "foo.py",
            'storage = importlib.import_module("google.cloud.storage")',
            True,
        ),
        ("foo.py", "import google.cloud_fake", False),
        ("foo.py", "import fake_google.cloud", False),
        ("foo.py", "import os", False),
        ("foo.py", "# import google.cloud", False),
        ("foo.py", "  # import google.cloud", False),
        ("foo.py", "x = 1 # importlib.import_module('google.cloud')", False),
    ]

    for filename, content, expected in scenarios:
      with self.subTest(filename=filename, content=content):
        file_path = os.path.join(self.temp_dir.name, filename)
        with open(file_path, "w", encoding="utf-8") as f:
          f.write(content)
        self.assertEqual(
            utils.has_imports(file_path, scanner._RELEVANT_IMPORT_PATTERN),
            expected,
        )

  def test_collect_python_files(self):
    os.makedirs(os.path.join(self.temp_dir.name, "subdir"), exist_ok=True)

    file1 = os.path.join(self.temp_dir.name, "file1.py")
    with open(file1, "w") as f:
      f.write("import google.cloud.storage")

    file2 = os.path.join(self.temp_dir.name, "file1_test.py")
    with open(file2, "w") as f:
      f.write("import google.cloud.storage\nimport unittest")

    file3 = os.path.join(self.temp_dir.name, "subdir", "file3.py")
    with open(file3, "w") as f:
      f.write("import os")

    # With default filtering (disabled)
    files_default = scanner._collect_python_files(self.temp_dir.name)
    self.assertCountEqual(files_default, [file1, file2, file3])

    # With filtering enabled
    files_filtered = scanner._collect_python_files(
        self.temp_dir.name, filter_imports=True
    )
    self.assertCountEqual(files_filtered, [file1, file2])

    # With very small max_file_size_mb limit (skips all files)
    files_small_limit = scanner._collect_python_files(
        self.temp_dir.name, max_file_size_mb=0.000001
    )
    self.assertEmpty(files_small_limit)

  def test_collect_python_files_symlinks(self):
    external_dir = tempfile.TemporaryDirectory()
    self.addCleanup(external_dir.cleanup)

    external_file = os.path.join(external_dir.name, "external.py")
    with open(external_file, "w") as f:
      f.write("import google.cloud.storage")

    internal_file = os.path.join(self.temp_dir.name, "internal.py")
    with open(internal_file, "w") as f:
      f.write("import google.cloud.storage")

    external_link = os.path.join(self.temp_dir.name, "external_link.py")
    try:
      os.symlink(external_file, external_link)
    except (OSError, NotImplementedError):
      return

    internal_link = os.path.join(self.temp_dir.name, "internal_link.py")
    try:
      os.symlink(internal_file, internal_link)
    except (OSError, NotImplementedError):
      return

    collected = scanner._collect_python_files(self.temp_dir.name)
    self.assertLen(collected, 1)
    self.assertEqual(
        os.path.realpath(collected[0]), os.path.realpath(internal_file)
    )

  def test_find_candidate_python_files(self):
    os.makedirs(os.path.join(self.temp_dir.name, "subdir"), exist_ok=True)
    os.makedirs(os.path.join(self.temp_dir.name, ".venv"), exist_ok=True)

    file1 = os.path.join(self.temp_dir.name, "app.py")
    with open(file1, "w") as f:
      f.write("print('hello')")

    test_file = os.path.join(self.temp_dir.name, "app_test.py")
    with open(test_file, "w") as f:
      f.write("import unittest")

    venv_file = os.path.join(self.temp_dir.name, ".venv", "lib.py")
    with open(venv_file, "w") as f:
      f.write("pass")

    candidates = scanner._find_candidate_python_files(self.temp_dir.name)
    self.assertIn(file1, candidates)
    self.assertIn(test_file, candidates)
    self.assertNotIn(venv_file, candidates)

  def test_find_candidate_python_files_caps(self):
    deep_dir = os.path.join(self.temp_dir.name, "a", "b", "c")
    os.makedirs(deep_dir, exist_ok=True)

    f1 = os.path.join(self.temp_dir.name, "f1.py")
    f2 = os.path.join(self.temp_dir.name, "f2.py")
    f3 = os.path.join(deep_dir, "f3.py")
    for f in (f1, f2, f3):
      with open(f, "w") as fp:
        fp.write("pass")

    with self.assertRaises(traversal.LimitError):
      scanner._find_candidate_python_files(
          self.temp_dir.name, limits=traversal.Limits(max_candidates=1)
      )

    with self.assertRaises(traversal.LimitError):
      scanner._find_candidate_python_files(
          self.temp_dir.name, limits=traversal.Limits(max_depth=1)
      )

  def test_filter_python_files(self):
    file_app = os.path.join(self.temp_dir.name, "app.py")
    with open(file_app, "w") as f:
      f.write("import google.cloud.storage")

    file_test = os.path.join(self.temp_dir.name, "app_test.py")
    with open(file_test, "w") as f:
      f.write("import unittest")

    file_other = os.path.join(self.temp_dir.name, "other.py")
    with open(file_other, "w") as f:
      f.write("import os")

    candidates = [file_app, file_test, file_other]

    filtered = scanner._filter_python_files(candidates, filter_imports=False)
    self.assertCountEqual(filtered, candidates)

    filtered_gapic = scanner._filter_python_files(
        candidates, filter_imports=True
    )
    self.assertEqual(filtered_gapic, [file_app])

  def test_scan_file_non_utf8(self):
    non_utf8_path = os.path.join(self.temp_dir.name, "latin1.py")
    code_bytes = (
        "# Comment with Latin-1 character: \xe9\n"
        "from google.cloud import storage\n"
        "client = storage.Client()\n"
        "client.list_buckets()\n"
    ).encode("latin-1")
    with open(non_utf8_path, "wb") as f:
      f.write(code_bytes)

    self._setup_fake_modules()
    project = jedi.Project(self.temp_dir.name)
    results, line_count, timed_out = scanner.scan_file(
        non_utf8_path,
        project,
        jedi.InterpreterEnvironment(),
    )
    calls = results.gapic_calls
    self.assertFalse(timed_out)
    self.assertEqual(line_count, 4)
    self.assertLen(calls, 1)
    self.assertEqual(
        calls[0].fullname,
        "google.cloud.storage.Client.list_buckets",
    )

  @parameterized.named_parameters(
      ("none", [], ["app.py", "app_test.py", "src/tests/a.py", "tests/b.py"]),
      ("file_name", ["*_test.py"], ["app.py", "src/tests/a.py", "tests/b.py"]),
      ("dir_name", ["tests"], ["app.py", "app_test.py"]),
      ("dir_path", ["src/tests"], ["app.py", "app_test.py", "tests/b.py"]),
      ("several", ["*_test.py", "tests/"], ["app.py"]),
      ("any_depth_name", ["**/tests"], ["app.py", "app_test.py"]),
      (
          "any_depth_path",
          ["**/src/tests"],
          ["app.py", "app_test.py", "tests/b.py"],
      ),
  )
  def test_scan_sources_exclude(self, exclude, expected):
    self._setup_fake_modules()
    for rel_path in ("app.py", "app_test.py", "src/tests/a.py", "tests/b.py"):
      path = os.path.join(self.temp_dir.name, rel_path)
      os.makedirs(os.path.dirname(path), exist_ok=True)
      with open(path, "w") as f:
        f.write("from google.cloud import storage\n")
        f.write("storage.Client().list_buckets()\n")

    results = scanner.scan_sources(
        self.temp_dir.name, workers=1, exclude=exclude
    )

    self.assertCountEqual(
        [
            os.path.relpath(call.source_location.file_path, self.temp_dir.name)
            for call in results.gapic_calls
        ],
        expected,
    )

  def test_scan_sources_limits_exceeded(self):
    self._setup_fake_modules()
    with mock.patch.object(
        traversal.Traversal,
        "visit_dir",
        side_effect=traversal.LimitError,
    ):
      with self.assertRaises(traversal.LimitError):
        scanner.scan_sources(self.temp_dir.name)


if __name__ == "__main__":
  unittest.main()
