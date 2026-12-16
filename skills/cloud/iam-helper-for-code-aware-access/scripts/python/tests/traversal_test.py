"""Unit tests for traversal.py."""

import re
import unittest
from unittest import mock

from absl.testing import parameterized
from static_analysis import traversal


class TraversalTest(parameterized.TestCase):

  def test_within_limits(self):
    walk = traversal.Traversal(
        "src", traversal.Limits(max_dirs=2, max_depth=2, max_candidates=1)
    )

    walk.visit_dir("", 3)
    walk.visit_dir("a", 0)
    walk.add_candidate()

  def test_disabled_limits(self):
    walk = traversal.Traversal(
        "src",
        traversal.Limits(
            max_dirs=0, max_depth=0, max_candidates=0, timeout_seconds=0
        ),
    )

    for _ in range(3):
      walk.visit_dir("a/b/c", 1)
      walk.add_candidate()

  @parameterized.named_parameters(
      ("dir", traversal.Limits(max_dirs=1), ["", "a"], "directories limit (1)"),
      ("depth", traversal.Limits(max_depth=2), ["a", "a/b"], "depth (2)"),
  )
  def test_visit_dir_past_limit(self, limits, rel_paths, reason):
    walk = traversal.Traversal("src", limits)
    walk.visit_dir(rel_paths[0], 0)

    with self.assertRaisesRegex(
        traversal.LimitError, re.escape(reason)
    ):
      walk.visit_dir(rel_paths[1], 0)

  def test_visit_dir_past_timeout(self):
    with mock.patch.object(
        traversal.time, "monotonic", side_effect=[0.0, 2.0]
    ):
      walk = traversal.Traversal(
          "src", traversal.Limits(timeout_seconds=1.0)
      )

      with self.assertRaisesRegex(
          traversal.LimitError, re.escape("timed out after 1.0s")
      ):
        walk.visit_dir("", 0)

  def test_add_candidate_past_limit(self):
    walk = traversal.Traversal("src", traversal.Limits(max_candidates=2))
    walk.add_candidate()
    walk.add_candidate()

    with self.assertRaisesRegex(
        traversal.LimitError, re.escape("files limit (2)")
    ):
      walk.add_candidate()

  def test_error_reports_progress(self):
    walk = traversal.Traversal("src", traversal.Limits(max_dirs=2))
    walk.visit_dir("", 3)
    walk.add_candidate()
    walk.visit_dir("a", 4)

    with self.assertRaises(traversal.LimitError) as error:
      walk.visit_dir("b", 5)

    self.assertEqual(
        str(error.exception),
        "Exceeded max visited directories limit (2) in 'src' (3 dirs, 12"
        " files, 1 Python files seen). Scan a narrower path.",
    )


if __name__ == "__main__":
  unittest.main()
