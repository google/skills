#!/usr/bin/env python3
"""Checks OpenAPI specs for the Google Cloud API Gateway problems in the skills.

The script reads OpenAPI 2.0 and 3.x specs. It checks only the API Gateway
rules that the skills describe. API Gateway behavior decides each rule. The
script does not check general OpenAPI validity, such as a $ref to a schema that
does not exist. A PASS does not mean that API Gateway accepts the spec.
"gcloud api-gateway api-configs create" is the final check.

Errors are rules that make API Gateway reject the API config. An x-google-quota
at the root or path level is also an error: API Gateway accepts it but ignores
it, so no quota applies. Warnings are settings that API Gateway accepts but
applies in a way that the author often does not expect.

The checks cover:
- The OpenAPI version, and the extensions and fields of the other version.
- x-google-api-management (3.x) and x-google-backend: the fields, the
  backends, the metrics, the quota limits, the backend path translation, and
  the path parameters that the backend gets as query parameters.
- x-google-quota: where it is, and the metrics that it uses.
- Security: the requirement combinations that API Gateway rejects, the JWT
  settings, and the API key schemes that API Gateway ignores.
- The server with x-google-endpoint, path templates, path parameters,
  operationIds, responses, schema type lists, $ref targets, and YAML aliases.
- MCP tools, if the spec turns on MCP.

Each finding has a stable rule ID and a link to the public page for the
feature. The rules of OpenAPI 2.0 and 3.x are different, because API Gateway
accepts some settings in 2.0 that it rejects in 3.x.
"""

from __future__ import annotations

import argparse
from collections.abc import Iterator, Sequence
import dataclasses
import ipaddress
import json
import os
import re
import sys
import types
from typing import Any
from urllib import parse

try:
  import yaml  # pylint: disable=g-import-not-at-top

  _HAS_YAML = True
except ImportError:
  _HAS_YAML = False

_OAS3_RE = re.compile(r'3\.([01])\.\d+')
_OAS2_VERSION = '2.0'
_HTTP_METHODS = frozenset(
    {'get', 'post', 'put', 'patch', 'delete', 'head', 'options', 'trace'}
)
# A path variable, such as {itemId} or {name=**}.
_PATH_VARIABLE_RE = re.compile(r'\{([^{}]*)\}')
# A custom verb at the end of the last path segment, such as {shelf}:merge.
_CUSTOM_VERB_RE = re.compile(r'(?<=\}):[^/{}]+$')
_CUSTOM_VERB_ONLY_RE = re.compile(r':[^/{}]+')
# The characters that API Gateway removes from an operationId before it
# derives a method name. It keeps letters, digits, and underscores.
_SPECIAL_CHARACTERS_RE = re.compile(r'[^A-Za-z0-9_]')
_TOOL_NAME_RE = re.compile(r'[A-Za-z0-9_.-]{1,128}')
_PATH_PARAMETER_NAME_RE = re.compile(r'[A-Za-z][A-Za-z0-9_.-]*')
# An API name that API Gateway uses without a major version, such as
# example.orders.
_DOTTED_API_NAME_RE = re.compile(r'[a-z0-9]+(\.[a-zA-Z0-9]+)+')
_MAX_DOTTED_API_NAME_LENGTH = 40
_MAX_PATH_PARAMETERS = 15
_MAX_PATH_PARAMETER_NAME_LENGTH = 30
_MCP_TOOL_FIELDS = frozenset({'name', 'description'})
_MCP_FIELDS = frozenset({'tools-list'})
_TOOLS_LIST_FIELDS = frozenset({'security'})
_MAX_DEADLINE_SECONDS = 3600
_MAX_NON_STREAMING_DEADLINE_SECONDS = 600
_MAX_ALIAS_LINES = 5
_MAX_MCP_TOOLS = 1000
_OAS3_MAX_FILES = 50
_OAS3_MAX_BYTES = 10 * 1024 * 1024
_PATH_TRANSLATIONS = frozenset({'APPEND_PATH_TO_ADDRESS', 'CONSTANT_ADDRESS'})
_PROTOCOLS = frozenset({'http/1.1', 'h2'})
_URL_SCHEMES = frozenset({'http', 'https'})
_SUPPORTED_MCP_METHODS = frozenset({'get', 'post', 'put', 'patch', 'delete'})
# OpenAPI 2.0 parameter fields. In OpenAPI 3.x, they move into "schema", or
# "style" and "explode" replace them.
_V2_PARAMETER_FIELDS = frozenset(
    {'collectionFormat', 'format', 'items', 'type'}
)
# OpenAPI 2.0 root extensions that API Gateway rejects in OpenAPI 3.x, and the
# change to make for each.
_V2_ROOT_EXTENSIONS = types.MappingProxyType({
    'x-google-management': (
        'Move the metrics and limits into x-google-api-management as maps.'
    ),
    'x-google-endpoints': (
        'Move the settings to one servers entry with x-google-endpoint.'
    ),
    'x-google-api-name': 'Move the value to x-google-api-management.apiName.',
    'x-google-allow': 'Remove it, and list every path that clients call.',
    'x-google-deprecated': 'Remove it.',
    'x-google-experimental-authorization': 'Remove it.',
    'x-security': 'Use the OpenAPI "security" field.',
})
# OpenAPI 2.0 backend extensions. API Gateway rejects them on a path item or an
# operation in OpenAPI 3.x, and it ignores them at the root.
_V2_BACKEND_EXTENSIONS = types.MappingProxyType({
    'x-google-backend-url': (
        'Define a backend in x-google-api-management.backends, and set'
        ' x-google-backend to its name.'
    ),
    'x-google-backend-deadline': (
        'Set "deadline" on the backend in x-google-api-management.backends.'
    ),
})
# OpenAPI 2.0 security scheme extensions, and the x-google-auth field of each.
_V2_AUTH_EXTENSIONS = types.MappingProxyType({
    'x-google-issuer': 'issuer',
    'x-issuer': 'issuer',
    'x-google-jwks_uri': 'jwksUri',
    'x-jwks_uri': 'jwksUri',
    'x-google-audiences': 'audiences',
    'x-google-jwt-locations': 'jwtLocations',
})
# Extensions that the public documentation describes only for OpenAPI 3.x, and
# the change to make for each in OpenAPI 2.0. MCP has its own rule.
_V3_EXTENSIONS = types.MappingProxyType({
    'x-google-api-management': (
        'Use x-google-backend objects, x-google-management, and'
        ' x-google-api-name.'
    ),
    'x-google-auth': (
        'Use x-google-issuer, x-google-jwks_uri, x-google-audiences, and'
        ' x-google-jwt-locations on the security definition.'
    ),
    'x-google-endpoint': 'Use the root x-google-endpoints list.',
    'x-google-model-router': 'Model routing needs OpenAPI 3.x.',
    'x-google-parameter': 'Use the {name=**} path template syntax.',
})
# The OpenAPI 2.0 field names of a backend, and the OpenAPI 3.x name of each.
_SNAKE_CASE_BACKEND_FIELDS = types.MappingProxyType({
    'jwt_audience': 'jwtAudience',
    'disable_auth': 'disableAuth',
    'path_translation': 'pathTranslation',
})
# The fields that API Gateway accepts in each Google extension object. It
# reads each object strictly, so another field makes the API config fail.
_MANAGEMENT_FIELDS = frozenset({
    'ai',
    'apiName',
    'api_name',
    'backends',
    'mcp',
    'metrics',
    'modelRouter',
    'model_router',
    'quota',
})
_BACKEND_FIELDS = frozenset(
    {'address', 'deadline', 'protocol'}
    | set(_SNAKE_CASE_BACKEND_FIELDS)
    | set(_SNAKE_CASE_BACKEND_FIELDS.values())
)
_METRIC_FIELDS = frozenset({'displayName', 'display_name'})
_QUOTA_FIELDS = frozenset({'limits'})
_LIMIT_FIELDS = frozenset({'metric', 'values'})
_ENDPOINT_FIELDS = frozenset({'allowCors', 'allow_cors', 'target'})
_AUTH_FIELDS = frozenset({
    'audiences',
    'issuer',
    'jwksUri',
    'jwks_uri',
    'jwtLocations',
    'jwt_locations',
})
# The API key forms that API Gateway reads, as (location, lowercase name).
_API_KEY_FORMS = frozenset(
    {('query', 'key'), ('query', 'api_key'), ('header', 'x-api-key')}
)
# Keys whose values are data, not schemas, such as examples. The walk over the
# spec skips them, and it also skips vendor extensions (x-*).
_DATA_KEYS = frozenset({'const', 'default', 'enum', 'example', 'examples'})
# Maps whose keys are names that the author chooses. The walk skips no key in
# them, because a property or a response can have the name "default".
_NAMED_MAPS = frozenset({'properties', 'responses', 'schemas'})
# The part of API Gateway that reports an error. The OpenAPI importer reads the
# spec. The control plane checks the API config after the importer.
_IMPORTER = 'importer'
_CONTROL_PLANE = 'control plane'
# The error is a setting that API Gateway accepts but ignores.
_IGNORED = 'ignored'
_ERROR = 'ERROR'
_WARNING = 'WARNING'
_DOCUMENT = '(document)'
_ALL_FILES = '(all files)'
# The API name part of a document without an API name and a host. API Gateway
# uses the managed service name, which is the same for all documents.
_MANAGED_SERVICE = '<managed service>'
_NOTE = (
    'This script checks only the API Gateway rules in the skills. It does not'
    ' check general OpenAPI validity. A PASS does not mean that API Gateway'
    ' accepts the spec. Run "gcloud api-gateway api-configs create" to'
    ' confirm.'
)

_DOCS = 'https://docs.cloud.google.com/api-gateway/docs/'
# The public page of each topic, as (OpenAPI 2.0 page, OpenAPI 3.x page).
_PAGES = types.MappingProxyType({
    'LIMITS': (
        _DOCS + 'openapi-limitations.md',
        _DOCS + 'openapi-v3-limitations.md',
    ),
    'EXTENSIONS': (
        _DOCS + 'oasv2-extensions.md',
        _DOCS + 'oasv3-extensions.md',
    ),
    'OVERVIEW': (_DOCS + 'openapi-overview.md',) * 2,
    'MIGRATE': (_DOCS + 'migrate-oasv3.md',) * 2,
    'JWT': (_DOCS + 'authenticating-users-jwt.md',) * 2,
    'API_KEYS': (_DOCS + 'authenticate-api-keys.md',) * 2,
    'QUOTAS': (_DOCS + 'quotas-overview.md',) * 2,
    'BACKENDS': (_DOCS + 'securing-backend-services.md',) * 2,
    'PATHS': (_DOCS + 'path-templating.md',) * 2,
    'MCP': (_DOCS + 'mcp-configure.md',) * 2,
})
# The page topic of each rule. If no page states the exact rule, the topic is
# the page for that feature.
_RULE_PAGES = types.MappingProxyType({
    'API_KEY_IN_LOGICAL_OR': 'LIMITS',
    'API_NAME_CONFLICT': 'EXTENSIONS',
    'ALLOW_CORS': 'EXTENSIONS',
    'BACKEND_ADDRESS_INVALID': 'EXTENSIONS',
    'BACKEND_ADDRESS_MISSING': 'EXTENSIONS',
    'CLOUD_RUN_AUDIENCE': 'BACKENDS',
    'DEADLINE_ABOVE_MAX': 'EXTENSIONS',
    'DEADLINE_ABOVE_NON_STREAMING_MAX': 'EXTENSIONS',
    'DEFAULT_PATH_TRANSLATION': 'EXTENSIONS',
    'DEFINITIONS_REF': 'MIGRATE',
    'DUPLICATE_METRIC': 'QUOTAS',
    'DUPLICATE_OPERATION_ID': 'OVERVIEW',
    'ENDPOINT_INVALID': 'EXTENSIONS',
    'EXTERNAL_REF': 'LIMITS',
    'FILE_REF': 'LIMITS',
    'GOOGLEAPIS_BACKEND': 'BACKENDS',
    'GOOGLE_AUTH_INVALID': 'JWT',
    'H2_WITH_HTTP': 'EXTENSIONS',
    'IGNORED_API_KEY_SCHEME': 'API_KEYS',
    'INLINE_BACKEND_OBJECT': 'EXTENSIONS',
    'INVALID_BACKEND_VALUE': 'EXTENSIONS',
    'INVALID_PATH_PARAMETER_PATTERN': 'EXTENSIONS',
    'INVALID_QUOTA': 'QUOTAS',
    'INVALID_QUOTA_COST': 'QUOTAS',
    'INVALID_SERVER_URL': 'LIMITS',
    'INVALID_STRUCTURE': 'OVERVIEW',
    'JWKS_URI_INVALID': 'JWT',
    'JWT_AUDIENCE_AND_DISABLE_AUTH': 'EXTENSIONS',
    'JWT_WITHOUT_JWKS_URI': 'JWT',
    'MCP_DUPLICATE_TOOL_NAME': 'MCP',
    'MCP_EMPTY_RESPONSE': 'MCP',
    'MCP_IMPLICIT_TOOLS': 'MCP',
    'MCP_CONFIG_INVALID': 'MCP',
    'MCP_IN_OPENAPI2': 'MCP',
    'MCP_IN_SEVERAL_DOCUMENTS': 'MCP',
    'MCP_NO_TOOLS': 'MCP',
    'MCP_NON_PRIMITIVE_PARAMETER': 'MCP',
    'MCP_RESERVED_HEADER': 'MCP',
    'MCP_ROOT_SECURITY': 'MCP',
    'MCP_TOOLS_LIST_API_KEY': 'MCP',
    'MCP_TOOLS_LIST_SECURITY': 'MCP',
    'MCP_TOOLS_LIST_UNAUTHENTICATED': 'MCP',
    'MCP_TOOL_IN_OPENAPI2': 'MCP',
    'MCP_TOOL_INVALID': 'MCP',
    'MCP_TOOL_LIMIT': 'MCP',
    'MCP_TOOL_NAME_INVALID': 'MCP',
    'MCP_TOOL_PATH_LEVEL': 'MCP',
    'MCP_TOOL_WITHOUT_DESCRIPTION': 'MCP',
    'MCP_UNSUPPORTED_METHOD': 'MCP',
    'MCP_WITH_MODEL_ROUTER': 'MCP',
    'MISSING_API_MANAGEMENT': 'EXTENSIONS',
    'MISSING_BACKENDS': 'EXTENSIONS',
    'MISSING_OPERATION_ID': 'OVERVIEW',
    'MISSING_RESPONSES': 'OVERVIEW',
    'MIXED_OPENAPI_VERSIONS': 'OVERVIEW',
    'METRIC_WITHOUT_LIMIT': 'QUOTAS',
    'MULTIPLE_ENDPOINT_SERVERS': 'LIMITS',
    'NO_ENDPOINT_SERVER': 'EXTENSIONS',
    'OAS3_SIZE_OR_FILE_COUNT': 'LIMITS',
    'OAUTH_LOGICAL_AND': 'LIMITS',
    'OPENAPI2_BACKEND_FORM': 'EXTENSIONS',
    'OPENAPI2_EXTENSION': 'MIGRATE',
    'OPENAPI2_EXTENSION_IGNORED': 'MIGRATE',
    'OPENAPI2_NOT_ALLOWED': 'MIGRATE',
    'OPENAPI2_PARAMETER': 'MIGRATE',
    'OPENAPI3_EXTENSION_IN_OPENAPI2': 'EXTENSIONS',
    'OPERATION_WITHOUT_BACKEND': 'EXTENSIONS',
    'OPTIONAL_SECURITY_WITH_OAUTH': 'LIMITS',
    'PARTIAL_SEGMENT_PATH_TEMPLATE': 'LIMITS',
    'PATH_LEVEL_BACKEND': 'EXTENSIONS',
    'PATH_PARAMETER_LIMIT': 'PATHS',
    'PATH_PARAMETER_MISMATCH': 'PATHS',
    'QUOTA_IGNORED': 'QUOTAS',
    'QUOTA_WITHOUT_API_KEY': 'QUOTAS',
    'SCHEMA_TYPE_LIST': 'LIMITS',
    'SCOPES_NOT_ENFORCED': 'LIMITS',
    'SERVER_URL_CUSTOM_PORT': 'LIMITS',
    'SNAKE_CASE_FIELD': 'EXTENSIONS',
    'UNDEFINED_BACKEND': 'EXTENSIONS',
    'UNDEFINED_METRIC': 'QUOTAS',
    'UNDEFINED_SECURITY_SCHEME': 'LIMITS',
    'UNKNOWN_EXTENSION_FIELD': 'EXTENSIONS',
    'UNSUPPORTED_OPENAPI_VERSION': 'OVERVIEW',
    'UNUSED_BACKEND': 'EXTENSIONS',
    'WILDCARD_NOT_LAST_SEGMENT': 'PATHS',
    'WILDCARD_SYNTAX_IN_OPENAPI3': 'PATHS',
    'YAML_ALIAS_TO_COLLECTION': 'LIMITS',
})


@dataclasses.dataclass(frozen=True)
class _Finding:
  """One result of a check."""

  rule: str
  severity: str
  message: str
  location: str
  doc: str
  # The part of API Gateway that reports an error. Warnings have none.
  source: str = ''


@dataclasses.dataclass
class _Validation:
  """The spec, the results, and the values that the checks share."""

  spec: dict[str, Any]
  # Whether the checks use the OpenAPI 3.x rules.
  v3: bool = True
  # The path of the spec file, and the normalized paths of every file of the
  # API config. A $ref to one of those files is valid.
  path: str = ''
  files: frozenset[str] = frozenset()
  findings: list[_Finding] = dataclasses.field(default_factory=list)
  base_path: str = ''
  backends: dict[str, dict[str, Any]] = dataclasses.field(default_factory=dict)
  path_translations: dict[str, str] = dataclasses.field(default_factory=dict)
  metric_names: set[str] = dataclasses.field(default_factory=set)
  limited_metrics: set[str] = dataclasses.field(default_factory=set)
  charged_metrics: set[str] = dataclasses.field(default_factory=set)
  # The metrics that the API documents of the config define, and the metrics
  # that their quota limits name. API Gateway merges them across documents.
  config_metrics: frozenset[str] = frozenset()
  config_limited_metrics: frozenset[str] = frozenset()
  schemes: dict[str, Any] = dataclasses.field(default_factory=dict)
  api_key_schemes: set[str] = dataclasses.field(default_factory=set)
  method_names: dict[str, str] = dataclasses.field(default_factory=dict)
  root_backend: str | None = None
  operation_backends: set[str] = dataclasses.field(default_factory=set)
  router_backends: set[str] = dataclasses.field(default_factory=set)
  query_operations: list[str] = dataclasses.field(default_factory=list)
  operation_count: int = 0
  # The MCP tools that the spec exposes, or None if MCP is off.
  exposed_tools: list[dict[str, str]] | None = None

  def add(
      self,
      rule: str,
      severity: str,
      message: str,
      location: str,
      source: str = '',
  ) -> None:
    """Adds a finding with the public page of its rule."""
    page = _PAGES[_RULE_PAGES.get(rule, 'LIMITS')][int(self.v3)]
    self.findings.append(
        _Finding(rule, severity, message, location, page, source)
    )

  def error(
      self, rule: str, message: str, location: str, source: str = _IMPORTER
  ) -> None:
    """Adds an error, and the part of API Gateway that reports it."""
    self.add(rule, _ERROR, message, location, source)

  def warn(self, rule: str, message: str, location: str) -> None:
    """Adds a warning."""
    self.add(rule, _WARNING, message, location)

  def by_version(
      self, rule: str, message: str, location: str, v2_note: str
  ) -> None:
    """Adds an error in OpenAPI 3.x, or a warning in OpenAPI 2.0."""
    if self.v3:
      self.error(rule, message, location)
    else:
      self.warn(rule, f'{message} {v2_note}', location)

  @property
  def errors(self) -> list[str]:
    return [f.message for f in self.findings if f.severity == _ERROR]

  @property
  def error_sources(self) -> list[str]:
    return [f.source for f in self.findings if f.severity == _ERROR]

  @property
  def warnings(self) -> list[str]:
    return [f.message for f in self.findings if f.severity == _WARNING]


@dataclasses.dataclass
class _McpState:
  """The MCP settings and the tools that the checks find."""

  global_enabled: bool = False
  is_object: bool = False
  explicit_opt_in: bool = False
  implicit_count: int = 0
  router_operations: list[str] = dataclasses.field(default_factory=list)
  tool_names: set[str] = dataclasses.field(default_factory=set)


def _load_spec(path: str) -> tuple[dict[str, Any], list[int]]:
  """Reads the spec file at path as JSON or YAML.

  Args:
    path: The path of the OpenAPI spec file.

  Returns:
    The parsed spec, and the line numbers of the YAML aliases to mappings or
    lists.

  Raises:
    OSError: The file cannot be read.
    RuntimeError: The file is not JSON, and PyYAML is not installed.
    ValueError: The file is not a JSON or YAML mapping.
  """
  with open(path, 'r', encoding='utf-8') as f:
    content = f.read()
  try:
    data = json.loads(content)
  except json.JSONDecodeError:
    pass
  except RecursionError as exc:
    raise ValueError(f'{path} is nested too deeply to parse.') from exc
  else:
    if not isinstance(data, dict):
      raise ValueError(f'{path} did not parse as a YAML/JSON mapping.')
    return data, []
  if not _HAS_YAML:
    raise RuntimeError(
        'PyYAML is required to parse YAML files. Install with: '
        'pip install "PyYAML>=6.0,<7.0". A JSON spec does not need PyYAML.'
    )
  # The C loader is much faster on a large spec. Both loaders are safe.
  loader_class = getattr(yaml, 'CSafeLoader', yaml.SafeLoader)
  try:
    data = yaml.load(content, Loader=loader_class)
    alias_lines = _collection_alias_lines(content, loader_class)
  except yaml.YAMLError as exc:
    raise ValueError(f'{path} is not valid JSON or YAML: {exc}') from exc
  if not isinstance(data, dict):
    raise ValueError(f'{path} did not parse as a YAML/JSON mapping.')
  return data, alias_lines


def _collection_alias_lines(content: str, loader_class: Any) -> list[int]:
  """Returns the line numbers of the YAML aliases to mappings or lists."""
  if '*' not in content:
    return []
  is_collection: dict[str, bool] = {}
  lines = []
  for event in yaml.parse(content, Loader=loader_class):
    if isinstance(event, yaml.AliasEvent):
      if is_collection.get(event.anchor):
        lines.append(event.start_mark.line + 1)
    elif isinstance(event, yaml.NodeEvent) and event.anchor:
      is_collection[event.anchor] = isinstance(
          event, (yaml.MappingStartEvent, yaml.SequenceStartEvent)
      )
  return lines


def _loc(*parts: Any) -> str:
  """Returns a location, such as paths./items/{id}.get.security[0]."""
  segments: list[str] = []
  for part in parts:
    if isinstance(part, int):
      segments.append(f'[{part}]')
    elif segments:
      segments.append(f'.{part}')
    else:
      segments.append(str(part))
  return ''.join(segments) or _DOCUMENT


def _is_data_key(key: str) -> bool:
  """Returns whether the value of key is data or a vendor extension."""
  return key in _DATA_KEYS or key.startswith('x-')


def _walk(node: Any) -> Iterator[tuple[tuple[Any, ...], dict[Any, Any]]]:
  """Yields the key path and the value of each mapping in node.

  The walk skips data values, such as examples, and vendor extensions. It
  visits each mapping and list one time, so YAML aliases cannot make it slow,
  and a recursive alias cannot make it loop.

  Args:
    node: A part of the OpenAPI spec.

  Yields:
    The keys and list indexes from node to the mapping, and the mapping.
  """
  seen: set[int] = set()
  stack: list[tuple[tuple[Any, ...], str, Any]] = [((), '', node)]
  while stack:
    parts, container_key, current = stack.pop()
    if not isinstance(current, (dict, list)) or id(current) in seen:
      continue
    seen.add(id(current))
    if isinstance(current, list):
      children: list[tuple[Any, Any]] = list(enumerate(current))
    else:
      yield parts, current
      children = [
          (str(key), value)
          for key, value in current.items()
          if container_key in _NAMED_MAPS or not _is_data_key(str(key))
      ]
    for key, value in reversed(children):
      child_key = key if isinstance(key, str) else ''
      stack.append(((*parts, key), child_key, value))


def _resolve(
    spec: dict[str, Any], obj: Any, percent_decode: bool = False
) -> Any:
  """Follows local '#/...' $ref pointers.

  Args:
    spec: The OpenAPI document.
    obj: The value to resolve. It can be a $ref object.
    percent_decode: Whether to percent-decode each pointer segment. API Gateway
      does this only for security scheme references.

  Returns:
    The target of the references, or obj if a reference does not resolve.
  """
  seen: set[str] = set()
  while isinstance(obj, dict) and isinstance(obj.get('$ref'), str):
    reference = obj['$ref']
    if not reference.startswith('#/') or reference in seen:
      return obj
    seen.add(reference)
    target: Any = spec
    for part in reference[2:].split('/'):
      if percent_decode:
        part = parse.unquote_plus(part)
      part = part.replace('~1', '/').replace('~0', '~')
      if not isinstance(target, dict) or part not in target:
        return obj
      target = target[part]
    obj = target
  return obj


def _as_number(value: Any) -> float | None:
  """Returns value as a number, or None if it is not a number."""
  if isinstance(value, bool):
    return None
  if isinstance(value, (int, float)):
    return float(value)
  if isinstance(value, str):
    try:
      return float(value)
    except ValueError:
      return None
  return None


def _as_integer(value: Any) -> int | None:
  """Returns value as an integer, or None if it is not an integer.

  API Gateway reads the protobuf JSON format. It also accepts an integral
  number, such as 100.0, and a number in a string, such as "100".

  Args:
    value: A value from the spec.

  Returns:
    The integer, or None.
  """
  if isinstance(value, int) and not isinstance(value, bool):
    return value
  number = _as_number(value)
  if number is None or not number.is_integer():
    return None
  return int(number)


def _method_name(operation_id: str) -> str:
  """Returns the method name that API Gateway derives from an operationId.

  API Gateway removes the characters other than letters, digits, and
  underscores, and then capitalizes the first letter. For example, getItem,
  GetItem, and get-Item all give GetItem.

  Args:
    operation_id: The operationId of an operation.

  Returns:
    The method name.
  """
  cleaned = _SPECIAL_CHARACTERS_RE.sub('', operation_id)
  return cleaned[:1].upper() + cleaned[1:]


def _sentence(text: str) -> str:
  """Returns text with a capital first letter, except for an x- extension."""
  if text.startswith('x-'):
    return text
  return text[:1].upper() + text[1:]


def _openapi_version(spec: dict[str, Any]) -> str:
  """Returns 2.0, 3.0.x, 3.1.x, or unknown for a parsed spec."""
  if 'swagger' in spec:
    return _OAS2_VERSION if str(spec['swagger']) == '2.0' else 'unknown'
  match = _OAS3_RE.fullmatch(str(spec.get('openapi', '')))
  return f'3.{match.group(1)}.x' if match else 'unknown'


def _unknown_fields(
    config: dict[Any, Any], allowed: frozenset[str]
) -> list[str]:
  """Returns the sorted keys of config that are not in allowed."""
  return sorted(str(key) for key in config if str(key) not in allowed)


def _unknown_fields_error(label: str, fields: list[str], hint: str) -> str:
  """Returns the error for fields that x-google-api-management rejects."""
  return (
      f'{label} has the fields {fields}, which OpenAPI 3.x does not support.'
      ' API Gateway then rejects the whole x-google-api-management block, and'
      f' it also reports each backend as not defined. {hint}'
  )


def _field(config: dict[str, Any], name: str, snake_name: str) -> Any:
  """Returns a field by its OpenAPI 3.x name or by its snake_case name."""
  return config[name] if name in config else config.get(snake_name)


def _backend_field_names(v3: bool) -> tuple[str, str, str]:
  """Returns the names of the audience, auth, and path translation fields."""
  if v3:
    return 'jwtAudience', 'disableAuth', 'pathTranslation'
  return 'jwt_audience', 'disable_auth', 'path_translation'


def _urlparse(url: str) -> parse.ParseResult | None:
  """Returns the parts of a URL, or None if it has a malformed [host]."""
  try:
    return parse.urlparse(url)
  except ValueError:
    return None


def _check_url(
    check: _Validation,
    url: str,
    label: str,
    location: str,
    rule: str,
) -> bool:
  """Checks a backend address or a JWKS URI for the common mistakes.

  The control plane rejects more addresses than the script checks.

  Args:
    check: The validation state.
    url: The URL to check.
    label: The name of the URL, for the messages.
    location: The location of the URL in the spec.
    rule: The rule ID of the findings.

  Returns:
    Whether the URL passed the checks.
  """
  if '{' in url or '}' in url:
    check.error(
        rule,
        f'{label} "{url}" has a {{placeholder}}. Replace it with the real'
        ' hostname.',
        location,
        _CONTROL_PLANE,
    )
    return False
  parsed = _urlparse(url)
  if (
      parsed is None
      or parsed.scheme.lower() not in _URL_SCHEMES
      or not parsed.hostname
  ):
    check.error(
        rule,
        f'{label} must be an HTTP or HTTPS URL with a hostname, got "{url}".',
        location,
        _CONTROL_PLANE if rule == 'JWKS_URI_INVALID' else _IMPORTER,
    )
    return False
  host = parsed.hostname.rstrip('.')
  try:
    ipaddress.ip_address(host)
  except ValueError:
    pass
  else:
    check.error(
        rule,
        f'{label} "{url}" uses an IP address. API Gateway routes only to a'
        ' hostname.',
        location,
        _CONTROL_PLANE,
    )
    return False
  if '.' not in host:
    check.error(
        rule,
        f'{label} "{url}" has a hostname with only one part, such as'
        ' localhost. Use a fully qualified hostname.',
        location,
        _CONTROL_PLANE,
    )
    return False
  return True


# Security.


def _requirement_types(
    check: _Validation, requirement: dict[Any, Any], where: str, location: str
) -> list[Any]:
  """Returns the scheme types of one security requirement.

  Args:
    check: The validation state. It gets a finding for each undefined scheme.
    requirement: One requirement object of a "security" list.
    where: The name of the "security" list, for the messages.
    location: The location of the "security" list.

  Returns:
    The type of each defined scheme in the requirement.
  """
  scheme_types = []
  for raw_name in requirement:
    scheme = check.schemes.get(str(raw_name))
    if isinstance(scheme, dict):
      scheme_types.append(scheme.get('type'))
    elif check.v3:
      check.error(
          'UNDEFINED_SECURITY_SCHEME',
          f'The "security" list of {where} names the security scheme'
          f' "{raw_name}", which components.securitySchemes does not define.'
          ' API Gateway rejects the API config.',
          location,
      )
    else:
      check.warn(
          'UNDEFINED_SECURITY_SCHEME',
          f'The "security" list of {where} names the security scheme'
          f' "{raw_name}", which securityDefinitions does not define. API'
          ' Gateway accepts the API config with no error, but the public'
          ' documentation says that each requirement needs a definition.'
          ' Define the scheme, or remove the requirement.',
          location,
      )
  return scheme_types


_V2_SECURITY_NOTE = (
    'API Gateway accepts it in OpenAPI 2.0, but the public documentation says'
    ' that it is not supported, and OpenAPI 3.x rejects it.'
)


def _check_security_list(
    check: _Validation, security: Any, where: str, location: str
) -> None:
  """Checks a security list against the API Gateway rules.

  Args:
    check: The validation state.
    security: The value of a "security" list.
    where: The name of the "security" list, for the messages.
    location: The location of the "security" list.
  """
  if not isinstance(security, list):
    return
  requirements = [
      _requirement_types(check, requirement, where, location)
      for requirement in security
      if isinstance(requirement, dict) and requirement
  ]
  if any(scheme_types.count('oauth2') > 1 for scheme_types in requirements):
    check.error(
        'OAUTH_LOGICAL_AND',
        f'The "security" list of {where} puts two JWT (oauth2) schemes in one'
        ' requirement object (AND). API Gateway rejects it. Put each JWT'
        ' scheme in its own requirement object (OR).',
        location,
    )
  has_empty = any(
      isinstance(requirement, dict) and not requirement
      for requirement in security
  )
  if has_empty:
    if any('oauth2' in scheme_types for scheme_types in requirements):
      check.by_version(
          'OPTIONAL_SECURITY_WITH_OAUTH',
          f'The "security" list of {where} has an empty requirement ({{}})'
          ' that makes a JWT (oauth2) scheme optional. API Gateway supports'
          ' optional security only for API keys.',
          location,
          _V2_SECURITY_NOTE,
      )
    return
  with_key = ['apiKey' in scheme_types for scheme_types in requirements]
  if any(with_key) and not all(with_key):
    check.by_version(
        'API_KEY_IN_LOGICAL_OR',
        f'The "security" list of {where} has alternative (OR) requirements,'
        ' and only some of them have an API key scheme. API Gateway supports'
        ' an OR only if every alternative has an API key scheme, or none of'
        ' them has one.',
        location,
        _V2_SECURITY_NOTE,
    )


def _requires_api_key(security: Any, api_key_schemes: set[str]) -> bool:
  """Returns whether every alternative of a security list has an API key."""
  if not isinstance(security, list) or not security:
    return False
  return all(
      isinstance(requirement, dict)
      and any(str(name) in api_key_schemes for name in requirement)
      for requirement in security
  )


def _check_security(check: _Validation) -> None:
  """Checks the security schemes and the root security list."""
  if check.v3:
    components = check.spec.get('components')
    schemes = (
        components.get('securitySchemes')
        if isinstance(components, dict)
        else None
    )
    parent = ('components', 'securitySchemes')
  else:
    schemes = check.spec.get('securityDefinitions')
    parent = ('securityDefinitions',)
  raw_schemes = schemes if isinstance(schemes, dict) else {}
  check.schemes = {}
  checked_schemes: set[int] = set()
  ref_entries: list[tuple[str, str, dict[str, Any]]] = []
  for raw_name, raw_scheme in raw_schemes.items():
    name = str(raw_name)
    location = _loc(*parent, name)
    if not isinstance(raw_scheme, dict):
      check.schemes[name] = raw_scheme
      check.error(
          'INVALID_STRUCTURE',
          f'Security scheme "{name}" must be a mapping.',
          location,
      )
      continue
    if check.v3 and '$ref' in raw_scheme:
      ref_entries.append((name, location, raw_scheme))
      continue
    check.schemes[name] = raw_scheme
    checked_schemes.add(id(raw_scheme))
    _check_security_scheme(check, name, location, raw_scheme)
  for name, location, raw_scheme in ref_entries:
    resolved = _resolve(check.spec, raw_scheme, percent_decode=True)
    check.schemes[name] = resolved
    if not isinstance(resolved, dict) or '$ref' in resolved:
      continue
    if id(resolved) in checked_schemes:
      if resolved.get('type') == 'apiKey' and _is_api_key_form(resolved):
        check.api_key_schemes.add(name)
      continue
    checked_schemes.add(id(resolved))
    _check_security_scheme(check, name, location, resolved)
  _check_security_list(
      check, check.spec.get('security'), 'the root', 'security'
  )


def _check_security_scheme(
    check: _Validation, name: str, location: str, scheme: dict[str, Any]
) -> None:
  """Checks one security scheme definition."""
  if check.v3:
    _check_v2_auth_extensions(check, name, location, scheme)
  if scheme.get('type') == 'apiKey':
    _check_api_key_scheme(check, name, location, scheme)
  elif scheme.get('type') == 'oauth2':
    _check_scopes(check, name, location, scheme)
    if check.v3:
      _check_oauth_scheme(check, name, location, scheme)
    else:
      _check_v2_oauth_scheme(check, name, location, scheme)


def _check_v2_auth_extensions(
    check: _Validation, name: str, location: str, scheme: dict[str, Any]
) -> None:
  """Checks an OpenAPI 3.x scheme for the OpenAPI 2.0 JWT extensions."""
  for old_extension, new_field in _V2_AUTH_EXTENSIONS.items():
    if old_extension in scheme:
      check.error(
          'OPENAPI2_EXTENSION',
          f'Security scheme "{name}" uses the OpenAPI 2.0 extension'
          f' "{old_extension}". API Gateway rejects it in OpenAPI 3.x. Move'
          f' the value to "x-google-auth.{new_field}".',
          _loc(location, old_extension),
      )


def _is_api_key_form(scheme: dict[str, Any]) -> bool:
  """Returns whether an apiKey scheme uses an API Gateway key form."""
  return (
      str(scheme.get('in', '')).lower(),
      str(scheme.get('name', '')).lower(),
  ) in _API_KEY_FORMS


def _check_api_key_scheme(
    check: _Validation, name: str, location: str, scheme: dict[str, Any]
) -> None:
  """Records an API key scheme that API Gateway reads, or warns."""
  if _is_api_key_form(scheme):
    check.api_key_schemes.add(name)
    return
  key_location = str(scheme.get('in', ''))
  key_name = str(scheme.get('name', ''))
  check.warn(
      'IGNORED_API_KEY_SCHEME',
      f'API key scheme "{name}" uses the name "{key_name}" in'
      f' "{key_location}". API Gateway ignores this scheme, so an operation'
      ' that requires only this scheme accepts calls without a key. Use'
      ' x-api-key in a header, or key or api_key in the query.',
      location,
  )


def _check_scopes(
    check: _Validation, name: str, location: str, scheme: dict[str, Any]
) -> None:
  """Warns if a JWT scheme defines OAuth scopes."""
  if check.v3:
    flows = scheme.get('flows')
    has_scopes = isinstance(flows, dict) and any(
        isinstance(flow, dict) and flow.get('scopes') for flow in flows.values()
    )
  else:
    has_scopes = bool(scheme.get('scopes'))
  if has_scopes:
    check.warn(
        'SCOPES_NOT_ENFORCED',
        f'Security scheme "{name}" defines OAuth scopes. API Gateway does'
        ' not check scopes. Check them in the backend if you need them.',
        location,
    )


def _check_oauth_scheme(
    check: _Validation, name: str, location: str, scheme: dict[str, Any]
) -> None:
  """Checks the x-google-auth extension of an OpenAPI 3.x JWT scheme."""
  auth = scheme.get('x-google-auth')
  if auth is None:
    if not any(old in scheme for old in _V2_AUTH_EXTENSIONS):
      check.error(
          'JWT_WITHOUT_JWKS_URI',
          f'Security scheme "{name}" is oauth2 without x-google-auth. API'
          ' Gateway adds a JWT provider for every oauth2 scheme, even for a'
          ' scheme that no operation uses, and it rejects a provider without'
          ' a JWKS URI. Add x-google-auth with issuer, jwksUri, and'
          ' audiences, or remove the scheme.',
          location,
          _CONTROL_PLANE,
      )
    return
  label = f'x-google-auth of security scheme "{name}"'
  auth_location = _loc(location, 'x-google-auth')
  if not isinstance(auth, dict):
    check.error('GOOGLE_AUTH_INVALID', f'{label} must be a mapping.', location)
    return
  unknown = _unknown_fields(auth, _AUTH_FIELDS)
  if unknown:
    check.error(
        'GOOGLE_AUTH_INVALID',
        f'{label} has the fields {unknown}. API Gateway rejects the API'
        ' config. x-google-auth has only issuer, jwksUri, audiences, and'
        ' jwtLocations.',
        auth_location,
    )
  audiences = auth.get('audiences')
  if audiences is not None and not isinstance(audiences, list):
    check.error(
        'GOOGLE_AUTH_INVALID',
        f'{label}: audiences must be a list, not a comma-separated string'
        ' (the OpenAPI 2.0 form).',
        _loc(auth_location, 'audiences'),
    )
  _check_jwks_uri(
      check,
      _field(auth, 'jwksUri', 'jwks_uri'),
      label,
      _loc(auth_location, 'jwksUri'),
      'jwksUri',
  )


def _check_v2_oauth_scheme(
    check: _Validation, name: str, location: str, scheme: dict[str, Any]
) -> None:
  """Checks the JWKS URI of an OpenAPI 2.0 JWT scheme."""
  jwks_uri = scheme.get('x-google-jwks_uri', scheme.get('x-jwks_uri'))
  _check_jwks_uri(
      check,
      jwks_uri,
      f'security definition "{name}"',
      _loc(location, 'x-google-jwks_uri'),
      'x-google-jwks_uri',
  )


def _check_jwks_uri(
    check: _Validation, jwks_uri: Any, label: str, location: str, field: str
) -> None:
  """Checks that a JWT scheme has a valid JWKS URI."""
  if not jwks_uri:
    check.error(
        'JWT_WITHOUT_JWKS_URI',
        f'{_sentence(label)} has no {field}. API Gateway rejects a JWT'
        ' provider without a JWKS URI, even for a scheme that no operation'
        f' uses. Set {field} to the URL of the public keys of the issuer.',
        location,
        _CONTROL_PLANE,
    )
  elif isinstance(jwks_uri, str):
    _check_url(
        check, jwks_uri, f'The {field} of {label}', location, 'JWKS_URI_INVALID'
    )


# Spec structure, version, and the extensions of the other version.


def _check_structure(check: _Validation) -> None:
  """Checks that the main parts of the spec have the right JSON types.

  A part with the wrong type gets one error, and the other checks skip it.

  Args:
    check: The validation state.
  """
  spec = check.spec
  if check.v3:
    parts = (('paths', dict), ('servers', list), ('components', dict))
  else:
    parts = (('paths', dict), ('securityDefinitions', dict))
  for name, expected in parts:
    if name in spec and not isinstance(spec[name], expected):
      kind = 'a mapping' if expected is dict else 'a list'
      check.error(
          'INVALID_STRUCTURE',
          f'"{name}" must be {kind}. API Gateway rejects the spec.',
          name,
      )
  components = spec.get('components')
  if (
      check.v3
      and isinstance(components, dict)
      and 'securitySchemes' in components
      and not isinstance(components['securitySchemes'], dict)
  ):
    check.error(
        'INVALID_STRUCTURE',
        '"components.securitySchemes" must be a map from each scheme name'
        ' to the scheme. API Gateway rejects the spec.',
        'components.securitySchemes',
    )


def _check_version_and_root_extensions(check: _Validation) -> None:
  """Checks the openapi version and the extensions at the root."""
  version = str(check.spec.get('openapi', ''))
  if not _OAS3_RE.fullmatch(version):
    check.error(
        'UNSUPPORTED_OPENAPI_VERSION',
        'Expected openapi version 3.0.x or 3.1.x (for example, 3.0.4 or'
        f' 3.1.0), got "{version}".',
        'openapi',
    )
  for extension, change in _V2_ROOT_EXTENSIONS.items():
    if extension in check.spec:
      check.error(
          'OPENAPI2_EXTENSION',
          f'Found the OpenAPI 2.0 extension "{extension}" at the root. API'
          f' Gateway rejects it in OpenAPI 3.x. {change}',
          extension,
      )
  for extension, change in _V2_BACKEND_EXTENSIONS.items():
    if extension in check.spec:
      check.warn(
          'OPENAPI2_EXTENSION_IGNORED',
          f'Found the OpenAPI 2.0 extension "{extension}" at the root. API'
          f' Gateway ignores it there in OpenAPI 3.x. {change}',
          extension,
      )


def _check_v2_version_and_extensions(check: _Validation) -> None:
  """Checks the swagger version and the OpenAPI 3.x extensions in 2.0."""
  version = str(check.spec.get('swagger'))
  if version != _OAS2_VERSION:
    check.error(
        'UNSUPPORTED_OPENAPI_VERSION',
        f'Expected swagger: "2.0", got "{version}".',
        'swagger',
    )
  for parts, node in _walk(check.spec):
    for key in node:
      change = _V3_EXTENSIONS.get(str(key))
      if change is None:
        continue
      location = _loc(*parts, str(key))
      check.warn(
          'OPENAPI3_EXTENSION_IN_OPENAPI2',
          f'Found the OpenAPI 3.x extension "{key}" at {location}. The public'
          ' documentation describes it only for OpenAPI 3.x, so do not rely'
          f' on it in an OpenAPI 2.0 spec. {change}',
          location,
      )


def _check_root_quota(check: _Validation) -> None:
  """Checks for an x-google-quota at the root, which API Gateway ignores."""
  if 'x-google-quota' in check.spec:
    check.error(
        'QUOTA_IGNORED',
        'Found x-google-quota at the root. API Gateway accepts it, but'
        ' ignores it, so no quota applies. Set x-google-quota on each'
        ' operation.',
        'x-google-quota',
        _IGNORED,
    )


def _check_aliases(check: _Validation, alias_lines: list[int]) -> None:
  """Checks for YAML aliases to mappings or lists."""
  if not alias_lines:
    return
  lines = ', '.join(str(line) for line in alias_lines[:_MAX_ALIAS_LINES])
  more = ', and more' if len(alias_lines) > _MAX_ALIAS_LINES else ''
  check.error(
      'YAML_ALIAS_TO_COLLECTION',
      f'Found {len(alias_lines)} YAML alias(es) to a mapping or a list, at'
      f' lines {lines}{more}. API Gateway rejects such an alias with "string'
      ' found, object expected" or "string found, array expected", and the'
      ' error does not name the alias. Use a $ref, or copy the value. If a'
      ' program writes the YAML, turn off aliases, for example with a PyYAML'
      ' Dumper whose ignore_aliases() returns True. Aliases to single values'
      ' are valid.',
      f'line {alias_lines[0]}',
  )


def _check_schemas_and_refs(check: _Validation) -> None:
  """Checks schema type lists and $ref values."""
  for parts, node in _walk(check.spec):
    location = _loc(*parts)
    node_type = node.get('type')
    if check.v3 and isinstance(node_type, list) and len(node_type) > 1:
      check.error(
          'SCHEMA_TYPE_LIST',
          f'The schema at {location} has more than one type'
          f' ({json.dumps(node_type)}). API Gateway rejects a type list. Give'
          ' the schema one type.',
          location,
      )
    reference = node.get('$ref')
    if isinstance(reference, str):
      _check_ref(check, location, reference)


def _check_ref(check: _Validation, location: str, reference: str) -> None:
  """Checks one $ref value."""
  if reference.startswith('#/definitions/') and check.v3:
    check.error(
        'DEFINITIONS_REF',
        f'The $ref "{reference}" at {location} uses the OpenAPI 2.0 path'
        ' #/definitions/. Move the schema to components.schemas, and use'
        ' #/components/schemas/{name}.',
        location,
    )
    return
  if reference.startswith('#'):
    return
  parsed = _urlparse(reference)
  local = '#/components/schemas' if check.v3 else '#/definitions'
  if parsed is None or parsed.scheme or parsed.netloc:
    check.error(
        'EXTERNAL_REF',
        f'The $ref "{reference}" at {location} points to a URL. API Gateway'
        f' accepts only local references. Copy the schema, and use a {local}'
        ' reference.',
        location,
    )
  else:
    _check_file_ref(check, location, reference, parsed.path, local)


def _check_file_ref(
    check: _Validation,
    location: str,
    reference: str,
    file_part: str,
    local: str,
) -> None:
  """Checks a $ref to another file."""
  in_config = _is_config_file(check, file_part)
  if in_config and not check.v3 and not file_part.startswith(('./', '../')):
    check.error(
        'FILE_REF',
        f'The $ref "{reference}" at {location} points to another file. In'
        ' OpenAPI 2.0, API Gateway reads a $ref that does not start with "./"'
        ' or "../" as a schema name in #/definitions/, so it rejects this'
        ' reference even when you upload both files. Copy the schema into'
        ' "definitions", and use a local #/definitions reference.',
        location,
    )
  elif in_config:
    check.warn(
        'FILE_REF',
        f'The $ref "{reference}" at {location} points to another file of'
        ' this API config. API Gateway resolves it only when both files are'
        f' in the same API config. Prefer a local {local} reference.',
        location,
    )
  else:
    check.error(
        'FILE_REF',
        f'The $ref "{reference}" at {location} points to another file. API'
        ' Gateway rejects it with "Unable to load RELATIVE ref" if that file'
        ' is not in the same API config. Copy the schema and use a local'
        f' {local} reference, or upload both files in the same'
        ' --openapi-spec list and pass each file with --spec.',
        location,
    )


def _is_config_file(check: _Validation, file_part: str) -> bool:
  """Returns whether a relative $ref file is one of the files of the config."""
  if not check.path or not file_part:
    return False
  base = os.path.dirname(os.path.abspath(check.path))
  target = os.path.normpath(os.path.join(base, parse.unquote(file_part)))
  return target in check.files


# Servers (OpenAPI 3.x).


def _check_servers(check: _Validation) -> None:
  """Checks the servers list, and records the base path."""
  servers = check.spec.get('servers')
  if not isinstance(servers, list) or not servers:
    return
  if not all(isinstance(server, dict) for server in servers):
    check.error(
        'INVALID_STRUCTURE',
        'Each "servers" entry must be a mapping with a "url". API Gateway'
        ' rejects the spec.',
        'servers',
    )
    return
  endpoint_indexes = [
      index
      for index, server in enumerate(servers)
      if 'x-google-endpoint' in server
  ]
  if not endpoint_indexes:
    check.warn(
        'NO_ENDPOINT_SERVER',
        'No servers entry has x-google-endpoint, so API Gateway ignores'
        ' "servers" and applies no base path. Add "x-google-endpoint: {}" to'
        ' the server whose URL path is the base path.',
        'servers',
    )
    return
  if len(endpoint_indexes) > 1:
    check.error(
        'MULTIPLE_ENDPOINT_SERVERS',
        f'Found {len(endpoint_indexes)} servers with "x-google-endpoint". API'
        ' Gateway permits at most one.',
        'servers',
    )
  index = endpoint_indexes[0]
  server = servers[index]
  if 'url' in server:
    check.base_path = _server_base_path(
        check, server['url'], _loc('servers', index, 'url')
    )
  _check_endpoint(
      check,
      server.get('x-google-endpoint'),
      _loc('servers', index, 'x-google-endpoint'),
  )


def _check_endpoint(check: _Validation, endpoint: Any, location: str) -> None:
  """Checks the x-google-endpoint extension of a server."""
  if endpoint is None:
    return
  if not isinstance(endpoint, dict):
    check.error(
        'ENDPOINT_INVALID',
        'x-google-endpoint must be a mapping, such as {} or {allowCors:'
        ' true}. API Gateway rejects another value.',
        location,
    )
    return
  unknown = _unknown_fields(endpoint, _ENDPOINT_FIELDS)
  if unknown:
    check.error(
        'ENDPOINT_INVALID',
        f'x-google-endpoint has the fields {unknown}. API Gateway rejects the'
        ' API config. In OpenAPI 3.x, x-google-endpoint has only allowCors'
        ' and target. Remove the other fields, such as the OpenAPI 2.0'
        ' "name".',
        location,
    )
  if _field(endpoint, 'allowCors', 'allow_cors'):
    check.warn(
        'ALLOW_CORS',
        'x-google-endpoint sets allowCors: true. API Gateway then passes CORS'
        ' requests, including OPTIONS preflight requests, to the backend. It'
        ' does not add CORS headers, so the backend must answer them.',
        location,
    )


def _server_base_path(check: _Validation, url: Any, location: str) -> str:
  """Checks the URL of the server with x-google-endpoint.

  Args:
    check: The validation state.
    url: The value of the "url" field of the server.
    location: The location of the URL in the spec.

  Returns:
    The base path that the URL gives, without a trailing "/".
  """
  if not isinstance(url, str):
    check.error(
        'INVALID_SERVER_URL',
        'The server with x-google-endpoint has a null url. Set it to a base'
        ' path, such as /v1, or to an HTTPS URL.',
        location,
    )
    return ''
  if '{' in url or '}' in url or any(char.isspace() for char in url):
    check.error(
        'INVALID_SERVER_URL',
        f'The server url "{url}" has a {{variable}} or a space. API Gateway'
        ' does not support server variables. Replace each {placeholder} with'
        ' its value.',
        location,
    )
    return ''
  if not url or url.startswith('/'):
    return url.rstrip('/')
  parsed = _urlparse(url)
  if (
      parsed is None
      or parsed.scheme.lower() not in _URL_SCHEMES
      or not parsed.hostname
  ):
    check.error(
        'INVALID_SERVER_URL',
        f'The server url "{url}" must be an HTTPS URL or a relative path'
        ' that starts with "/", such as /v1.',
        location,
    )
    return ''
  try:
    port = parsed.port
  except ValueError:
    port = -1
  if port is not None:
    check.error(
        'SERVER_URL_CUSTOM_PORT',
        f'The server url "{url}" has a custom port. API Gateway does not'
        ' support custom ports.',
        location,
    )
    return ''
  return parsed.path.rstrip('/')


# x-google-api-management and backends.


def _check_management(check: _Validation) -> None:
  """Checks the root x-google-api-management extension."""
  if 'x-google-api-management' not in check.spec:
    check.error(
        'MISSING_API_MANAGEMENT',
        'Missing the required root "x-google-api-management" mapping with'
        ' "backends".',
        'x-google-api-management',
        _CONTROL_PLANE,
    )
    return
  management = check.spec['x-google-api-management']
  if not isinstance(management, dict):
    check.error(
        'INVALID_STRUCTURE',
        'x-google-api-management must be a mapping.',
        'x-google-api-management',
    )
    return
  unknown = _unknown_fields(management, _MANAGEMENT_FIELDS)
  if unknown:
    check.error(
        'UNKNOWN_EXTENSION_FIELD',
        _unknown_fields_error(
            'x-google-api-management',
            unknown,
            'Use backends, metrics, quota, apiName, mcp, ai, or modelRouter.',
        ),
        'x-google-api-management',
    )
  check.router_backends = _router_backends(management.get('ai'))
  _check_backends(check, management.get('backends'))
  _check_metrics(check, management.get('metrics'))
  _check_limits(check, management.get('quota'))


def _router_backends(ai: Any) -> set[str]:
  """Returns the backend names that the model routers in ai use.

  Args:
    ai: The value of x-google-api-management.ai.

  Returns:
    The value of each "backend" field in ai.
  """
  names: set[str] = set()
  seen: set[int] = set()
  stack = [ai]
  while stack:
    node = stack.pop()
    if not isinstance(node, (dict, list)) or id(node) in seen:
      continue
    seen.add(id(node))
    if isinstance(node, list):
      stack.extend(node)
      continue
    if isinstance(node.get('backend'), str):
      names.add(node['backend'])
    stack.extend(node.values())
  return names


def _check_backends(check: _Validation, backends: Any) -> None:
  """Checks x-google-api-management.backends, and records the valid ones."""
  location = 'x-google-api-management.backends'
  if not backends:
    check.error(
        'MISSING_BACKENDS',
        '"x-google-api-management.backends" must define at least one named'
        ' backend.',
        location,
        _CONTROL_PLANE,
    )
    return
  if not isinstance(backends, dict):
    check.error(
        'INVALID_STRUCTURE',
        '"x-google-api-management.backends" must be a map from each backend'
        ' name to its settings, not a list.',
        location,
    )
    return
  for raw_name, config in backends.items():
    name = str(raw_name)
    backend_location = _loc(location, name)
    if not isinstance(config, dict):
      check.error(
          'INVALID_STRUCTURE',
          f'Backend "{name}" must be a mapping.',
          backend_location,
      )
      continue
    check.backends[name] = config
    _check_backend_fields(check, name, backend_location, config)
    _check_backend_values(
        check,
        f'backend "{name}"',
        backend_location,
        config,
        model_router=name in check.router_backends,
    )


def _check_backend_fields(
    check: _Validation, name: str, location: str, config: dict[str, Any]
) -> None:
  """Checks the field names of one OpenAPI 3.x backend."""
  unknown = _unknown_fields(config, _BACKEND_FIELDS)
  if unknown:
    check.error(
        'UNKNOWN_EXTENSION_FIELD',
        _unknown_fields_error(
            f'Backend "{name}"',
            unknown,
            'A backend has only address, jwtAudience, disableAuth,'
            ' pathTranslation, deadline, and protocol.',
        ),
        location,
    )
  for snake_field, camel_field in _SNAKE_CASE_BACKEND_FIELDS.items():
    if snake_field in config:
      check.warn(
          'SNAKE_CASE_FIELD',
          f'Backend "{name}" uses the OpenAPI 2.0 field name'
          f' "{snake_field}". Use "{camel_field}", as the OpenAPI 3.x'
          ' documentation shows.',
          _loc(location, snake_field),
      )


def _check_backend_values(
    check: _Validation,
    label: str,
    location: str,
    config: dict[str, Any],
    model_router: bool = False,
) -> None:
  """Checks the values of one backend in OpenAPI 2.0 or 3.x.

  Args:
    check: The validation state.
    label: The name of the backend, for the messages.
    location: The location of the backend in the spec.
    config: The backend settings.
    model_router: Whether a model router uses the backend.
  """
  audience, disable, _ = _backend_field_names(check.v3)
  if (
      _field(config, 'jwtAudience', 'jwt_audience') is not None
      and _field(config, 'disableAuth', 'disable_auth') is not None
  ):
    check.error(
        'JWT_AUDIENCE_AND_DISABLE_AUTH',
        f'{_sentence(label)} sets both {audience} and {disable}. API Gateway'
        ' rejects the API config. Set only one of them.',
        location,
    )
  _check_backend_address(check, label, location, config, model_router)
  _check_backend_settings(check, label, location, config)


def _check_backend_address(
    check: _Validation,
    label: str,
    location: str,
    config: dict[str, Any],
    model_router: bool,
) -> None:
  """Checks the address of one backend, and the settings that use it."""
  address = config.get('address')
  address_location = _loc(location, 'address')
  if not isinstance(address, str) or not address:
    check.error(
        'BACKEND_ADDRESS_MISSING',
        f'{_sentence(label)} is missing a required "address".',
        location,
        _CONTROL_PLANE,
    )
    return
  parsed = _urlparse(address)
  protocol = str(config.get('protocol', '')).lower()
  if protocol == 'h2' and parsed and parsed.scheme.lower() == 'http':
    check.error(
        'H2_WITH_HTTP',
        f'{_sentence(label)} sets protocol "h2" with an http:// address. API'
        ' Gateway allows "h2" only for https:// backends.',
        location,
    )
  if (
      not _check_url(
          check,
          address,
          f'The address of {label}',
          address_location,
          'BACKEND_ADDRESS_INVALID',
      )
      or parsed is None
  ):
    return
  hostname = (parsed.hostname or '').rstrip('.').lower()
  if not model_router and (
      hostname == 'googleapis.com' or hostname.endswith('.googleapis.com')
  ):
    check.warn(
        'GOOGLEAPIS_BACKEND',
        f'The address of {label} is the Google API host "{hostname}". API'
        ' Gateway accepts the API config, but it does not support a backend'
        ' that is another Google Cloud API, so calls can fail at run time.'
        ' Route the backend to your own service.',
        address_location,
    )
  _check_cloud_run_audience(check, label, location, config, parsed)


def _check_cloud_run_audience(
    check: _Validation,
    label: str,
    location: str,
    config: dict[str, Any],
    parsed: parse.ParseResult,
) -> None:
  """Warns if a Cloud Run address has a path and no JWT audience."""
  audience, _, _ = _backend_field_names(check.v3)
  hostname = parsed.hostname or ''
  if (
      hostname.endswith('.run.app')
      and parsed.path.strip('/')
      and _field(config, 'jwtAudience', 'jwt_audience') is None
      and not _field(config, 'disableAuth', 'disable_auth')
  ):
    check.warn(
        'CLOUD_RUN_AUDIENCE',
        f'{_sentence(label)} has a path in its Cloud Run address and no'
        f' {audience}. The default audience is the full address, but Cloud'
        f' Run expects its service URL. Set {audience} to'
        f' "{parsed.scheme}://{hostname}".',
        location,
    )


def _check_backend_settings(
    check: _Validation, label: str, location: str, config: dict[str, Any]
) -> None:
  """Checks the path translation, protocol, and deadline of one backend."""
  _, _, translation_name = _backend_field_names(check.v3)
  path_translation = _field(config, 'pathTranslation', 'path_translation')
  if (
      path_translation is not None
      and path_translation not in _PATH_TRANSLATIONS
  ):
    check.error(
        'INVALID_BACKEND_VALUE',
        f'{_sentence(label)} has {translation_name} "{path_translation}". Use'
        ' APPEND_PATH_TO_ADDRESS or CONSTANT_ADDRESS.',
        location,
    )
  protocol = config.get('protocol')
  if protocol is not None and str(protocol).lower() not in _PROTOCOLS:
    check.error(
        'INVALID_BACKEND_VALUE',
        f'{_sentence(label)} has protocol "{protocol}". Use "http/1.1" or'
        ' "h2".',
        location,
    )
  if 'deadline' in config:
    _check_deadline(check, label, _loc(location, 'deadline'), config)


def _check_deadline(
    check: _Validation, label: str, location: str, config: dict[str, Any]
) -> None:
  """Checks the deadline of one backend."""
  deadline = _as_number(config['deadline'])
  if deadline is None:
    check.error(
        'INVALID_BACKEND_VALUE',
        f'The deadline of {label} must be a number.',
        location,
    )
  elif deadline > _MAX_DEADLINE_SECONDS:
    check.error(
        'DEADLINE_ABOVE_MAX',
        f'The deadline of {label} is {deadline:g} seconds. The maximum is'
        f' {_MAX_DEADLINE_SECONDS}.',
        location,
        _CONTROL_PLANE,
    )
  elif deadline > _MAX_NON_STREAMING_DEADLINE_SECONDS:
    check.warn(
        'DEADLINE_ABOVE_NON_STREAMING_MAX',
        f'The deadline of {label} is {deadline:g} seconds. API Gateway'
        ' accepts the API config, but a gateway that does not stream rejects'
        f' a value above {_MAX_NON_STREAMING_DEADLINE_SECONDS} when you'
        ' create or update the gateway. A streaming gateway accepts up to'
        f' {_MAX_DEADLINE_SECONDS}.',
        location,
    )


def _check_metrics(check: _Validation, metrics: Any) -> None:
  """Checks x-google-api-management.metrics, and records the metric names."""
  if metrics is None:
    return
  location = 'x-google-api-management.metrics'
  if not isinstance(metrics, dict):
    check.error(
        'INVALID_QUOTA',
        '"x-google-api-management.metrics" must be a map from each metric'
        ' name to its settings, such as {read-requests: {displayName: "Read'
        ' requests"}}, not a list (the OpenAPI 2.0 form).',
        location,
    )
    return
  for raw_name, config in metrics.items():
    name = str(raw_name)
    check.metric_names.add(name)
    if config is None:
      continue
    if not isinstance(config, dict):
      check.error(
          'INVALID_QUOTA',
          f'Metric "{name}" must be a mapping.',
          _loc(location, name),
      )
      continue
    unknown = _unknown_fields(config, _METRIC_FIELDS)
    if unknown:
      check.error(
          'UNKNOWN_EXTENSION_FIELD',
          _unknown_fields_error(
              f'Metric "{name}"',
              unknown,
              'A metric has only displayName. The map key is the metric'
              ' name, and API Gateway sets the value type and the kind.',
          ),
          _loc(location, name),
      )


def _check_limits(check: _Validation, quota: Any) -> None:
  """Checks x-google-api-management.quota.limits."""
  if quota is None:
    return
  location = 'x-google-api-management.quota'
  if not isinstance(quota, dict):
    check.error(
        'INVALID_QUOTA',
        '"x-google-api-management.quota" must be a mapping.',
        location,
    )
    return
  unknown = _unknown_fields(quota, _QUOTA_FIELDS)
  if unknown:
    check.error(
        'UNKNOWN_EXTENSION_FIELD',
        _unknown_fields_error(
            'x-google-api-management.quota', unknown, 'Use only "limits".'
        ),
        location,
    )
  limits = quota.get('limits')
  if limits is None:
    return
  if not isinstance(limits, dict):
    check.error(
        'INVALID_QUOTA',
        '"x-google-api-management.quota.limits" must be a map from each limit'
        ' name to {metric, values}, not a list (the OpenAPI 2.0 form).',
        _loc(location, 'limits'),
    )
    return
  for raw_name, limit in limits.items():
    _check_limit(
        check, str(raw_name), _loc(location, 'limits', str(raw_name)), limit
    )


def _check_limit(
    check: _Validation, name: str, location: str, limit: Any
) -> None:
  """Checks one quota limit, and records the metric that it limits."""
  if not isinstance(limit, dict):
    check.error(
        'INVALID_QUOTA', f'Quota limit "{name}" must be a mapping.', location
    )
    return
  unknown = _unknown_fields(limit, _LIMIT_FIELDS)
  if unknown:
    check.error(
        'UNKNOWN_EXTENSION_FIELD',
        _unknown_fields_error(
            f'Quota limit "{name}"',
            unknown,
            'A quota limit has only metric and values. API Gateway uses the'
            ' unit 1/min/{project}.',
        ),
        location,
    )
  metric = str(limit.get('metric'))
  if metric in check.metric_names or metric in check.config_metrics:
    check.limited_metrics.add(metric)
  else:
    check.error(
        'UNDEFINED_METRIC',
        f'Quota limit "{name}" names the metric "{metric}", which'
        ' x-google-api-management.metrics does not define.',
        location,
    )
  values = limit.get('values')
  if isinstance(values, dict):
    check.error(
        'INVALID_QUOTA',
        f'Quota limit "{name}" sets values as a map {values}. In OpenAPI 3.x,'
        ' values is a plain integer, such as "values: 100".',
        location,
    )
  elif _as_integer(values) is None:
    check.error(
        'INVALID_QUOTA',
        f'Quota limit "{name}" must set values to an integer.',
        location,
    )


def _check_root_backend(check: _Validation) -> None:
  """Checks the root x-google-backend, and records the backend name."""
  root_backend = check.spec.get('x-google-backend')
  if root_backend is None:
    return
  if not check.v3:
    _check_v2_backend(check, 'x-google-backend', 'x-google-backend', None)
    return
  if isinstance(root_backend, dict):
    check.error(
        'INLINE_BACKEND_OBJECT',
        'The root "x-google-backend" is an inline object (the OpenAPI 2.0'
        ' form). Define the backend under x-google-api-management.backends,'
        ' and set x-google-backend to its name.',
        'x-google-backend',
    )
    return
  check.root_backend = str(root_backend)
  if check.root_backend not in check.backends:
    check.error(
        'UNDEFINED_BACKEND',
        f'The root x-google-backend "{root_backend}" is not defined in'
        ' x-google-api-management.backends.',
        'x-google-backend',
    )


def _check_v2_backend(
    check: _Validation, key: str, location: str, operation: Any
) -> None:
  """Checks an OpenAPI 2.0 x-google-backend object, and records it.

  Args:
    check: The validation state.
    key: The name of the backend in the report: x-google-backend for the root,
      or the method and path of the operation.
    location: The location of the x-google-backend extension.
    operation: The operation that has the backend, or None for the root.
  """
  backend = (operation or check.spec).get('x-google-backend')
  label = (
      'the root x-google-backend'
      if operation is None
      else f'the x-google-backend of operation {key}'
  )
  if not isinstance(backend, dict):
    check.error(
        'OPENAPI2_BACKEND_FORM',
        f'{_sentence(label)} is not an object. In OpenAPI 2.0,'
        ' x-google-backend is an object with an "address", such as'
        ' {address: https://backend.example.com}.',
        location,
    )
    return
  check.backends[key] = backend
  if operation is None:
    check.root_backend = key
  else:
    check.operation_backends.add(key)
  _check_backend_values(check, label, location, backend)


# Paths and operations.


def _path_variables(path: str) -> list[str]:
  """Returns the variables of a path template, such as itemId or name=**."""
  return [match.group(1) for match in _PATH_VARIABLE_RE.finditer(path)]


def _check_path_template(check: _Validation, path: str) -> None:
  """Checks that each path variable is a whole segment, and the wildcards."""
  location = _loc('paths', path)
  tokens = _PATH_VARIABLE_RE.sub('{}', path).split('/')
  tokens[-1] = _CUSTOM_VERB_RE.sub('', tokens[-1])
  for token in tokens:
    if ('{' in token or '}' in token) and token != '{}':
      check.error(
          'PARTIAL_SEGMENT_PATH_TEMPLATE',
          f'Path "{path}" has a path variable that is not a whole segment. A'
          ' path variable must be a whole segment, such as /items/{itemId}.'
          ' API Gateway rejects a partial segment, such as /items/{id}.json.'
          ' A custom verb at the end, such as /items/{id}:merge, is valid.',
          location,
      )
      break
  if check.v3:
    _check_path_parameter_limits(check, path, location)
  for match in _PATH_VARIABLE_RE.finditer(path):
    variable = match.group(1)
    if '=' not in variable:
      continue
    if check.v3:
      check.error(
          'WILDCARD_SYNTAX_IN_OPENAPI3',
          f'Path "{path}" uses "{{{variable}}}". OpenAPI 3.x does not support'
          ' the {var=*} or {var=**} syntax. Write {var}, and for a double'
          ' wildcard, set x-google-parameter: {pattern: "**"} on the'
          ' parameter.',
          location,
      )
    elif '**' in variable and not _is_last(path[match.end() :]):
      check.error(
          'WILDCARD_NOT_LAST_SEGMENT',
          f'Path "{path}" uses "{{{variable}}}" before the last segment. A'
          ' variable with "**" must be the last segment of the path.',
          location,
          _CONTROL_PLANE,
      )


def _check_path_parameter_limits(
    check: _Validation, path: str, location: str
) -> None:
  """Checks the number and the names of the variables of an OpenAPI 3.x path."""
  names = [variable.split('=')[0] for variable in _path_variables(path)]
  if len(names) > _MAX_PATH_PARAMETERS:
    check.error(
        'PATH_PARAMETER_LIMIT',
        f'Path "{path}" has {len(names)} path parameters. API Gateway rejects'
        ' it with "Too many path parameters. Maximum allowed is'
        f' {_MAX_PATH_PARAMETERS}, but found {len(names)}."',
        location,
    )
  for name in names:
    if len(name) > _MAX_PATH_PARAMETER_NAME_LENGTH:
      check.error(
          'PATH_PARAMETER_LIMIT',
          f'Path "{path}" has the path parameter "{name}" with {len(name)}'
          ' characters. API Gateway rejects it with "Parameter names cannot'
          f' exceed {_MAX_PATH_PARAMETER_NAME_LENGTH} characters."',
          location,
      )
    if not _PATH_PARAMETER_NAME_RE.fullmatch(name):
      check.error(
          'PATH_PARAMETER_LIMIT',
          f'Path "{path}" has the path parameter "{name}". API Gateway rejects'
          ' it with "Parameter names must start with a letter and can only'
          ' contain letters, numbers, underscores, dots, and dashes."',
          location,
      )


def _is_last(rest: str) -> bool:
  """Returns whether the rest of a path after a variable is empty or a verb."""
  return not rest or bool(_CUSTOM_VERB_ONLY_RE.fullmatch(rest))


def _check_paths(check: _Validation) -> None:
  """Checks every path item and operation in the spec."""
  paths = check.spec.get('paths')
  if not isinstance(paths, dict):
    return
  for raw_path, path_item in paths.items():
    path = str(raw_path)
    _check_path_template(check, path)
    if not isinstance(path_item, dict):
      check.error(
          'INVALID_STRUCTURE',
          f'Path "{path}" must map to a path item object.',
          _loc('paths', path),
      )
      continue
    _check_path_item_extensions(check, path, path_item)
    for raw_method, operation in path_item.items():
      method = str(raw_method).lower()
      if method not in _HTTP_METHODS:
        continue
      if not isinstance(operation, dict):
        check.error(
            'INVALID_STRUCTURE',
            f'Operation {method.upper()} {path} must be a mapping.',
            _loc('paths', path, raw_method),
        )
        continue
      _check_operation(
          check, method, path, operation, path_item.get('parameters')
      )


def _check_path_item_extensions(
    check: _Validation, path: str, path_item: dict[str, Any]
) -> None:
  """Checks the backend and quota extensions of a path item."""
  extensions = ('x-google-backend',)
  if check.v3:
    extensions += tuple(_V2_BACKEND_EXTENSIONS)
  for extension in extensions:
    if extension in path_item:
      check.error(
          'PATH_LEVEL_BACKEND',
          f'Path "{path}" sets {extension} at the path level. API Gateway'
          ' rejects it. Set x-google-backend at the root or on each'
          ' operation.',
          _loc('paths', path, extension),
      )
  if 'x-google-quota' in path_item:
    check.error(
        'QUOTA_IGNORED',
        f'Path "{path}" sets x-google-quota at the path level. API Gateway'
        ' accepts it, but ignores it, so no quota applies. Set it on each'
        ' operation.',
        _loc('paths', path, 'x-google-quota'),
        _IGNORED,
    )


def _check_operation(
    check: _Validation,
    method: str,
    path: str,
    operation: dict[str, Any],
    path_parameters: Any,
) -> None:
  """Checks one operation of a path item.

  Args:
    check: The validation state.
    method: The lowercase HTTP method of the operation.
    path: The path key of the operation.
    operation: The operation object.
    path_parameters: The "parameters" list of the path item.
  """
  check.operation_count += 1
  label = f'{method.upper()} {path}'
  location = _loc('paths', path, method)
  _check_operation_id(check, label, location, operation.get('operationId'))
  if 'responses' not in operation:
    check.error(
        'MISSING_RESPONSES',
        f'Operation {label} has no "responses" field. API Gateway rejects an'
        ' operation without it. Add at least one response, such as "200"'
        ' with a description.',
        location,
    )
  if check.v3:
    _check_v2_operation_extensions(check, label, location, operation)
  if 'security' in operation:
    _check_security_list(
        check,
        operation['security'],
        f'operation {label}',
        _loc(location, 'security'),
    )
  _check_operation_quota(check, label, location, operation)
  # A model router operation has no x-google-backend. An operation without
  # one also uses the root x-google-model-router, if the spec has one.
  uses_router = 'x-google-model-router' in operation or (
      operation.get('x-google-backend') is None
      and 'x-google-model-router' in check.spec
  )
  if not check.v3 or not uses_router:
    _check_operation_backend(check, label, location, path, operation)
  if check.v3:
    _check_parameters(
        check,
        label,
        location,
        path,
        _operation_parameters(check, path_parameters, operation),
    )


def _check_v2_operation_extensions(
    check: _Validation, label: str, location: str, operation: dict[str, Any]
) -> None:
  """Checks an OpenAPI 3.x operation for OpenAPI 2.0 extensions."""
  for extension, change in _V2_BACKEND_EXTENSIONS.items():
    if extension in operation:
      check.error(
          'OPENAPI2_EXTENSION',
          f'Operation {label} uses the OpenAPI 2.0 extension "{extension}".'
          f' API Gateway rejects it in OpenAPI 3.x. {change}',
          _loc(location, extension),
      )
  if 'x-security' in operation:
    check.error(
        'OPENAPI2_EXTENSION',
        f'Operation {label} uses the OpenAPI 2.0 extension "x-security". API'
        ' Gateway rejects it in OpenAPI 3.x. Use the OpenAPI "security"'
        ' field.',
        _loc(location, 'x-security'),
    )


def _check_operation_id(
    check: _Validation, label: str, location: str, raw_id: Any
) -> None:
  """Checks that an operationId is present and unique."""
  operation_id = str(raw_id or '').strip()
  if not operation_id:
    check.error(
        'MISSING_OPERATION_ID',
        f'Operation {label} has no operationId. API Gateway rejects every'
        ' operation without one.',
        location,
    )
    return
  method_name = _method_name(operation_id)
  other = check.method_names.get(method_name)
  id_location = _loc(location, 'operationId')
  if other is None:
    check.method_names[method_name] = operation_id
  elif other == operation_id:
    check.error(
        'DUPLICATE_OPERATION_ID',
        f'The operationId "{operation_id}" is not unique.',
        id_location,
    )
  else:
    check.error(
        'DUPLICATE_OPERATION_ID',
        f'The operationIds "{other}" and "{operation_id}" both give the'
        f' method name "{method_name}". API Gateway removes the characters'
        ' other than letters, digits, and underscores, and capitalizes the'
        ' first letter. Make the operationIds differ after that change.',
        id_location,
    )


def _check_operation_quota(
    check: _Validation, label: str, location: str, operation: dict[str, Any]
) -> None:
  """Checks the x-google-quota extension of one operation."""
  quota = operation.get('x-google-quota')
  if quota is None:
    return
  quota_location = _loc(location, 'x-google-quota')
  if check.v3 and not _check_quota_costs(check, label, quota_location, quota):
    return
  security = operation.get('security', check.spec.get('security'))
  if not _requires_api_key(security, check.api_key_schemes):
    check.warn(
        'QUOTA_WITHOUT_API_KEY',
        f'Operation {label} has x-google-quota, but it does not require an'
        ' API key. API Gateway uses the API key to identify the consumer'
        ' project that the quota counts. Require an API key in every'
        ' security alternative of the operation.',
        quota_location,
    )


def _check_quota_costs(
    check: _Validation, label: str, location: str, quota: Any
) -> bool:
  """Checks the metric costs of an OpenAPI 3.x x-google-quota.

  Args:
    check: The validation state.
    label: The method and path of the operation, for the messages.
    location: The location of the x-google-quota extension.
    quota: The value of the x-google-quota extension.

  Returns:
    Whether the value is a map of metric costs.
  """
  if not isinstance(quota, dict):
    check.error(
        'INVALID_QUOTA_COST',
        f'x-google-quota on {label} must be a map from each metric name to'
        ' its cost.',
        location,
    )
    return False
  if 'metricCosts' in quota:
    check.error(
        'INVALID_QUOTA_COST',
        f'x-google-quota on {label} uses the OpenAPI 2.0 "metricCosts"'
        ' wrapper. Remove the wrapper, such as "x-google-quota:'
        ' {read-requests: 1}".',
        location,
    )
    return False
  for raw_metric, cost in quota.items():
    metric = str(raw_metric)
    check.charged_metrics.add(metric)
    if metric not in check.metric_names and metric not in check.config_metrics:
      check.error(
          'UNDEFINED_METRIC',
          f'x-google-quota on {label} names the metric "{metric}", which'
          ' x-google-api-management.metrics does not define.',
          location,
      )
    integer_cost = _as_integer(cost)
    if integer_cost is None or integer_cost < 0:
      check.error(
          'INVALID_QUOTA_COST',
          f'x-google-quota on {label} gives the metric "{metric}" the cost'
          f' {cost!r}. Use a non-negative integer.',
          location,
      )
  return True


def _check_operation_backend(
    check: _Validation,
    label: str,
    location: str,
    path: str,
    operation: dict[str, Any],
) -> None:
  """Checks the backend of one operation, and records its path translation."""
  backend_location = _loc(location, 'x-google-backend')
  if operation.get('x-google-backend') is not None:
    if check.v3:
      backend_name = _v3_operation_backend(
          check, label, backend_location, operation['x-google-backend']
      )
    else:
      _check_v2_backend(check, label, backend_location, operation)
      backend_name = label
    default_translation = 'CONSTANT_ADDRESS'
  elif 'x-google-backend' in check.spec:
    backend_name = check.root_backend
    default_translation = 'APPEND_PATH_TO_ADDRESS'
  else:
    check.error(
        'OPERATION_WITHOUT_BACKEND',
        f'Operation {label} has no x-google-backend, and the spec has no root'
        ' x-google-backend. API Gateway rejects an operation that has no'
        ' backend configured at the operation or API level.',
        location,
        _CONTROL_PLANE,
    )
    return
  config = check.backends.get(backend_name or '')
  if config is None:
    return
  translation = (
      _field(config, 'pathTranslation', 'path_translation')
      or default_translation
  )
  if translation == 'CONSTANT_ADDRESS' and _path_variables(path):
    check.query_operations.append(label)


def _v3_operation_backend(
    check: _Validation, label: str, location: str, backend: Any
) -> str | None:
  """Checks an OpenAPI 3.x operation backend, and returns its name.

  Args:
    check: The validation state.
    label: The method and path of the operation, for the messages.
    location: The location of the x-google-backend extension.
    backend: The value of x-google-backend.

  Returns:
    The backend name, or None if x-google-backend is an inline object (the
    OpenAPI 2.0 form).
  """
  if isinstance(backend, dict):
    check.error(
        'INLINE_BACKEND_OBJECT',
        f'Operation {label} uses an inline "x-google-backend" object (the'
        ' OpenAPI 2.0 form). Set x-google-backend to the name of a backend in'
        ' x-google-api-management.backends.',
        location,
    )
    return None
  backend_name = str(backend)
  check.operation_backends.add(backend_name)
  if backend_name not in check.backends:
    check.error(
        'UNDEFINED_BACKEND',
        f'Operation {label} references the backend "{backend_name}", which'
        ' x-google-api-management.backends does not define.',
        location,
    )
  return backend_name


def _operation_parameters(
    check: _Validation, path_parameters: Any, operation: dict[str, Any]
) -> list[dict[str, Any]]:
  """Returns the parameters of an operation, with path-level parameters.

  An operation parameter replaces a path-level parameter that has the same
  name and location.

  Args:
    check: The validation state.
    path_parameters: The "parameters" list of the path item.
    operation: The operation object.

  Returns:
    The resolved parameter objects.
  """
  merged: dict[tuple[str, str], dict[str, Any]] = {}
  for parameter_list in (path_parameters, operation.get('parameters')):
    if not isinstance(parameter_list, list):
      continue
    for raw_parameter in parameter_list:
      parameter = _resolve(check.spec, raw_parameter)
      if isinstance(parameter, dict):
        key = (str(parameter.get('name', '')), str(parameter.get('in', '')))
        merged[key] = parameter
  return list(merged.values())


def _check_parameters(
    check: _Validation,
    label: str,
    location: str,
    path: str,
    parameters: list[dict[str, Any]],
) -> None:
  """Checks the parameters of one OpenAPI 3.x operation.

  Args:
    check: The validation state.
    label: The method and path of the operation, for the messages.
    location: The location of the operation in the spec.
    path: The path key of the operation.
    parameters: The resolved parameters of the operation.
  """
  path_names = {variable.split('=')[0] for variable in _path_variables(path)}
  declared = set()
  for parameter in parameters:
    name = str(parameter.get('name', ''))
    parameter_location = str(parameter.get('in', ''))
    if parameter_location in ('body', 'formData'):
      check.error(
          'OPENAPI2_PARAMETER',
          f'Parameter "{name}" of {label} has "in: {parameter_location}".'
          ' OpenAPI 3.x has no body or formData parameters. Move the body to'
          ' requestBody.',
          location,
      )
      continue
    old_fields = sorted(_V2_PARAMETER_FIELDS & set(parameter))
    if old_fields:
      check.error(
          'OPENAPI2_PARAMETER',
          f'Parameter "{name}" of {label} has the OpenAPI 2.0 fields'
          f' {old_fields}. Move type, format, and items into the parameter'
          ' "schema", and replace collectionFormat with "style" and'
          ' "explode".',
          location,
      )
    if parameter_location != 'path':
      continue
    declared.add(name)
    _check_path_parameter(
        check, label, location, path, name, parameter, path_names
    )
  for variable in _path_variables(path):
    if '=' not in variable and variable not in declared:
      check.error(
          'PATH_PARAMETER_MISMATCH',
          f'The path of {label} has {{{variable}}}, but the operation has no'
          f' path parameter "{variable}". API Gateway rejects it. Add a'
          f' parameter with name: {variable}, in: path, and required: true.',
          location,
      )


def _check_path_parameter(
    check: _Validation,
    label: str,
    location: str,
    path: str,
    name: str,
    parameter: dict[str, Any],
    path_names: set[str],
) -> None:
  """Checks one path parameter against the path template."""
  if name not in path_names:
    check.error(
        'PATH_PARAMETER_MISMATCH',
        f'Parameter "{name}" of {label} is a path parameter, but the path has'
        f' no {{{name}}}. API Gateway rejects it. Add {{{name}}} to the path,'
        ' or remove the parameter.',
        location,
    )
  required = parameter.get('required')
  if not isinstance(required, bool) or not required:
    check.error(
        'PATH_PARAMETER_MISMATCH',
        f'Path parameter "{name}" of {label} must set "required: true".'
        ' OpenAPI 3.x requires it.',
        location,
    )
  extension = parameter.get('x-google-parameter')
  if extension is None:
    return
  if not isinstance(extension, dict):
    check.error(
        'INVALID_PATH_PARAMETER_PATTERN',
        f'x-google-parameter of parameter "{name}" of {label} must be a'
        ' mapping, such as {pattern: "**"}.',
        location,
    )
    return
  pattern = extension.get('pattern')
  if not pattern:
    return
  if pattern != '**':
    check.error(
        'INVALID_PATH_PARAMETER_PATTERN',
        f'Parameter "{name}" of {label} sets x-google-parameter.pattern to'
        f' {pattern!r}. The only allowed value is "**".',
        location,
    )
  elif not path.endswith(f'{{{name}}}'):
    check.error(
        'WILDCARD_NOT_LAST_SEGMENT',
        f'Parameter "{name}" of {label} uses x-google-parameter: {{pattern:'
        ' "**"}, so it must be the last segment of the path.',
        location,
    )


def _check_charged_metrics(check: _Validation) -> None:
  """Checks that each metric that an operation charges has a quota limit."""
  defined = check.metric_names | check.config_metrics
  limited = check.limited_metrics | check.config_limited_metrics
  for metric in sorted((check.charged_metrics & defined) - limited):
    check.error(
        'METRIC_WITHOUT_LIMIT',
        f'x-google-quota charges the metric "{metric}", but no quota limit'
        ' uses it. API Gateway rejects the API config. Add a limit in'
        ' x-google-api-management.quota.limits.',
        'x-google-api-management.quota.limits',
    )


def _default_path_translation(
    name: str, at_root: bool, on_operation: bool
) -> tuple[str, str, str]:
  """Describes the default path translation of a backend.

  Args:
    name: The backend name.
    at_root: Whether the root x-google-backend uses the backend.
    on_operation: Whether an operation-level x-google-backend uses it.

  Returns:
    The path translation for the report, the rule ID, and a warning.
  """
  if at_root and on_operation:
    return (
        (
            'APPEND_PATH_TO_ADDRESS at the root, CONSTANT_ADDRESS on operations'
            ' (defaults)'
        ),
        'DEFAULT_PATH_TRANSLATION',
        (
            f'Backend "{name}" has no pathTranslation, and both the root and an'
            ' operation-level x-google-backend use it. It uses'
            ' APPEND_PATH_TO_ADDRESS for the root and CONSTANT_ADDRESS for the'
            ' operation. Set pathTranslation, or define two backends.'
        ),
    )
  if on_operation:
    return (
        'CONSTANT_ADDRESS (default for an operation-level x-google-backend)',
        'DEFAULT_PATH_TRANSLATION',
        (
            f'Backend "{name}" has no pathTranslation, and an operation-level'
            ' x-google-backend uses it. There, the default is'
            ' CONSTANT_ADDRESS: API Gateway sends every request to the address'
            ' as it is, and sends path parameters as query parameters. Set'
            ' pathTranslation on the backend.'
        ),
    )
  if at_root:
    return (
        'APPEND_PATH_TO_ADDRESS (default for the root x-google-backend)',
        'DEFAULT_PATH_TRANSLATION',
        (
            f'Backend "{name}" has no pathTranslation. At the root, the default'
            ' is APPEND_PATH_TO_ADDRESS. Set it explicitly, because the default'
            ' changes to CONSTANT_ADDRESS if an operation uses this backend.'
        ),
    )
  return (
      'not set (not used)',
      'UNUSED_BACKEND',
      (
          f'Backend "{name}" is not used by any x-google-backend. Remove it, or'
          ' set pathTranslation on it before you use it.'
      ),
  )


def _check_backend_usage(check: _Validation) -> None:
  """Records the path translation of each backend, and warns about defaults."""
  for name, config in check.backends.items():
    explicit = _field(config, 'pathTranslation', 'path_translation')
    if explicit is not None:
      check.path_translations[name] = str(explicit)
    elif name in check.router_backends:
      check.path_translations[name] = 'not set (model router backend)'
    elif not check.v3 and name == check.root_backend:
      check.path_translations[name] = (
          'APPEND_PATH_TO_ADDRESS (default for the root x-google-backend)'
      )
    elif not check.v3:
      check.path_translations[name] = (
          'CONSTANT_ADDRESS (default for an operation-level x-google-backend)'
      )
    else:
      translation, rule, warning = _default_path_translation(
          name,
          at_root=name == check.root_backend,
          on_operation=name in check.operation_backends,
      )
      check.path_translations[name] = translation
      check.warn(rule, warning, _loc('x-google-api-management.backends', name))


# MCP (OpenAPI 3.x).


def _is_false(value: Any) -> bool:
  """Returns whether value is the boolean false, not only a falsy value."""
  return isinstance(value, bool) and not value


def _mcp_enabled(spec: dict[str, Any]) -> bool:
  """Returns whether the spec turns on MCP or opts an operation in.

  x-google-mcp-tool: false alone does not turn on MCP.

  Args:
    spec: The parsed OpenAPI spec.

  Returns:
    Whether x-google-api-management.mcp is set and not false, or any path item
    or operation sets x-google-mcp-tool to a value other than false.
  """
  management = spec.get('x-google-api-management')
  mcp = management.get('mcp') if isinstance(management, dict) else None
  # Not "in (None, False)": 0 == False, but API Gateway turns on MCP for
  # mcp: 0.
  if mcp is not None and not _is_false(mcp):
    return True
  paths = spec.get('paths')
  if not isinstance(paths, dict):
    return False
  for path_item in paths.values():
    if not isinstance(path_item, dict):
      continue
    if not _is_false(path_item.get('x-google-mcp-tool', False)):
      return True
    if any(
        isinstance(operation, dict)
        and not _is_false(operation.get('x-google-mcp-tool', False))
        for method, operation in path_item.items()
        if str(method).lower() in _HTTP_METHODS
    ):
      return True
  return False


def _check_mcp(check: _Validation) -> None:
  """Checks the MCP settings and tools, if the spec turns on MCP."""
  if not check.v3:
    _check_v2_mcp(check)
    return
  paths = check.spec.get('paths')
  if not isinstance(paths, dict):
    paths = {}
  # API Gateway rejects a path-level x-google-mcp-tool even if MCP is off.
  for raw_path, path_item in paths.items():
    if isinstance(path_item, dict) and 'x-google-mcp-tool' in path_item:
      check.error(
          'MCP_TOOL_PATH_LEVEL',
          f'Path "{raw_path}" sets "x-google-mcp-tool" at the path level. Set'
          ' it on each operation.',
          _loc('paths', str(raw_path), 'x-google-mcp-tool'),
      )
  if not _mcp_enabled(check.spec):
    return
  check.exposed_tools = []
  management = check.spec.get('x-google-api-management')
  if not isinstance(management, dict):
    management = {}
  state = _McpState()
  _check_mcp_config(check, state, management.get('mcp'))
  for raw_path, path_item in paths.items():
    if not isinstance(path_item, dict):
      continue
    path = str(raw_path)
    for raw_method, operation in path_item.items():
      method = str(raw_method).lower()
      if method in _HTTP_METHODS and isinstance(operation, dict):
        _check_mcp_operation(
            check, state, method, path, operation, path_item.get('parameters')
        )
  _check_mcp_summary(check, state, management)


def _warn_open_tools_list(
    check: _Validation, reason: str, location: str
) -> None:
  """Warns that tools/list needs no authentication, and how to secure it."""
  check.warn(
      'MCP_TOOLS_LIST_UNAUTHENTICATED',
      f'{reason}, so tools/list stays unauthenticated. To secure it, set'
      ' x-google-api-management.mcp.tools-list.security to a map with one JWT'
      ' or API key scheme, such as {api_key: []}.',
      location,
  )


def _check_v2_mcp(check: _Validation) -> None:
  """Checks an OpenAPI 2.0 spec for MCP settings."""
  management = check.spec.get('x-google-api-management')
  if isinstance(management, dict) and 'mcp' in management:
    check.error(
        'MCP_IN_OPENAPI2',
        'This OpenAPI 2.0 spec sets x-google-api-management.mcp. API Gateway'
        " rejects it with \"The 'x-google-api-management.mcp' extension is"
        ' only supported in OpenAPI 3.x." Convert the spec to OpenAPI 3.0.x or'
        ' 3.1.x to use MCP.',
        'x-google-api-management.mcp',
    )
  elif _mcp_enabled(check.spec):
    check.warn(
        'MCP_TOOL_IN_OPENAPI2',
        'This OpenAPI 2.0 spec sets x-google-mcp-tool. API Gateway accepts'
        ' the API config, but it exposes no MCP tools, because MCP needs'
        ' OpenAPI 3.x. Convert the spec to OpenAPI 3.0.x or 3.1.x to use MCP.',
        _DOCUMENT,
    )


def _check_mcp_config(
    check: _Validation, state: _McpState, mcp_config: Any
) -> None:
  """Checks x-google-api-management.mcp, and records how it exposes tools."""
  location = 'x-google-api-management.mcp'
  if mcp_config is None:
    return  # Operations turn on MCP with x-google-mcp-tool.
  if isinstance(mcp_config, bool):
    state.global_enabled = mcp_config
    if mcp_config:
      _warn_open_tools_list(
          check, 'x-google-api-management.mcp is true', location
      )
    return
  if not isinstance(mcp_config, dict):
    check.error(
        'MCP_CONFIG_INVALID',
        'x-google-api-management.mcp must be true, false, or an object with'
        f' only "tools-list", got {mcp_config!r}.',
        location,
    )
    return
  state.global_enabled = state.is_object = True
  if not _check_mcp_fields(check, mcp_config):
    return
  tools_list = mcp_config.get('tools-list')
  if isinstance(tools_list, dict) and 'security' in tools_list:
    _check_tools_list_security(check, tools_list['security'])
  else:
    _warn_open_tools_list(
        check,
        'x-google-api-management.mcp does not set tools-list.security',
        location,
    )


def _check_mcp_fields(check: _Validation, mcp_config: dict[str, Any]) -> bool:
  """Checks the fields of the mcp object and of tools-list.

  Args:
    check: The validation state.
    mcp_config: The x-google-api-management.mcp object.

  Returns:
    Whether the fields are valid.
  """
  location = 'x-google-api-management.mcp'
  unknown = _unknown_fields(mcp_config, _MCP_FIELDS)
  tools_list = mcp_config.get('tools-list', {})
  if unknown:
    message = f'x-google-api-management.mcp has the fields {unknown}.'
  elif not isinstance(tools_list, dict):
    message = f'x-google-api-management.mcp.tools-list is {tools_list!r}.'
    location = _loc(location, 'tools-list')
  elif _unknown_fields(tools_list, _TOOLS_LIST_FIELDS):
    message = (
        'x-google-api-management.mcp.tools-list has the fields'
        f' {_unknown_fields(tools_list, _TOOLS_LIST_FIELDS)}.'
    )
    location = _loc(location, 'tools-list')
  else:
    return True
  check.error(
      'MCP_CONFIG_INVALID',
      f'{message} API Gateway rejects the API config. The mcp object has only'
      ' "tools-list", and "tools-list" has only "security".',
      location,
  )
  return False


def _check_tools_list_security(check: _Validation, security: Any) -> None:
  """Checks x-google-api-management.mcp.tools-list.security."""
  location = 'x-google-api-management.mcp.tools-list.security'
  if isinstance(security, dict) and not security:
    _warn_open_tools_list(
        check, 'tools-list.security is an empty map', location
    )
    return
  if not isinstance(security, dict):
    check.error(
        'MCP_TOOLS_LIST_SECURITY',
        '"x-google-api-management.mcp.tools-list.security" is not a map. API'
        ' Gateway rejects it with "Expect a map object". Write it as a map'
        ' with one scheme, such as {api_key: []}, not as a list.',
        location,
    )
    return
  if len(security) != 1:
    check.error(
        'MCP_TOOLS_LIST_SECURITY',
        '"x-google-api-management.mcp.tools-list.security" names'
        f' {len(security)} schemes. API Gateway rejects it with "MCP'
        ' tools/list security must specify exactly one scheme."',
        location,
    )
    return
  name = str(next(iter(security)))
  scheme = check.schemes.get(name)
  if not isinstance(scheme, dict):
    check.error(
        'MCP_TOOLS_LIST_SECURITY',
        f'tools-list.security names the security scheme "{name}", which'
        ' components.securitySchemes does not define.',
        location,
    )
  elif scheme.get('type') == 'apiKey':
    if (
        scheme.get('in') != 'header'
        or str(scheme.get('name', '')).lower() != 'x-api-key'
    ):
      check.warn(
          'MCP_TOOLS_LIST_API_KEY',
          f'tools-list.security names the API key scheme "{name}", but'
          ' tools/list reads API keys only from the "x-api-key" header.'
          ' Define the scheme with "in: header" and "name: x-api-key".',
          location,
      )
  elif scheme.get('type') != 'oauth2' or not isinstance(
      scheme.get('x-google-auth'), dict
  ):
    check.error(
        'MCP_TOOLS_LIST_SECURITY',
        f'tools-list.security names the scheme "{name}". It must be a JWT'
        ' scheme (type "oauth2" with "x-google-auth") or an API key scheme'
        ' (type "apiKey").',
        location,
    )
  else:
    _check_tools_list_jwt(check, name, location)


def _check_tools_list_jwt(check: _Validation, name: str, location: str) -> None:
  """Checks that the root security list uses the JWT scheme of tools/list."""
  root = check.spec.get('security')
  requirements = [
      {str(key) for key in requirement}
      for requirement in (root if isinstance(root, list) else [])
      if isinstance(requirement, dict) and requirement
  ]
  if not any(name in requirement for requirement in requirements):
    check.error(
        'MCP_TOOLS_LIST_SECURITY',
        f'tools-list.security names the JWT scheme "{name}", but the root'
        ' "security" list does not name it. API Gateway rejects this config.'
        f' Add "{name}: []" to the root "security" list, in the same'
        ' requirement object as an API key scheme if there is one.',
        location,
        _CONTROL_PLANE,
    )
  elif all(name in requirement for requirement in requirements):
    check.warn(
        'MCP_ROOT_SECURITY',
        f'The root "security" list requires "{name}" on every REST operation'
        ' that does not set its own "security". The gateway then rejects REST'
        ' callers without this JWT.',
        'security',
    )
  else:
    check.warn(
        'MCP_ROOT_SECURITY',
        f'The root "security" list names "{name}" as one of several'
        ' alternatives. REST operations that do not set their own "security"'
        ' accept any of the alternatives.',
        'security',
    )


def _check_mcp_operation(
    check: _Validation,
    state: _McpState,
    method: str,
    path: str,
    operation: dict[str, Any],
    path_parameters: Any,
) -> None:
  """Checks one operation as an MCP tool, and records the exposed tool."""
  label = f'{method.upper()} {path}'
  location = _loc('paths', path, method)
  mcp_tool = operation.get('x-google-mcp-tool')
  # API Gateway opts the operation in for any value but false, even for an
  # empty "x-google-mcp-tool:".
  explicit = 'x-google-mcp-tool' in operation and not _is_false(mcp_tool)
  if 'x-google-model-router' in operation:
    state.router_operations.append(label)
    state.explicit_opt_in |= explicit
    return
  if mcp_tool is not None and not isinstance(mcp_tool, (bool, dict)):
    check.error(
        'MCP_TOOL_INVALID',
        f'x-google-mcp-tool on {label} must be true, false, or an object, got'
        f' {mcp_tool!r}. API Gateway rejects it with "Expect message object".',
        _loc(location, 'x-google-mcp-tool'),
    )
    return
  unknown = (
      _unknown_fields(mcp_tool, _MCP_TOOL_FIELDS)
      if isinstance(mcp_tool, dict)
      else []
  )
  if unknown:
    check.error(
        'MCP_TOOL_INVALID',
        f'x-google-mcp-tool on {label} has the fields {unknown}. API Gateway'
        f' rejects it with "Cannot find field: {unknown[0]}". The object has'
        ' only "name" and "description". To opt the operation out, write'
        ' "x-google-mcp-tool: false".',
        _loc(location, 'x-google-mcp-tool'),
    )
    return
  if _is_false(mcp_tool) or not (explicit or state.global_enabled):
    return
  state.explicit_opt_in |= explicit
  if method not in _SUPPORTED_MCP_METHODS:
    if explicit:
      check.warn(
          'MCP_UNSUPPORTED_METHOD',
          f'Operation {label} opts into MCP, but MCP does not support the'
          f' HTTP method {method.upper()}, so API Gateway skips it. MCP'
          ' supports GET, POST, PUT, PATCH, and DELETE.',
          location,
      )
    return
  # OPERATION_WITHOUT_BACKEND reports an operation without a backend.
  if not operation.get('x-google-backend', check.spec.get('x-google-backend')):
    return
  _check_mcp_parameters(
      check,
      label,
      location,
      _operation_parameters(check, path_parameters, operation),
  )
  name = _mcp_tool_name(check, label, location, operation, mcp_tool)
  if name is None:
    return
  _check_mcp_tool(check, state, label, location, name, operation)
  if not explicit:
    state.implicit_count += 1
  check.exposed_tools.append(
      {'name': name, 'method': method.upper(), 'path': path}
  )


def _check_mcp_parameters(
    check: _Validation,
    label: str,
    location: str,
    parameters: list[dict[str, Any]],
) -> None:
  """Checks the parameters of an MCP tool."""
  for parameter in parameters:
    name = str(parameter.get('name', ''))
    if str(parameter.get('in', '')).lower() == 'header' and (
        name.lower().startswith('x-google-')
    ):
      check.error(
          'MCP_RESERVED_HEADER',
          f'Operation {label} has the header parameter "{name}". MCP'
          ' reserves the x-google- prefix. Rename the header.',
          location,
          _CONTROL_PLANE,
      )
    schema = _resolve(check.spec, parameter.get('schema'))
    if isinstance(schema, dict) and (
        schema.get('type') in ('array', 'object')
        or 'items' in schema
        or 'properties' in schema
    ):
      check.warn(
          'MCP_NON_PRIMITIVE_PARAMETER',
          f'Parameter "{name}" of operation {label} is not a primitive type.'
          ' MCP supports only primitive types in request parameters. Change'
          ' it to a primitive type, or set "x-google-mcp-tool: false" on the'
          ' operation.',
          location,
      )


def _mcp_tool_name(
    check: _Validation,
    label: str,
    location: str,
    operation: dict[str, Any],
    mcp_tool: Any,
) -> str | None:
  """Returns the tool name of an operation, or None if it has no valid name."""
  if isinstance(mcp_tool, dict) and 'name' in mcp_tool:
    raw_name = mcp_tool['name']
    if not isinstance(raw_name, str) or not _TOOL_NAME_RE.fullmatch(raw_name):
      check.error(
          'MCP_TOOL_NAME_INVALID',
          f'x-google-mcp-tool.name on {label} must be a string that matches'
          f' [A-Za-z0-9_.-]{{1,128}}, got {raw_name!r}.',
          _loc(location, 'x-google-mcp-tool', 'name'),
      )
      return None
    return raw_name
  # MISSING_OPERATION_ID reports an operation without an operationId.
  name = str(operation.get('operationId') or '')
  if name and not _TOOL_NAME_RE.fullmatch(name):
    check.error(
        'MCP_TOOL_NAME_INVALID',
        f'The tool name "{name}" (the operationId of {label}) does not match'
        ' [A-Za-z0-9_.-]{1,128}. Set x-google-mcp-tool.name.',
        _loc(location, 'operationId'),
    )
  return name or None


def _check_mcp_tool(
    check: _Validation,
    state: _McpState,
    label: str,
    location: str,
    name: str,
    operation: dict[str, Any],
) -> None:
  """Checks the name, the description, and the responses of an MCP tool."""
  if name in state.tool_names:
    check.error(
        'MCP_DUPLICATE_TOOL_NAME',
        f'The MCP tool name "{name}" of {label} is not unique.',
        location,
    )
  state.tool_names.add(name)
  mcp_tool = operation.get('x-google-mcp-tool')
  override = mcp_tool.get('description') if isinstance(mcp_tool, dict) else None
  description = str(
      override or operation.get('description') or operation.get('summary') or ''
  ).strip()
  if not description:
    check.error(
        'MCP_TOOL_WITHOUT_DESCRIPTION',
        f'The MCP tool "{name}" ({label}) has no description. Set'
        ' x-google-mcp-tool.description, or the description or summary of the'
        ' operation.',
        location,
    )
  responses = operation.get('responses')
  if isinstance(responses, dict) and ('204' in responses or 204 in responses):
    check.warn(
        'MCP_EMPTY_RESPONSE',
        f'Operation {label} ("{name}") has an HTTP 204 response. MCP does not'
        ' support operations that return an empty body. Return 200 with a'
        ' JSON body, or set "x-google-mcp-tool: false".',
        _loc(location, 'responses'),
    )


def _check_mcp_summary(
    check: _Validation, state: _McpState, management: dict[str, Any]
) -> None:
  """Checks the MCP rules that depend on all operations."""
  # _check_mcp_with_model_router reports x-google-model-router in any file.
  if (
      (state.global_enabled or state.explicit_opt_in)
      and 'ai' in management
      and not state.router_operations
  ):
    check.warn(
        'MCP_WITH_MODEL_ROUTER',
        '"x-google-api-management.ai" configures model routing. MCP and'
        ' model routing cannot be in the same API config. Remove the "ai"'
        ' block, or move model routing to a different API config.',
        'x-google-api-management.ai',
    )
  if state.is_object and state.implicit_count:
    check.warn(
        'MCP_IMPLICIT_TOOLS',
        'x-google-api-management.mcp is an object, so MCP also exposes'
        f' {state.implicit_count} operation(s) that do not set'
        ' x-google-mcp-tool. Check exposed_tools, and set'
        ' "x-google-mcp-tool: false" on operations that agents must not call.',
        'x-google-api-management.mcp',
    )
  if not check.exposed_tools:
    check.warn(
        'MCP_NO_TOOLS',
        'MCP is on, but no operation is an exposed MCP tool, so /mcp exposes'
        ' 0 tools.',
        'x-google-api-management.mcp',
    )


# Entry points.


def _swagger_error(spec: dict[str, Any]) -> str:
  """Returns the error for an OpenAPI 2.0 spec, with its Google extensions."""
  extensions = sorted(
      str(key)
      for key in spec
      if str(key).startswith('x-google-') or str(key) == 'x-security'
  )
  message = (
      'This is an OpenAPI 2.0 (swagger) spec. Convert it to OpenAPI 3.0.x or'
      ' 3.1.x first, then run this validator on the converted spec.'
  )
  if extensions:
    message += (
        f' Move these root extensions to their OpenAPI 3.x form: {extensions}.'
    )
  return message


def _validate_v3(check: _Validation, alias_lines: list[int]) -> None:
  """Runs the OpenAPI 3.x checks."""
  _check_structure(check)
  _check_version_and_root_extensions(check)
  _check_root_quota(check)
  _check_aliases(check, alias_lines)
  _check_schemas_and_refs(check)
  _check_servers(check)
  _check_management(check)
  _check_security(check)
  _check_root_backend(check)
  _check_paths(check)
  _check_charged_metrics(check)
  _check_backend_usage(check)
  _check_mcp(check)


def _validate_v2(check: _Validation, alias_lines: list[int]) -> None:
  """Runs the OpenAPI 2.0 checks."""
  _check_structure(check)
  _check_v2_version_and_extensions(check)
  _check_root_quota(check)
  _check_aliases(check, alias_lines)
  _check_schemas_and_refs(check)
  _check_security(check)
  _check_root_backend(check)
  _check_paths(check)
  _check_backend_usage(check)
  _check_mcp(check)


def _validate(
    spec: dict[str, Any],
    alias_lines: list[int],
    *,
    openapi3_only: bool = False,
    path: str = '',
    files: frozenset[str] = frozenset(),
    config_metrics: frozenset[str] = frozenset(),
    config_limited_metrics: frozenset[str] = frozenset(),
) -> _Validation:
  """Runs every check on a parsed spec, and returns the validation state.

  Args:
    spec: The parsed OpenAPI spec.
    alias_lines: The line numbers of the YAML aliases to mappings or lists.
    openapi3_only: Whether an OpenAPI 2.0 spec fails without other checks.
    path: The path of the spec file.
    files: The normalized absolute paths of every file of the API config.
    config_metrics: The metrics that the API documents of the config define.
    config_limited_metrics: The metrics that their quota limits name.

  Returns:
    The validation state.
  """
  check = _Validation(
      spec=spec,
      v3='swagger' not in spec,
      path=path,
      files=files,
      config_metrics=config_metrics,
      config_limited_metrics=config_limited_metrics,
  )
  if check.v3:
    _validate_v3(check, alias_lines)
  elif openapi3_only:
    check.error('OPENAPI2_NOT_ALLOWED', _swagger_error(spec), 'swagger')
  else:
    _validate_v2(check, alias_lines)
  return check


def _check_ref_target(
    spec: dict[str, Any],
    alias_lines: list[int],
    v3: bool,
    path: str,
    files: frozenset[str],
) -> _Validation:
  """Checks a file that is only the target of a $ref in another file.

  Such a file has no root "openapi" or "swagger" key, so only the schema, $ref,
  and YAML rules apply.

  Args:
    spec: The parsed file.
    alias_lines: The line numbers of the YAML aliases to mappings or lists.
    v3: Whether the API documents are OpenAPI 3.x.
    path: The path of the file.
    files: The normalized absolute paths of every file of the API config.

  Returns:
    The validation state.
  """
  check = _Validation(spec=spec, v3=v3, path=path, files=files)
  _check_aliases(check, alias_lines)
  _check_schemas_and_refs(check)
  return check


def validate_spec(
    spec: dict[str, Any],
    alias_lines: list[int] | None = None,
    *,
    openapi3_only: bool = False,
) -> tuple[list[str], list[str], dict[str, Any]]:
  """Validates an OpenAPI spec against the API Gateway rules in the skills.

  Args:
    spec: The parsed OpenAPI spec.
    alias_lines: The line numbers of the YAML aliases to mappings or lists.
    openapi3_only: Whether an OpenAPI 2.0 spec fails without other checks.

  Returns:
    The errors, the warnings, and a summary of the backends and operations.
  """
  check = _validate(spec, alias_lines or [], openapi3_only=openapi3_only)
  summary = {
      'base_path': check.base_path,
      'backends': check.path_translations,
      'path_parameters_as_query': check.query_operations,
      'operations': check.operation_count,
  }
  return check.errors, check.warnings, summary


def _check_config(
    paths: list[str], specs: list[dict[str, Any]], checks: list[_Validation]
) -> _Validation:
  """Checks the rules that apply to all files of one API config together."""
  versions = {_openapi_version(spec) for spec in specs} - {'unknown'}
  check = _Validation(spec={}, v3=_OAS2_VERSION not in versions)
  if len(versions) > 1:
    found = ', '.join(sorted(v.removesuffix('.x') for v in versions))
    check.error(
        'MIXED_OPENAPI_VERSIONS',
        'Every file of one API config must have the same major and minor'
        f' OpenAPI version, such as 3.0 or 3.1. Found versions: {found}.',
        _ALL_FILES,
    )
  _check_api_names(check, paths, specs)
  _check_mcp_files(check, paths, specs)
  _check_mcp_with_model_router(check, paths, specs)
  _check_duplicate_metrics(check, paths, specs)
  if versions and _OAS2_VERSION not in versions:
    size = sum(os.path.getsize(path) for path in paths)
    if len(paths) > _OAS3_MAX_FILES or size > _OAS3_MAX_BYTES:
      check.error(
          'OAS3_SIZE_OR_FILE_COUNT',
          f'The API config has {len(paths)} OpenAPI 3.x files with {size}'
          f' bytes. API Gateway accepts at most {_OAS3_MAX_FILES} files and'
          ' 10 MB in total.',
          _ALL_FILES,
      )
  tools = sum(len(item.exposed_tools or []) for item in checks)
  if tools > _MAX_MCP_TOOLS:
    check.error(
        'MCP_TOOL_LIMIT',
        f'The API config exposes {tools} MCP tools. A gateway serves at most'
        f' {_MAX_MCP_TOOLS:,} MCP tools.',
        _ALL_FILES,
        _CONTROL_PLANE,
    )
  return check


def _is_document(spec: dict[str, Any]) -> bool:
  """Returns whether a file is an API document, not only a $ref target.

  API Gateway reads a file with a root "openapi" or "swagger" key as an API
  document. It reads any other file of the API config as a $ref target.

  Args:
    spec: The parsed file.

  Returns:
    Whether the file has a root "openapi" or "swagger" key.
  """
  return 'openapi' in spec or 'swagger' in spec


def _api_name_host(spec: dict[str, Any]) -> str:
  """Returns the host that API Gateway uses for the API name, or ''."""
  if 'swagger' in spec:
    host = spec.get('host')
    return host if isinstance(host, str) else ''
  servers = spec.get('servers')
  endpoints = [
      server
      for server in (servers if isinstance(servers, list) else [])
      if isinstance(server, dict) and 'x-google-endpoint' in server
  ]
  if len(endpoints) != 1 or not isinstance(endpoints[0].get('url'), str):
    return ''
  try:
    url = parse.urlsplit(endpoints[0]['url'])
    if url.port is not None:
      return ''  # API Gateway rejects a custom port, and uses no host.
  except ValueError:
    return ''
  return url.hostname or ''


def _api_name(spec: dict[str, Any]) -> str:
  """Returns the API name that API Gateway gives an API document.

  API Gateway uses <major version>.<API name>. The major version is the first
  part of info.version. The API name is x-google-api-name (OpenAPI 2.0) or
  x-google-api-management.apiName (OpenAPI 3.x). Without it, API Gateway uses
  the host, or the managed service if the document has no host. A dotted API
  name, such as example.orders, has no major version.

  Args:
    spec: The parsed API document.

  Returns:
    The API name.
  """
  if 'swagger' in spec:
    name = spec.get('x-google-api-name')
  else:
    management = spec.get('x-google-api-management')
    name = (
        _field(management, 'apiName', 'api_name')
        if isinstance(management, dict)
        else None
    )
  if isinstance(name, str) and name:
    if len(name) <= _MAX_DOTTED_API_NAME_LENGTH and (
        _DOTTED_API_NAME_RE.fullmatch(name)
    ):
      return name
  else:
    host = _api_name_host(spec)
    name = re.sub(r'[^A-Za-z0-9]', '_', host) if host else _MANAGED_SERVICE
    if host and not re.search(r'^[A-Za-z_]', name):
      name = f'_{name}'
  info = spec.get('info')
  version = info.get('version') if isinstance(info, dict) else None
  version = '' if version is None else str(version)
  major = next((part for part in version.split('.') if part), version)
  major = re.sub(r'[^A-Za-z0-9.]', '_', major)
  return f'{major}.{name}' if major else name


def _check_api_names(
    check: _Validation, paths: list[str], specs: list[dict[str, Any]]
) -> None:
  """Checks that no two API documents of the config get the same API name."""
  files_by_name: dict[str, list[str]] = {}
  for path, spec in zip(paths, specs):
    if _is_document(spec):
      files_by_name.setdefault(_api_name(spec), []).append(path)
  field = 'x-google-api-management.apiName' if check.v3 else 'x-google-api-name'
  for name, files in sorted(files_by_name.items()):
    if len(files) > 1:
      check.error(
          'API_NAME_CONFLICT',
          f'These files get the same API name "{name}": {files}. API Gateway'
          ' names each document from the major version of info.version and'
          f' from {field}, or from the host if the document has no {field}.'
          ' It rejects documents with the same name with "OpenAPI files'
          ' includes conflicting API versions". Give each document its own'
          f' {field}, or merge the documents. If a file is only the target of'
          ' a $ref, remove its openapi or swagger key.',
          _ALL_FILES,
      )


def _metric_names(spec: dict[str, Any]) -> set[str]:
  """Returns the metric names that one OpenAPI 2.0 or 3.x spec defines."""
  if 'swagger' in spec:
    management = spec.get('x-google-management')
    metrics = management.get('metrics') if isinstance(management, dict) else []
    return {
        str(metric['name'])
        for metric in (metrics if isinstance(metrics, list) else [])
        if isinstance(metric, dict) and 'name' in metric
    }
  management = spec.get('x-google-api-management')
  metrics = management.get('metrics') if isinstance(management, dict) else {}
  return {str(name) for name in metrics} if isinstance(metrics, dict) else set()


def _limited_metric_names(spec: dict[str, Any]) -> set[str]:
  """Returns the metrics that the quota limits of an OpenAPI 3.x spec name."""
  management = spec.get('x-google-api-management')
  quota = management.get('quota') if isinstance(management, dict) else None
  limits = quota.get('limits') if isinstance(quota, dict) else None
  return {
      str(limit['metric'])
      for limit in (limits.values() if isinstance(limits, dict) else [])
      if isinstance(limit, dict) and 'metric' in limit
  }


def _check_duplicate_metrics(
    check: _Validation, paths: list[str], specs: list[dict[str, Any]]
) -> None:
  """Checks that no metric name is defined in more than one file."""
  files_by_metric: dict[str, list[str]] = {}
  for path, spec in zip(paths, specs):
    for name in _metric_names(spec):
      files_by_metric.setdefault(name, []).append(path)
  for name, files in sorted(files_by_metric.items()):
    if len(files) > 1:
      check.error(
          'DUPLICATE_METRIC',
          f'The metric "{name}" is defined in several files: {files}. API'
          f" Gateway rejects it with \"The '{name}' metric is already"
          ' defined. The metric name must be unique." Define each metric in'
          ' one document only.',
          _ALL_FILES,
      )


def _check_mcp_files(
    check: _Validation, paths: list[str], specs: list[dict[str, Any]]
) -> None:
  """Checks that at most one file of the API config turns on MCP."""
  mcp_files = [path for path, spec in zip(paths, specs) if _mcp_enabled(spec)]
  if len(mcp_files) > 1:
    check.error(
        'MCP_IN_SEVERAL_DOCUMENTS',
        f'These files of one API config have MCP settings: {mcp_files}. API'
        ' Gateway fails such an API config with "an internal error has'
        ' occurred". Put all MCP operations, x-google-mcp-tool, and'
        ' x-google-api-management.mcp in one document.',
        _ALL_FILES,
        _CONTROL_PLANE,
    )


def _model_router_locations(spec: dict[str, Any]) -> list[str]:
  """Returns where a spec sets x-google-model-router."""
  key = 'x-google-model-router'
  locations = [key] if key in spec else []
  paths = spec.get('paths')
  for path, path_item in (paths if isinstance(paths, dict) else {}).items():
    if not isinstance(path_item, dict):
      continue
    if key in path_item:
      locations.append(_loc('paths', path, key))
    for method, operation in path_item.items():
      if (
          str(method).lower() in _HTTP_METHODS
          and isinstance(operation, dict)
          and key in operation
      ):
        locations.append(_loc('paths', path, method, key))
  return locations


def _check_mcp_with_model_router(
    check: _Validation, paths: list[str], specs: list[dict[str, Any]]
) -> None:
  """Checks that an API config does not use both MCP and model routing."""
  if not any(_mcp_enabled(spec) for spec in specs):
    return
  several = len(paths) > 1
  locations = []
  for path, spec in zip(paths, specs):
    prefix = f'{path}: ' if several else ''
    locations += [prefix + loc for loc in _model_router_locations(spec)]
  if locations:
    check.error(
        'MCP_WITH_MODEL_ROUTER',
        'The API config uses MCP, and it sets x-google-model-router at'
        f' {locations}. API Gateway rejects it with "An API config must use'
        ' either MCP or model routing, not both." Remove one of them, or move'
        ' model routing to a different API config.',
        _ALL_FILES if several else locations[0],
        _CONTROL_PLANE,
    )


def _report(
    paths: list[str], specs: list[dict[str, Any]], checks: list[_Validation]
) -> dict[str, Any]:
  """Returns the JSON report for the files of one API config."""
  config_check = _check_config(paths, specs, checks)
  several = len(paths) > 1
  findings = []
  translations: dict[str, str] = {}
  query_operations: list[str] = []
  for path, check in [*zip(paths, checks), ('', config_check)]:
    prefix = f'{path}: ' if several and path else ''
    for finding in check.findings:
      findings.append({
          'rule': finding.rule,
          'severity': finding.severity,
          'message': prefix + finding.message,
          'location': finding.location,
          'doc': finding.doc,
          'file': path or None,
      })
    name_prefix = f'{os.path.basename(path)}: ' if several and path else ''
    for name, translation in check.path_translations.items():
      translations[name_prefix + name] = translation
    query_operations += [name_prefix + op for op in check.query_operations]
  findings.sort(key=lambda finding: finding['severity'] != _ERROR)
  index = next((i for i, spec in enumerate(specs) if _is_document(spec)), 0)
  first = specs[index]
  versions = {
      _openapi_version(spec)
      for spec in specs
      if _is_document(spec) or spec is first
  }
  report = {
      'status': 'FAIL' if any(_is_error(f) for f in findings) else 'PASS',
      'spec': paths[index],
      'files': paths,
      'openapi': str(first.get('openapi', first.get('swagger', ''))),
      'openapi_version': versions.pop() if len(versions) == 1 else 'mixed',
      'base_path': next((c.base_path for c in checks if c.base_path), ''),
      'backend_path_translation': translations,
      'path_parameters_as_query': query_operations,
      'operation_count': sum(check.operation_count for check in checks),
      'errors': [f['message'] for f in findings if _is_error(f)],
      'warnings': [f['message'] for f in findings if not _is_error(f)],
      'findings': findings,
      'note': _NOTE,
  }
  if any(check.exposed_tools is not None for check in checks):
    tools: list[dict[str, str]] = []
    for check in checks:
      tools.extend(check.exposed_tools or [])
    report['exposed_tool_count'] = len(tools)
    report['exposed_tools'] = tools
  return report


def _is_error(finding: dict[str, Any]) -> bool:
  return finding['severity'] == _ERROR


def validate_files(
    paths: Sequence[str], openapi3_only: bool = False
) -> dict[str, Any]:
  """Validates the OpenAPI files of one API config, and returns the report.

  Args:
    paths: The paths of the spec files.
    openapi3_only: Whether an OpenAPI 2.0 spec fails without other checks.

  Returns:
    The JSON report.

  Raises:
    OSError: A file cannot be read.
    RuntimeError: A file is not JSON, and PyYAML is not installed.
    ValueError: A file is not a JSON or YAML mapping.
  """
  unique: dict[str, str] = {}
  for path in paths:
    unique.setdefault(os.path.normpath(os.path.abspath(path)), path)
  spec_paths = list(unique.values())
  files = frozenset(unique)
  loaded = [_load_spec(path) for path in spec_paths]
  specs = [spec for spec, _ in loaded]
  documents = [spec for spec in specs if _is_document(spec)]
  has_document = bool(documents)
  v3 = not any('swagger' in spec for spec in specs)
  config_metrics = frozenset().union(*map(_metric_names, documents))
  config_limited_metrics = frozenset().union(
      *map(_limited_metric_names, documents)
  )
  checks = []
  for path, (spec, alias_lines) in zip(spec_paths, loaded):
    if has_document and not _is_document(spec):
      checks.append(_check_ref_target(spec, alias_lines, v3, path, files))
    else:
      checks.append(
          _validate(
              spec,
              alias_lines,
              openapi3_only=openapi3_only,
              path=path,
              files=files,
              config_metrics=config_metrics,
              config_limited_metrics=config_limited_metrics,
          )
      )
  return _report(spec_paths, specs, checks)


def main(argv: list[str] | None = None) -> int:
  parser = argparse.ArgumentParser(
      description=(
          'Check OpenAPI 2.0 or 3.x specs for the Google Cloud API Gateway'
          ' problems in the API Gateway skills. Prints a JSON report on'
          ' stdout. It does not check general OpenAPI validity.'
      ),
      epilog=(
          'Exit codes: 0 = PASS (read the warnings), 1 = FAIL (fix the'
          ' errors), 2 = a file cannot be read or parsed, or PyYAML is not'
          ' installed. Example, from the skill directory: python3'
          ' scripts/validate_apigw_openapi.py --spec=/path/to/openapi.yaml'
      ),
  )
  parser.add_argument(
      '--spec',
      required=True,
      action='append',
      help=(
          'Path to an OpenAPI YAML or JSON spec file to validate. Repeat the'
          ' flag for an API config with several OpenAPI files. Each finding'
          ' names its file.'
      ),
  )
  parser.add_argument(
      '--openapi3-only',
      action='store_true',
      help=(
          'Fail an OpenAPI 2.0 (swagger) spec, and tell the user to convert'
          ' it to OpenAPI 3.x. Without this flag, the script checks an'
          ' OpenAPI 2.0 spec with the OpenAPI 2.0 rules.'
      ),
  )
  args = parser.parse_args(argv)

  try:
    report = validate_files(args.spec, args.openapi3_only)
  except (OSError, RuntimeError, ValueError) as exc:
    print(f'Error: {exc}', file=sys.stderr)
    return 2
  print(json.dumps(report, indent=2))
  if report['errors']:
    print(
        'API Gateway OpenAPI validation failed with'
        f' {len(report["errors"])} error(s).',
        file=sys.stderr,
    )
    return 1
  return 0


if __name__ == '__main__':
  sys.exit(main())
