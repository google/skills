import ast
import pathlib
import tempfile
import textwrap
import unittest

import jedi
from static_analysis import utils
from static_analysis.detectors import call_site
from static_analysis.detectors import resolve


def _file(
    code: str,
    path: pathlib.Path | None = None,
    sources_root: pathlib.Path | None = None,
) -> call_site.FileContext:
  """Returns a file context for `code`, which may be indented."""
  code = textwrap.dedent(code)
  environment = jedi.InterpreterEnvironment()
  return call_site.FileContext(
      file_path=str(path or "test.py"),
      lines=code.splitlines(),
      tree=ast.parse(code),
      script=jedi.Script(code, path=path, environment=environment),
      project=jedi.Project(sources_root or "."),
      environment=environment,
      sources_root=sources_root,
  )


def _args(file: call_site.FileContext) -> list[ast.expr]:
  """Returns the arguments of the last call to `f` in the file."""
  args = []
  for node in ast.walk(file.tree):
    match node:
      case ast.Call(func=ast.Name(id="f")):
        args = node.args
  return args


def _call(file: call_site.FileContext) -> ast.Call:
  """Returns the last call to `f` in the file."""
  call = None
  for node in ast.walk(file.tree):
    match node:
      case ast.Call(func=ast.Name(id="f")):
        call = node
  return call


def _source(values: list[resolve.Value]) -> list[str]:
  """Returns the source of each value's expression."""
  return [ast.unparse(v.expr) for v in values]


def _definition_values(
    expr: ast.expr, file: call_site.FileContext
) -> list[str]:
  """Returns the source of the values bound by the definitions of `expr`."""
  values = []
  for definition in resolve.goto(file.script, expr):
    values.extend(resolve.definition_values(definition, file))
  return _source(values)


class ResolveTest(unittest.TestCase):

  def test_kwarg(self):
    call = _call(_file("f(a=1)"))
    self.assertEqual(ast.literal_eval(resolve.kwarg(call, "a")), 1)
    self.assertIsNone(resolve.kwarg(call, "b"))

  def test_assigned_value(self):
    file = _file("""
        x = "once"
        f(x)
        """)
    (x,) = _args(file)
    self.assertEqual(ast.literal_eval(resolve.assigned_value(x, file)), "once")

  def test_assigned_value_ambiguous(self):
    file = _file("""
        x = "a" if cond else "b"
        if cond:
          x = "c"
        f(x)
        """)
    (x,) = _args(file)
    self.assertIsNone(resolve.assigned_value(x, file))

  def test_value(self):
    file = _file("""
        x = 1
        f(x, 2)
        """)
    x, two = _args(file)
    self.assertEqual(ast.literal_eval(resolve.value(x, file)), 1)
    self.assertIs(resolve.value(two, file), two)

  def test_kwarg_value(self):
    file = _file("""
        x = 1
        f(a=x)
        """)
    value = resolve.kwarg_value(_call(file), "a", file)
    self.assertEqual(ast.literal_eval(value), 1)

  def test_resolve_str(self):
    file = _file("""
        url = "https://example.googleapis.com/mcp"
        f(url, "literal", 3)
        """)
    url, literal, number = _args(file)
    self.assertEqual(
        resolve.resolve_str(url, file), "https://example.googleapis.com/mcp"
    )
    self.assertEqual(resolve.resolve_str(literal, file), "literal")
    self.assertIsNone(resolve.resolve_str(number, file))

  def test_definition_values(self):
    file = _file("""
        x: int = 1
        def make():
          if cond:
            return 2
          return 3
        f(x, make)
        """)
    x, make = _args(file)
    self.assertEqual(_definition_values(x, file), ["1"])
    self.assertEqual(_definition_values(make, file), ["2", "3"])

  def test_values(self):
    file = _file("""
        class C:
          def __init__(self):
            self.client = Client()
        a = C().client
        b = a if cond else None
        f(b, g())
        """)
    b, call = _args(file)
    self.assertEqual(_source(resolve.values(b, file)), ["Client()"])
    self.assertEqual(_source(resolve.values(call, file)), ["g()"])

  def test_branches(self):
    expr = ast.parse("a or (b if c else None)", mode="eval").body
    branches = resolve.branches(expr)
    self.assertEqual([ast.unparse(b) for b in branches], ["a", "b"])

  def test_takes_callable(self):
    file = _file("""
        from typing import Callable

        def takes_function(fn: Callable[[], None]): ...
        def takes_optional(fn: Callable[[], None] | None = None): ...
        def takes_value(x: int): ...
        def untyped(fn): ...
        class Thread:
          def __init__(self, target: Callable[[], None]): ...

        f(takes_function, takes_optional, takes_value, untyped, Thread)
        """)

    takes = {}
    for arg in _args(file):
      definitions = utils.infer_expr(file.script, arg)
      takes[ast.unparse(arg)] = any(map(resolve.takes_callable, definitions))

    self.assertEqual(
        takes,
        {
            "takes_function": True,
            "takes_optional": True,
            "takes_value": False,
            "untyped": False,
            "Thread": True,
        },
    )

  def test_attribute_arguments(self):
    call = ast.parse("f(a, b.c, d.e(), *g.h, key=i.j, k=l)", mode="eval").body

    arguments = resolve.attribute_arguments(call)

    self.assertEqual([ast.unparse(a) for a in arguments], ["b.c", "i.j"])


class ProjectFileTest(unittest.TestCase):

  # The project's files, by path relative to its root.
  _PROJECT = {
      "main.py": "x = 1",
      "other.py": "y = 2",
      "bad.py": "def",
      "venv/dep.py": "z = 3",
  }

  def setUp(self):
    super().setUp()
    tmp = self.enterContext(tempfile.TemporaryDirectory())
    self.root = pathlib.Path(tmp).resolve()
    for name, code in self._PROJECT.items():
      path = self.root / name
      path.parent.mkdir(parents=True, exist_ok=True)
      path.write_text(code)
    self.main = _file(
        self._PROJECT["main.py"], self.root / "main.py", self.root
    )

  def test_own_file(self):
    path = self.root / "main.py"
    self.assertIs(resolve.project_file(path, self.main), self.main)

  def test_unsaved_file(self):
    file = _file("x = 1")
    self.assertIs(resolve.project_file(None, file), file)

  def test_not_project_code(self):
    for path in [
        None,
        self.root.parent / "outside.py",
        self.root / "venv/dep.py",
        self.root / "bad.py",
    ]:
      with self.subTest(path=path):
        self.assertIsNone(resolve.project_file(path, self.main))

  def test_project_file_parsed_once(self):
    path = self.root / "other.py"
    other = resolve.project_file(path, self.main)
    self.assertEqual(other.lines, ["y = 2"])
    self.assertIs(resolve.project_file(path, self.main), other)


if __name__ == "__main__":
  unittest.main()
