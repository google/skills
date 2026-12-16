"""Resolution of expressions to the definitions and values they come from."""

import ast
import dataclasses
import functools
import pathlib
from typing import Iterator

import jedi

from .. import utils
from . import call_site

# How many definitions `values` follows from an expression.
_MAX_DEPTH = 5


@dataclasses.dataclass(frozen=True)
class Value:
  """An expression an expression may evaluate to, and the file it is in."""

  expr: ast.expr
  file: call_site.FileContext


def kwarg(call: ast.Call, name: str) -> ast.expr | None:
  """Returns the value of keyword argument `name` of `call`, if given."""
  return next((kw.value for kw in call.keywords if kw.arg == name), None)


def branches(expr: ast.AST) -> list[ast.AST]:
  """Returns the expressions `expr` may evaluate to, without `None`.

  Expands conditional (`a if c else b`) and boolean (`a or b`) expressions.

  Args:
    expr: The expression to expand.

  Returns:
    The expanded expressions, or `[expr]` if it is not conditional or boolean.
  """
  match expr:
    case ast.Constant(value=None) | ast.Name(id="None"):
      return []

    # Pattern: a if c else b
    case ast.IfExp(body=body, orelse=orelse):
      return branches(body) + branches(orelse)

    # Pattern: a or b
    case ast.BoolOp(values=operands):
      expanded = []
      for operand in operands:
        expanded.extend(branches(operand))
      return expanded

    case _:
      return [expr]


def goto(
    script: jedi.Script, expr: ast.AST, follow_imports: bool = False
) -> list[jedi.api.classes.Name]:
  """Returns the Jedi definitions of `expr`, in a deterministic order."""
  line, col = utils.end_position(expr)
  definitions = utils.safe_goto(script, line, col, follow_imports)
  return sorted(
      definitions,
      key=lambda d: (str(d.module_path), d.line or 0, d.column or 0),
  )


def definition_nodes(
    definition: jedi.api.classes.Name, file: call_site.FileContext
) -> list[ast.AST]:
  """Returns the statements that define `definition`.

  Args:
    definition: A Jedi definition, e.g. from `goto`.
    file: The file the definition was found from.
  """
  def_file = project_file(definition.module_path, file)
  if def_file is None or definition.line is None or definition.column is None:
    return []

  position = (definition.line, definition.column)
  nodes = []
  for node in ast.walk(def_file.tree):
    match node:
      # Pattern: name = value
      case ast.Assign(targets=targets):
        if any(_spans(t, *position) for t in targets):
          nodes.append(node)

      # Pattern: name: type = value
      case ast.AnnAssign(target=target):
        if _spans(target, *position):
          nodes.append(node)

      # Pattern: def name(...), class name(...)
      case (
          ast.FunctionDef(name=name)
          | ast.AsyncFunctionDef(name=name)
          | ast.ClassDef(name=name)
      ):
        if (node.lineno, name) == (definition.line, definition.name):
          nodes.append(node)
  return nodes


def definition_values(
    definition: jedi.api.classes.Name, file: call_site.FileContext
) -> list[Value]:
  """Returns the values `definition` binds: assigned values or return values.

  Args:
    definition: A Jedi definition, e.g. from `goto`.
    file: The file the definition was found from.
  """
  def_file = project_file(definition.module_path, file)
  if def_file is None:
    return []
  bound = []
  for node in definition_nodes(definition, def_file):
    match node:
      case ast.Assign(value=assigned) | ast.AnnAssign(value=assigned):
        if assigned is not None:
          bound.append(Value(assigned, def_file))

      case ast.FunctionDef() | ast.AsyncFunctionDef():
        for ret in return_statements(node):
          bound.append(Value(ret.value, def_file))
  return bound


def return_statements(
    func: ast.FunctionDef | ast.AsyncFunctionDef,
) -> list[ast.Return]:
  """Returns the statements returning a value in `func`, in source order."""
  returns = [
      node
      for node in ast.walk(func)
      if isinstance(node, ast.Return) and node.value is not None
  ]
  return sorted(returns, key=lambda r: (r.lineno, r.col_offset))


def values(
    expr: ast.expr, file: call_site.FileContext, depth: int = _MAX_DEPTH
) -> list[Value]:
  """Returns the values `expr` may evaluate to, other than `None`.

  Expands conditional and boolean expressions, and follows names and attributes
  to the values they are assigned, and functions to what they return, in any
  project file. Expressions that can't be followed further, e.g. calls,
  literals or parameters, are returned as they are.

  Args:
    expr: The expression to resolve.
    file: The file `expr` is in.
    depth: How many definitions to follow.
  """
  return list(_values(Value(expr, file), depth))


def _values(start: Value, depth: int) -> Iterator[Value]:
  """Yields the values `start` may evaluate to."""
  expanded = branches(start.expr)
  if expanded != [start.expr]:
    for branch in expanded:
      yield from _values(Value(branch, start.file), depth)
    return

  followed = []
  match start.expr:
    # Names and attributes, e.g. `client` or `self.client`.
    case ast.Name() | ast.Attribute():
      if depth > 0:
        script = start.file.script
        for definition in goto(script, start.expr, follow_imports=True):
          followed.extend(definition_values(definition, start.file))

  if not followed:
    yield start
  for bound in followed:
    yield from _values(bound, depth - 1)


def assigned_value(
    name: ast.Name, file: call_site.FileContext
) -> ast.expr | None:
  """Returns the value `name` was assigned, if Jedi finds one here."""
  definitions = goto(file.script, name)
  # Must be a single definition, in the same file.
  if len(definitions) != 1 or definitions[0].module_path != file.script.path:
    return None
  for node in definition_nodes(definitions[0], file):
    match node:
      case ast.Assign(value=assigned) | ast.AnnAssign(value=assigned):
        return assigned
  return None


def value(
    expr: ast.expr | None, file: call_site.FileContext
) -> ast.expr | None:
  """Returns `expr`, or the value it was assigned if it is a name."""
  match expr:
    case ast.Name():
      return assigned_value(expr, file)

    case _:
      return expr


def kwarg_value(
    node: ast.Call, name: str, file: call_site.FileContext
) -> ast.expr | None:
  """Returns the resolved value of keyword argument `name`, if given."""
  return value(kwarg(node, name), file)


def resolve_str(
    expr: ast.expr | None, file: call_site.FileContext
) -> str | None:
  """Returns the value of a string literal, or of a name assigned one."""
  match value(expr, file):
    case ast.Constant(value=str() as string):
      return string

    case _:
      return None


def _spans(node: ast.AST, line: int, col: int) -> bool:
  """Returns whether `node` spans the position (`line`, `col`)."""
  start = (node.lineno, node.col_offset)
  return start <= (line, col) < (node.end_lineno, node.end_col_offset)


def project_file(
    path: pathlib.Path | None, file: call_site.FileContext
) -> call_site.FileContext | None:
  """Returns the project file at `path` parsed, if it is project code.

  Files outside the scanned sources (e.g. dependencies) are not parsed. Unlike
  the scanner, this ignores the caller's exclude globs.

  Args:
    path: The path of the file, e.g. a Jedi definition's module path.
    file: The file being scanned, whose project and environment are used.
  """
  # Before the `None` check: an unsaved script and its definitions have no path.
  if path == file.script.path:
    return file
  if path is None:
    return None
  return _parse(path, file.sources_root, file.project, file.environment)


@functools.lru_cache(maxsize=16)
def _parse(
    path: pathlib.Path,
    sources_root: pathlib.Path | None,
    project: jedi.Project,
    environment: object,
) -> call_site.FileContext | None:
  """Parses the file at `path`, if it is project code."""
  if sources_root is None or not path.is_relative_to(sources_root):
    return None
  if utils.is_excluded_dirs(*path.relative_to(sources_root).parts[:-1]):
    return None

  try:
    source = path.read_text(encoding="utf-8", errors="replace")
    tree = ast.parse(source)
  except (OSError, SyntaxError, ValueError):
    return None

  return call_site.FileContext(
      file_path=str(path),
      lines=source.splitlines(),
      tree=tree,
      script=jedi.Script(
          source, path=path, project=project, environment=environment
      ),
      project=project,
      environment=environment,
      sources_root=sources_root,
  )


def takes_callable(definition: jedi.api.classes.Name) -> bool:
  """Returns whether any signature of `definition` has a `Callable` parameter.

  Args:
    definition: A Jedi definition of a function or class, e.g. `map`.
  """
  for signature in definition.get_signatures():
    for param in signature.params:
      # Bare string match as many patterns are possible e.g.
      # `typing.Callable[[...], ...]`, `Union[Callable[...], ...]`.
      if "Callable" in param.description:
        return True
  return False


def attribute_arguments(call: ast.Call) -> list[ast.Attribute]:
  """Returns the arguments of `call` that are attributes, e.g. `f(obj.attr)`.

  Args:
    call: The call, whose positional and keyword arguments are checked.
  """
  return [
      arg
      for arg in (*call.args, *(kw.value for kw in call.keywords))
      if isinstance(arg, ast.Attribute)
  ]
