"""Utility functions shared by the scanner and detectors."""

import ast
from collections.abc import Sequence
import functools
import pathlib
import re

import jedi

# Directories that don't contain project code.
_EXCLUDE_DIRS = frozenset({
    '.venv',
    'venv',
    'site-packages',
    'dist-packages',
    '.git',
    '.hg',
    '.mypy_cache',
    '__pycache__',
    'build',
    'dist',
    'node_modules',
    'bazel-out',
    'bazel-bin',
    'bazel-genfiles',
    'bazel-testlogs',
})


def is_excluded_dirs(*dirs: str) -> bool:
  """Whether any of the directory names `dirs` holds no project code."""
  return any(d.lower() in _EXCLUDE_DIRS for d in dirs)


def get_base_name_node(node: ast.AST) -> ast.Name | None:
  """Retrieves the base Name node from a potentially nested attribute access.

  For example:
    - For `client`, returns `client` (ast.Name)
    - For `self.client`, returns `self` (ast.Name)
    - For `nested.client`, returns `nested` (ast.Name)

  This allows the resolver to trace the root variable back to its declaration.

  Args:
    node: The AST node to extract the base name node from.

  Returns:
    The base ast.Name node if found, otherwise None.
  """
  curr = node
  while isinstance(curr, ast.Attribute):
    curr = curr.value
  if isinstance(curr, ast.Name):
    return curr
  return None


def compile_import_pattern(roots: Sequence[str]) -> re.Pattern[str]:
  """Compiles a pattern matching source lines that import any of `roots`."""
  roots_str = '|'.join(re.escape(root) for root in roots)
  return re.compile(
      r'^\s*(?:'
      r'import\s+[^#]*\b(' + roots_str + r')\b|'
      r'from\s+\b(' + roots_str + r')\b|'
      r'[^#]*\bimport_module\(\s*[\"\'](' + roots_str + r')\b'
      r')'
  )


def has_imports(file_path: str, pattern: re.Pattern[str]) -> bool:
  """Checks if any line of the file matches an import `pattern`."""
  try:
    with open(file_path, 'r', encoding='utf-8', errors='replace') as f:
      for line in f:
        if pattern.match(line):
          return True
  except OSError:
    pass
  return False


def safe_infer(
    script: jedi.Script, line: int, col: int
) -> list[jedi.api.classes.Name]:
  """Jedi inferences at a position, or [] if Jedi fails."""
  try:
    return script.infer(line, col)
  except (
      ValueError,
      TypeError,
      AttributeError,
      NotImplementedError,
      RecursionError,
      RuntimeError,
  ):
    return []


def safe_goto(
    script: jedi.Script, line: int, col: int, follow_imports: bool = False
) -> list[jedi.api.classes.Name]:
  """Jedi definitions at a position, or [] if Jedi fails."""
  try:
    return script.goto(line, col, follow_imports=follow_imports)
  except (
      ValueError,
      TypeError,
      AttributeError,
      NotImplementedError,
      RecursionError,
      RuntimeError,
  ):
    return []


def end_position(node: ast.AST) -> tuple[int, int]:
  """Returns the position of the last character of a `node` sub-tree."""
  return node.end_lineno, node.end_col_offset - 1


def infer_expr(
    script: jedi.Script, expr: ast.AST
) -> list[jedi.api.classes.Name]:
  """Jedi inferences of `expr`, or [] if Jedi fails."""
  return safe_infer(script, *end_position(expr))


def is_static_method(name: jedi.api.classes.Name) -> bool:
  """Whether Jedi's `name` is a function defined with `@staticmethod`."""
  if name.type != 'function' or name.module_path is None or name.line is None:
    return False
  return name.line in _static_method_lines(name.module_path)


@functools.lru_cache(maxsize=256)
def _static_method_lines(path: pathlib.Path) -> frozenset[int]:
  """Returns the `def` lines of the static methods in the file at `path`."""
  try:
    tree = ast.parse(path.read_text(encoding='utf-8', errors='replace'))
  except (OSError, SyntaxError, ValueError):
    return frozenset()
  lines = set()
  for node in ast.walk(tree):
    match node:
      case ast.FunctionDef(decorator_list=decorators) | ast.AsyncFunctionDef(
          decorator_list=decorators
      ):
        if any(
            d.id == 'staticmethod'
            for d in decorators
            if isinstance(d, ast.Name)
        ):
          lines.add(node.lineno)

  return frozenset(lines)
