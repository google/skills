import ast
import pathlib
import tempfile
import textwrap
import unittest

import jedi

from static_analysis import utils


class TestUtils(unittest.TestCase):

  def test_get_base_name_node(self):
    # Variable name
    tree1 = ast.parse("client")
    base1 = utils.get_base_name_node(tree1.body[0].value)
    self.assertIsNotNone(base1)
    self.assertEqual(base1.id, "client")

    # Simple attribute access
    tree2 = ast.parse("self.client")
    base2 = utils.get_base_name_node(tree2.body[0].value)
    self.assertIsNotNone(base2)
    self.assertEqual(base2.id, "self")

    # Nested attribute access
    tree3 = ast.parse("my_obj.nested.client")
    base3 = utils.get_base_name_node(tree3.body[0].value)
    self.assertIsNotNone(base3)
    self.assertEqual(base3.id, "my_obj")

  def test_end_position(self):
    expr = ast.parse("x = storage.Client").body[0].value
    self.assertEqual(utils.end_position(expr), (1, 17))

  def test_is_static_method(self):
    code = textwrap.dedent("""\
        class C:
          @staticmethod
          def static(): pass
          def method(self): pass
        C.static()
        C().method()
        """)
    with tempfile.TemporaryDirectory() as tmp:
      path = pathlib.Path(tmp) / "c.py"
      path.write_text(code)
      script = jedi.Script(code, path=path)
      (static,) = script.infer(5, 3)
      (method,) = script.infer(6, 5)
      self.assertTrue(utils.is_static_method(static))
      self.assertFalse(utils.is_static_method(method))


if __name__ == "__main__":
  unittest.main()
