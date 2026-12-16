"""Fallback AST resolution engine for Gapic calls.

This module provides AST fallback analysis for Python constructs where Jedi
static type inference fails or is incomplete.
"""

import ast
from collections.abc import Iterator
import dataclasses
from typing import cast

import jedi
from scan_results_proto import scan_results_pb2

from ... import utils
from .. import call_site
from .. import resolve
from . import credentials
from . import utils as gapic_utils

# How many bindings, returns and members to follow from a receiver.
_MAX_DEPTH = 10


@dataclasses.dataclass(frozen=True)
class _Scope:
  """Where a value is: its file, and the line names are looked up before."""

  file: call_site.FileContext
  line: int

  def at(self, line: int) -> "_Scope":
    """Returns this scope, looking up names before `line` instead."""
    return _Scope(self.file, line)


@dataclasses.dataclass(frozen=True)
class _Candidate:
  """An expression a receiver may be, and the scope it is in."""

  expr: ast.AST
  scope: _Scope


@dataclasses.dataclass(frozen=True)
class _Receiver:
  """A candidate a method may be invoked on."""

  candidate: _Candidate
  method: str


# Names followed in the current trace, to avoid cycles.
_Visited = frozenset[str]


class _TreeIndex:
  """Cached views by type over an immutable AST."""

  __slots__ = ("_by_type",)

  def __init__(self, tree: ast.AST):
    self._by_type: dict[type[ast.AST], list[ast.AST]] = {}
    for node in ast.walk(tree):
      self._by_type.setdefault(type(node), []).append(node)

  def of_type[NodeT: ast.AST](self, node_type: type[NodeT]) -> list[NodeT]:
    return cast("list[NodeT]", self._by_type.get(node_type, []))


class FallbackScanner:
  """Fallback AST resolution for Gapic calls, scoped to a single file.

  Create one instance per file to take advantage of AST caching.
  """

  def __init__(self, file: call_site.FileContext):
    self._file = file
    self._indices: dict[int, tuple[ast.AST, _TreeIndex]] = {}
    # Memoizes Jedi inference by (file path, line, col).
    self._infer_cache: dict[
        tuple[str, int, int], list[jedi.api.classes.Name]
    ] = {}

  def infer_from_ast_fallback(
      self, node: ast.Call
  ) -> scan_results_pb2.GapicCall | None:
    """Returns the Gapic call `node` makes, if a receiver is a client.

    Args:
      node: The call node being resolved.

    Returns:
      The first GapicCall found for the receivers of the call, else None.
    """
    for receiver in self._receivers(node, _Scope(self._file, node.lineno)):
      if call := self._gapic_call(receiver, node):
        return call
    return None

  def _receivers(self, node: ast.Call, scope: _Scope) -> Iterator[_Receiver]:
    """Yields the receivers `node` may invoke a method on."""
    match node.func:
      # Pattern: getattr(client, "list_buckets")()
      case ast.Call(
          func=ast.Name(id="getattr"),
          args=[obj, ast.Constant(value=str() as method), *_],
      ):
        yield from _with_method(self._candidates(obj, scope), method)

      # Pattern: fn() after fn = wrapper(client.list_buckets)
      case ast.Name(id=fn):
        yield from self._wrapped_methods(fn, scope)

      # Pattern: client.list_buckets()
      case ast.Attribute(value=obj, attr=method):
        yield from _with_method(self._candidates(obj, scope), method)
        if base := utils.get_base_name_node(obj):
          # Pattern: self.client.list_buckets(), where `self` holds the client.
          # A bare name was already followed by `_candidates` above.
          if base is not obj:
            names = self._name_candidates(base.id, scope, 1, frozenset())
            yield from _with_method(names, method)
          arguments = self._argument_candidates(base.id, scope)
          yield from _with_method(arguments, method)

  def _wrapped_methods(
      self, fn: str, scope: _Scope, visited: _Visited = frozenset()
  ) -> Iterator[_Receiver]:
    """Yields the methods `fn` wraps, e.g. `fn = wrapper(client.method)`.

    Args:
      fn: The name of the called function.
      scope: Where `fn` is called.
      visited: The names of the functions already followed.
    """
    visited |= {fn}
    for value, line in self._assigned(fn, scope):
      match value:
        # Pattern: fn = other_fn
        case ast.Name(id=other):
          if other not in visited:
            yield from self._wrapped_methods(other, scope.at(line), visited)

        # Pattern: fn = wrapper(...)
        case ast.Call(args=args):
          for arg in args:
            yield from self._wrapped_method(arg, scope.at(line))

  def _wrapped_method(
      self, arg: ast.expr, scope: _Scope
  ) -> Iterator[_Receiver]:
    """Yields the method a wrapper's argument `arg` refers to."""
    match arg:
      # Pattern: wrapper(client.method)
      case ast.Attribute(value=obj, attr=method):
        yield from _with_method(self._candidates(obj, scope), method)

      # Pattern: wrapper(method) after method = client.method
      case ast.Name(id=name):
        for bound, line in self._bindings(name, scope):
          match bound:
            case ast.Attribute(value=obj, attr=method):
              candidates = self._candidates(obj, scope.at(line))
              yield from _with_method(candidates, method)

  def _candidates(
      self,
      expr: ast.AST,
      scope: _Scope,
      depth: int = 0,
      visited: _Visited = frozenset(),
  ) -> Iterator[_Candidate]:
    """Yields `expr`, then each expression it may be, depth first.

    Unlike `resolve.values`, intermediate expressions are yielded too, e.g.
    `client`, then `make_client()`, then `storage.Client()` for
    `client = make_client()`, so that any of them may be identified as a client.

    Args:
      expr: The expression.
      scope: Where `expr` is.
      depth: How many expressions were followed to `expr`.
      visited: The names followed to `expr`.
    """
    if depth >= _MAX_DEPTH:
      return
    branches = resolve.branches(expr)
    if branches != [expr]:
      for branch in branches:
        yield from self._candidates(branch, scope, depth, visited)
      return

    yield _Candidate(expr, scope)
    depth += 1
    match expr:
      # Pattern: client
      case ast.Name(id=name):
        yield from self._name_candidates(name, scope, depth, visited)

      # Pattern: make_client(), Factory.build_client(), clients.get("storage")
      case ast.Call():
        yield from self._call_candidates(expr, scope, depth, visited)

      # Pattern: service.client (attribute or property)
      case ast.Attribute(value=ast.Name(id=obj), attr=member):
        yield from self._property_candidates(obj, member, scope, depth, visited)
        yield from self._attribute_candidates(
            obj, member, scope, depth, visited
        )

  def _attribute_candidates(
      self,
      obj: str,
      member: str,
      scope: _Scope,
      depth: int,
      visited: _Visited,
  ) -> Iterator[_Candidate]:
    """Yields what `obj.member` is assigned anywhere in the enclosing class.

    Args:
      obj: The object the attribute is on, e.g. `self`.
      member: The attribute, e.g. `client`.
      scope: Where the attribute is used.
      depth: How many expressions were followed to the attribute.
      visited: The names followed to the attribute.
    """
    key = f"{obj}.{member}"
    classes = [
        c
        for c in self._of_type(scope.file.tree, ast.ClassDef)
        if c.lineno <= scope.line <= c.end_lineno
    ]
    if key in visited or not classes:
      return
    cls = max(classes, key=lambda c: c.lineno)
    atts = [*self._of_type(cls, ast.Assign), *self._of_type(cls, ast.AnnAssign)]
    for a in atts:
      targets = a.targets if isinstance(a, ast.Assign) else [a.target]
      for target in targets:
        match target:
          # Pattern: obj.member = value or obj.member: T = value.
          case ast.Attribute(value=value, attr=attr) if attr == member:
            if a.value is not None and _is_name(value, obj):
              yield from self._candidates(
                  a.value, scope.at(a.lineno), depth, visited | {key}
              )

  def _name_candidates(
      self, name: str, scope: _Scope, depth: int, visited: _Visited
  ) -> Iterator[_Candidate]:
    """Yields what `name` is bound to, e.g. `name = client`."""
    if name in visited:
      return
    visited |= {name}
    for value, line in self._bindings(name, scope):
      yield from self._candidates(value, scope.at(line), depth, visited)

  def _call_candidates(
      self, call: ast.Call, scope: _Scope, depth: int, visited: _Visited
  ) -> Iterator[_Candidate]:
    """Yields what `call` may return."""
    match call.func:
      # Pattern: make_client(), a factory or an alias of one.
      case ast.Name(id=fn):
        if fn in visited:
          return
        for f in self._of_type(scope.file.tree, ast.FunctionDef):
          if f.name == fn:
            for ret in resolve.return_statements(f):
              yield from self._candidates(
                  ret.value, scope.at(ret.lineno), depth, visited | {fn}
              )
        yield from self._name_candidates(fn, scope, depth, visited)

      # Pattern: clients.get("storage") or Factory.build_client()
      case ast.Attribute(value=ast.Name(id=obj), attr=member):
        if member == "get":
          yield from self._dict_candidates(obj, scope, depth, visited)
        yield from self._member_candidates(obj, member, scope, depth, visited)

  def _property_candidates(
      self,
      obj: str,
      member: str,
      scope: _Scope,
      depth: int,
      visited: _Visited,
  ) -> Iterator[_Candidate]:
    """Yields what property `member` of `obj` returns, e.g. `obj.client`."""
    for value, _ in self._assigned(obj, scope):
      match value:
        # Pattern: obj = Service() or obj = module.Service()
        case ast.Call(func=ast.Name(id=cls)) | ast.Call(
            func=ast.Attribute(attr=cls)
        ):
          yield from self._member_candidates(
              cls, member, scope, depth, visited
          )

  def _dict_candidates(
      self, name: str, scope: _Scope, depth: int, visited: _Visited
  ) -> Iterator[_Candidate]:
    """Yields the values of the dicts assigned to `name`."""
    for value, line in self._assigned(name, scope):
      match value:
        case ast.Dict(values=items):
          for item in items:
            yield from self._candidates(item, scope.at(line), depth, visited)

  def _member_candidates(
      self,
      cls: str,
      member: str,
      scope: _Scope,
      depth: int,
      visited: _Visited,
  ) -> Iterator[_Candidate]:
    """Yields what method or property `member` of class `cls` returns."""
    local = self._class_def(cls, scope.file.tree)
    if local is not None:
      for ret in self._member_returns(local, member):
        yield from self._candidates(ret, scope, depth, visited)
      return
    if (imported := self._imported_class(cls, scope.file)) is not None:
      class_def, file = imported
      for ret in self._member_returns(class_def, member):
        yield from self._candidates(
            ret, _Scope(file, ret.lineno), depth, visited
        )

  def _argument_candidates(
      self, param: str, scope: _Scope
  ) -> Iterator[_Candidate]:
    """Yields the arguments of calls to functions with parameter `param`."""
    tree = scope.file.tree
    for f in self._of_type(tree, ast.FunctionDef):
      if any(arg.arg == param for arg in f.args.args):
        for call in self._of_type(tree, ast.Call):
          # Pattern: f(...)
          if _is_name(call.func, f.name):
            for arg in call.args:
              yield from self._candidates(arg, scope.at(call.lineno))

  def _bindings(
      self, name: str, scope: _Scope
  ) -> Iterator[tuple[ast.AST, int]]:
    """Yields the (value, line) `name` is bound to before the scope's line.

    Bindings are assignments, including unpacking, and `with ... as name`,
    `for name in [...]` statements.

    Args:
      name: The name.
      scope: Where `name` is used.
    """
    tree = scope.file.tree
    for a in self._of_type(tree, ast.Assign):
      if a.lineno >= scope.line:
        continue
      for target in a.targets:
        match target:
          # Pattern: name = x
          case ast.Name():
            if _is_name(target, name):
              yield a.value, a.lineno

          # Pattern: a, name = x, y
          case ast.Tuple(elts=names) | ast.List(elts=names):
            match a.value:
              case ast.Tuple(elts=values) | ast.List(elts=values):
                for elt, value in zip(names, values):
                  if _is_name(elt, name):
                    yield value, a.lineno

    # Pattern: with x as name:
    for w in self._of_type(tree, ast.With):
      if w.lineno <= scope.line:
        for item in w.items:
          if _is_name(item.optional_vars, name):
            yield item.context_expr, w.lineno

    # Pattern: for name in [x, y]:
    for f in self._of_type(tree, ast.For):
      if f.lineno > scope.line or not _is_name(f.target, name):
        continue
      match f.iter:
        case ast.List(elts=elts) | ast.Tuple(elts=elts):
          for elt in elts:
            yield elt, f.lineno

  def _assigned(
      self, name: str, scope: _Scope
  ) -> Iterator[tuple[ast.expr, int]]:
    """Yields the (value, line) assigned to `name` before the scope's line."""
    for a in self._of_type(scope.file.tree, ast.Assign):
      if a.lineno < scope.line and any(_is_name(t, name) for t in a.targets):
        yield a.value, a.lineno

  def _class_def(self, name: str, tree: ast.AST) -> ast.ClassDef | None:
    """Returns the class named `name` in `tree`, if any."""
    return next(
        (c for c in self._of_type(tree, ast.ClassDef) if c.name == name), None
    )

  def _member_returns(
      self, class_def: ast.ClassDef, member: str
  ) -> Iterator[ast.expr]:
    """Yields what method or property `member` of `class_def` returns."""
    for stmt in class_def.body:
      match stmt:
        # Pattern: def method(...)
        case ast.FunctionDef(name=name):
          if name == member:
            for ret in resolve.return_statements(stmt):
              yield ret.value

  def _imported_class(
      self, name: str, file: call_site.FileContext
  ) -> tuple[ast.ClassDef, call_site.FileContext] | None:
    """Returns the class `name` imported into `file` from a project file."""
    for imp in self._of_type(file.tree, ast.ImportFrom):
      for alias in imp.names:
        if name not in (alias.name, alias.asname):
          continue
        col = getattr(alias, "col_offset", imp.col_offset)
        definitions = utils.safe_goto(
            file.script, imp.lineno, col, follow_imports=True
        )
        for definition in definitions:
          imported = resolve.project_file(definition.module_path, file)
          if imported is not None:
            # The original name, e.g. `C` in `from m import C as Alias`.
            if class_def := self._class_def(alias.name, imported.tree):
              return class_def, imported
    return None

  def _gapic_call(
      self, receiver: _Receiver, node: ast.Call
  ) -> scan_results_pb2.GapicCall | None:
    """Returns the Gapic call of `node` on `receiver`, if it is a client."""
    candidate = receiver.candidate
    for cls in self._classes(candidate):
      fqn = gapic_utils.clean_gapic_fqn(f"{cls}.{receiver.method}")
      if not gapic_utils.is_relevant_fqn(fqn):
        continue

      result = scan_results_pb2.GapicCall(
          fullname=fqn,
          source_location=scan_results_pb2.SourceLocation(
              file_path=self._file.file_path,
              line=node.lineno,
              source_line=self._file.lines[node.lineno - 1].strip(),
              resolution="ast_fallback",
          ),
          client_fullname=gapic_utils.clean_gapic_fqn(cls),
      )
      if isinstance(candidate.expr, ast.Call):
        result.credentials.CopyFrom(
            credentials.extract_credentials_from_call(
                candidate.expr, candidate.scope.file
            )
        )
      return result
    return None

  def _classes(self, candidate: _Candidate) -> Iterator[str]:
    """Yields the classes `candidate` may be an instance of."""
    match candidate.expr:
      # Pattern: {...}, [...], (...)
      case ast.Dict() | ast.List() | ast.Tuple() | ast.Set():
        return

      # Pattern: storage.Client(), i.e. a client constructed by its class.
      case ast.Call(func=func):
        target, types = func, ("class",)

      # Pattern: client, i.e. a client held in a name or attribute.
      case expr:
        target, types = expr, ("class", "instance")

    for inf in self._infer(candidate.scope.file, target):
      if inf.full_name and inf.type in types:
        yield inf.full_name
    match candidate.expr:
      # Pattern: mod.Client() after mod = importlib.import_module("pkg")
      case ast.Call(func=ast.Attribute(value=ast.Name(id=mod), attr=cls)):
        module = self._imported_module(mod, candidate.scope)
        if module:
          yield f"{module}.{cls}"

  def _imported_module(self, name: str, scope: _Scope) -> str | None:
    """Returns the module assigned to `name` by `importlib.import_module`."""
    for value, _ in self._assigned(name, scope):
      match value:
        # Pattern: name = importlib.import_module("google.cloud.storage")
        case ast.Call(
            func=ast.Attribute(attr="import_module"),
            args=[ast.Constant(value=str() as module), *_],
        ):
          return module
    return None

  def _infer(
      self, file: call_site.FileContext, expr: ast.AST
  ) -> list[jedi.api.classes.Name]:
    """Returns the Jedi inferences of `expr` in `file`, cached."""
    line, col = utils.end_position(expr)
    key = (file.file_path, line, col)
    if key not in self._infer_cache:
      self._infer_cache[key] = utils.safe_infer(file.script, line, col)
    return list(self._infer_cache[key])

  def _of_type[NodeT: ast.AST](
      self, tree: ast.AST, node_type: type[NodeT]
  ) -> list[NodeT]:
    """Returns the nodes of `node_type` within `tree`, using a cached index."""
    key = id(tree)
    if key not in self._indices:
      self._indices[key] = (tree, _TreeIndex(tree))
    return self._indices[key][1].of_type(node_type)


def _with_method(
    candidates: Iterator[_Candidate], method: str
) -> Iterator[_Receiver]:
  """Yields `candidates` as receivers of `method`."""
  return (_Receiver(candidate, method) for candidate in candidates)


def _is_name(node: ast.AST | None, name: str) -> bool:
  """Returns whether `node` is the name `name`."""
  match node:
    case ast.Name(id=node_name):
      return node_name == name
    case _:
      return False
