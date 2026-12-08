#!/usr/bin/env python3
"""Parses a local AASA file and matches sample URLs against app link rules.

Provides self-contained parsing and URL matching for Apple App Site Association
(AASA) files using only the Python standard library so the script can run in
standalone developer environments without external dependencies.
"""

from __future__ import annotations

import argparse
from collections.abc import Mapping, Sequence
import dataclasses
import enum
import json
import pathlib
import re
import sys
from typing import Any
import urllib.parse

_LEGACY_EXCLUSION_PREFIX = 'NOT '
_JSON_STRING_OR_TRAILING_COMMA_RE = re.compile(
    r'("(?:\\.|[^"\\])*")|,(?=\s*[}\]])'
)
_TRUTHY_EXCLUDE_NUMERIC_PREFIX_RE = re.compile(r'^[+-]?0*[1-9]')


class PatternType(enum.Enum):
  """URL component type being matched against an AASA wildcard pattern."""

  PATH = 'path'
  QUERY_PARAM = 'query_param'
  FRAGMENT = 'fragment'


def _is_valid_app_id(app_id: str) -> bool:
  """Returns True if app_id has non-empty '<team_id>.<bundle_id>' parts."""
  team_id, separator, bundle_id = app_id.partition('.')
  return bool(team_id and separator and bundle_id)


def _parse_raw_query_params(
    raw_query: str,
) -> dict[str, tuple[str | None, ...]]:
  """Parses raw percent-encoded query parameters while preserving encoding.

  Valueless items without '=' (e.g., '?flag') map to None, while items with an
  explicit '=' and empty value (e.g., '?flag=') map to '', matching how iOS
  distinguishes nil vs empty NSURLQueryItem values.

  Args:
    raw_query: Raw query string from urllib.parse.urlsplit (without '?').

  Returns:
    Mapping from parameter name to deduplicated tuple of raw values (or None).
  """
  if not raw_query:
    return {}
  grouped: dict[str, list[str | None]] = {}
  for segment in raw_query.split('&'):
    if not segment:
      continue
    if '=' in segment:
      key, value = segment.split('=', 1)
    else:
      key, value = segment, None
    existing_values = grouped.setdefault(key, [])
    if value not in existing_values:
      existing_values.append(value)
  return {key: tuple(values) for key, values in grouped.items()}


@dataclasses.dataclass(frozen=True)
class FinalUrl:
  """Parsed URL representation preserving raw percent-encoded components.

  Attributes:
    scheme: Lowercase URL scheme (e.g., 'https').
    domain: Lowercase hostname without port or path.
    path: Raw percent-encoded URL path, or None for bare root URLs.
    query_params: Mapping from parameter name to ordered raw values (or None for
      valueless items without '=').
    url_fragment: Raw percent-encoded fragment after '#' ('' when '#' is present
      with an empty fragment), or None when '#' is absent.
  """

  scheme: str
  domain: str
  path: str | None = None
  query_params: Mapping[str, Sequence[str | None]] = dataclasses.field(
      default_factory=dict
  )
  url_fragment: str | None = None

  @classmethod
  def from_url(cls, url_str: str) -> FinalUrl:
    """Parses a full URL string into a FinalUrl instance.

    Args:
      url_str: Full URL containing at least scheme and domain.

    Returns:
      Constructed FinalUrl instance.

    Raises:
      ValueError: If url_str is missing a scheme or domain.
    """
    split_url = urllib.parse.urlsplit(url_str)
    if not split_url.scheme:
      raise ValueError(f'URL is missing scheme: {url_str}')
    if not split_url.hostname:
      raise ValueError(f'URL is missing domain: {url_str}')

    # Partition on '#' from the raw URL so an empty fragment ('https://x.com#')
    # stays '' rather than collapsing to None like urlsplit().fragment.
    _, has_fragment, fragment_str = url_str.partition('#')
    path_val = split_url.path if split_url.path else None
    fragment_val = fragment_str if has_fragment else None

    return cls(
        scheme=split_url.scheme,
        domain=split_url.hostname,
        path=path_val,
        query_params=_parse_raw_query_params(split_url.query),
        url_fragment=fragment_val,
    )


@dataclasses.dataclass(frozen=True)
class AasaUnifiedPath:
  """Unified representation of legacy 'paths' and modern 'components' rules.

  Attributes:
    path: Wildcard path pattern ('/' in components or legacy path entry), or
      None when the component omits '/' (matches any path).
    query_parameters: Mapping from required query parameter key to wildcard
      value pattern, or None when specified via string shorthand ('?': 'key').
    url_fragment: Wildcard fragment pattern ('#'), or None when omitted.
    is_excluded: True when matching URLs are excluded from app handling.
    is_case_sensitive: True when pattern matching is case-sensitive.
    is_percent_encoded: True when URL components are matched percent-encoded;
      False when URL components are percent-decoded before matching.
    comment: Optional human-readable comment preserved from component rules
      (ignored in equality comparisons).
  """

  path: str | None = None
  query_parameters: Mapping[str, str | None] = dataclasses.field(
      default_factory=dict
  )
  url_fragment: str | None = None
  is_excluded: bool = False
  is_case_sensitive: bool = True
  is_percent_encoded: bool = True
  comment: str | None = dataclasses.field(default=None, compare=False)

  def to_rule_dict(self) -> dict[str, Any]:
    """Serializes this rule into an AASA component-style dictionary."""
    rule: dict[str, Any] = {}
    if self.path is not None:
      rule['/'] = self.path
    if self.query_parameters:
      if len(self.query_parameters) == 1:
        only_key, only_val = next(iter(self.query_parameters.items()))
        if only_val is None:
          rule['?'] = only_key
        else:
          rule['?'] = {only_key: only_val}
      else:
        rule['?'] = {
            key: val if val is not None else ''
            for key, val in self.query_parameters.items()
        }
    if self.url_fragment is not None:
      rule['#'] = self.url_fragment
    if self.is_excluded:
      rule['exclude'] = True
    if not self.is_case_sensitive:
      rule['caseSensitive'] = False
    if not self.is_percent_encoded:
      rule['percentEncoded'] = False
    if self.comment is not None:
      rule['comment'] = self.comment
    return rule


def remove_json_trailing_commas(json_text: str) -> str:
  """Removes trailing commas before '}' or ']' outside JSON string literals."""
  return _JSON_STRING_OR_TRAILING_COMMA_RE.sub(
      lambda match: match.group(1) or '', json_text
  )


def parse_aasa_json(raw_text: str) -> dict[str, Any] | None:
  """Parses AASA JSON text (tolerating BOM/trailing commas) for 'applinks'.

  Args:
    raw_text: Raw contents of an apple-app-site-association file.

  Returns:
    The 'applinks' dictionary if valid JSON containing an 'applinks' object,
    or None if raw_text is empty, malformed JSON, or missing 'applinks'.
  """
  normalized = raw_text.lstrip('\ufeff').strip() if raw_text else ''
  if not normalized:
    return None
  parsed: Any = None
  try:
    parsed = json.loads(normalized)
  except json.JSONDecodeError:
    cleaned = remove_json_trailing_commas(normalized)
    try:
      parsed = json.loads(cleaned)
    except json.JSONDecodeError:
      return None

  if not isinstance(parsed, dict):
    return None
  applinks = parsed.get('applinks')
  if not isinstance(applinks, dict):
    return None
  return applinks


def _extract_bool_default(
    primary_defaults: Mapping[str, Any],
    fallback_defaults: Mapping[str, Any],
    key: str,
) -> bool:
  """Resolves a boolean AASA default with detail -> global -> True fallback."""
  primary_val = primary_defaults.get(key)
  if isinstance(primary_val, bool):
    return primary_val
  fallback_val = fallback_defaults.get(key)
  if isinstance(fallback_val, bool):
    return fallback_val
  return True


def _parse_exclude_flag(raw_exclude: Any) -> bool:
  """Evaluates component 'exclude' using iOS NSNumber/NSString boolValue rules.

  On iOS, non-boolean 'exclude' values are coerced via Foundation's boolValue:
  booleans keep their truth value, non-zero numbers evaluate to True, and
  strings evaluate to True when (after optional ASCII whitespace) they begin
  with 't', 'T', 'y', 'Y', or an optional sign/zeros followed by digits 1-9.

  Args:
    raw_exclude: Raw JSON value of the 'exclude' key in an AASA component.

  Returns:
    Coerced boolean exclusion flag.
  """
  if isinstance(raw_exclude, bool):
    return raw_exclude
  if isinstance(raw_exclude, (int, float)):
    return raw_exclude != 0
  if isinstance(raw_exclude, str):
    stripped = raw_exclude.lstrip(' \t\n\r\f\v')
    if not stripped:
      return False
    if stripped[0] in ('t', 'T', 'y', 'Y'):
      return True
    return _TRUTHY_EXCLUDE_NUMERIC_PREFIX_RE.match(stripped) is not None
  return False


def _parse_component_query(raw_query: Any) -> dict[str, str | None]:
  """Parses component '?' field from either a string or key-value object."""
  if isinstance(raw_query, str) and raw_query:
    return {raw_query: None}
  if isinstance(raw_query, dict):
    # On iOS, a '?' dictionary containing any non-string value is rejected as
    # malformed rather than partially applied.
    if all(
        isinstance(key, str) and isinstance(val, str)
        for key, val in raw_query.items()
    ):
      return {key: val for key, val in raw_query.items() if key}
    return {}
  return {}


class AasaPathEnumerator:
  """Enumerates unified AASA path rules for a target iOS app ID."""

  def __init__(self, applinks_data: Mapping[str, Any]):
    """Initializes the enumerator from a parsed 'applinks' dictionary.

    Args:
      applinks_data: Parsed 'applinks' JSON object from an AASA file.
    """
    raw_defaults = applinks_data.get('defaults')
    self._global_defaults: Mapping[str, Any] = (
        raw_defaults if isinstance(raw_defaults, dict) else {}
    )
    raw_details = applinks_data.get('details')
    self._details_list: Sequence[Any] = (
        raw_details if isinstance(raw_details, list) else ()
    )

  def has_app(self, app_id: str) -> bool:
    """Returns True if a valid '<team_id>.<bundle_id>' exists in details."""
    return self._find_app_detail(app_id) is not None

  def enumerate_paths(self, app_id: str) -> list[AasaUnifiedPath]:
    """Enumerates all AASA rules for the first matching app_id entry.

    Args:
      app_id: Full Apple application identifier ('<team_id>.<bundle_id>').

    Returns:
      Ordered list of AasaUnifiedPath rules for app_id, or an empty list if
      app_id is malformed, absent, or explicitly configured with empty rules.
    """
    detail = self._find_app_detail(app_id)
    if detail is None:
      return []
    return self._build_paths(detail)

  def _find_app_detail(self, app_id: str) -> Mapping[str, Any] | None:
    """Returns the first details dict matching app_id, or None."""
    if not _is_valid_app_id(app_id):
      return None
    for detail in self._details_list:
      if not isinstance(detail, dict):
        continue
      raw_app_ids = detail.get('appIDs')
      raw_app_id = detail.get('appID')
      # Whenever 'appIDs' is an array (even if empty or containing non-string
      # elements), iOS evaluates only 'appIDs' and ignores singular 'appID'.
      # Non-array 'appIDs' values fall back to singular 'appID'.
      if isinstance(raw_app_ids, list):
        if any(
            isinstance(candidate, str) and candidate == app_id
            for candidate in raw_app_ids
        ):
          return detail
      elif isinstance(raw_app_id, str) and raw_app_id == app_id:
        return detail
    return None

  def _build_paths(self, detail: Mapping[str, Any]) -> list[AasaUnifiedPath]:
    """Builds AasaUnifiedPath objects from 'components' or legacy 'paths'."""
    raw_detail_defaults = detail.get('defaults')
    detail_defaults: Mapping[str, Any] = (
        raw_detail_defaults if isinstance(raw_detail_defaults, dict) else {}
    )
    default_case_sensitive = _extract_bool_default(
        detail_defaults, self._global_defaults, 'caseSensitive'
    )
    default_percent_encoded = _extract_bool_default(
        detail_defaults, self._global_defaults, 'percentEncoded'
    )
    wildcard_fallback = [
        AasaUnifiedPath(
            path='*',
            is_case_sensitive=default_case_sensitive,
            is_percent_encoded=default_percent_encoded,
        )
    ]

    # Note: 'substitutionVariables' (e.g., '$(var)') are not expanded and are
    # treated as literal pattern text.
    if 'components' in detail:
      raw_components = detail.get('components')
      # Modern 'components' takes precedence over 'paths' whenever present: an
      # empty array [] matches no URLs, while non-array or non-dict elements
      # fall back to matching all paths ('*').
      if not isinstance(raw_components, list):
        return wildcard_fallback
      built_components: list[AasaUnifiedPath] = []
      for component in raw_components:
        if not isinstance(component, dict):
          return wildcard_fallback
        built_components.append(
            self._parse_component(
                component=component,
                default_case_sensitive=default_case_sensitive,
                default_percent_encoded=default_percent_encoded,
            )
        )
      return built_components

    if 'paths' in detail:
      raw_paths = detail.get('paths')
      if not isinstance(raw_paths, list):
        return wildcard_fallback
      built_paths: list[AasaUnifiedPath] = []
      for path_entry in raw_paths:
        if not isinstance(path_entry, str):
          return wildcard_fallback
        built_paths.append(
            self._parse_legacy_path(
                raw_path=path_entry,
                default_case_sensitive=default_case_sensitive,
                default_percent_encoded=default_percent_encoded,
            )
        )
      return built_paths

    # An app detail entry omitting both 'components' and 'paths' defaults to
    # matching all URLs on iOS.
    return wildcard_fallback

  def _parse_component(
      self,
      component: Mapping[str, Any],
      default_case_sensitive: bool,
      default_percent_encoded: bool,
  ) -> AasaUnifiedPath:
    """Converts a single AASA component dict into an AasaUnifiedPath."""
    raw_path = component.get('/')
    path_val = raw_path if isinstance(raw_path, str) else None
    raw_fragment = component.get('#')
    fragment_val = raw_fragment if isinstance(raw_fragment, str) else None
    raw_case = component.get('caseSensitive')
    is_case_sensitive = (
        raw_case if isinstance(raw_case, bool) else default_case_sensitive
    )
    raw_percent = component.get('percentEncoded')
    is_percent_encoded = (
        raw_percent
        if isinstance(raw_percent, bool)
        else default_percent_encoded
    )
    is_excluded = _parse_exclude_flag(component.get('exclude'))
    raw_comment = component.get('comment')
    comment_val = raw_comment if isinstance(raw_comment, str) else None

    return AasaUnifiedPath(
        path=path_val,
        query_parameters=_parse_component_query(component.get('?')),
        url_fragment=fragment_val,
        is_excluded=is_excluded,
        is_case_sensitive=is_case_sensitive,
        is_percent_encoded=is_percent_encoded,
        comment=comment_val,
    )

  def _parse_legacy_path(
      self,
      raw_path: str,
      default_case_sensitive: bool,
      default_percent_encoded: bool,
  ) -> AasaUnifiedPath:
    """Converts a legacy 'paths' string (supporting 'NOT ') into a rule."""
    if raw_path.startswith(_LEGACY_EXCLUSION_PREFIX):
      is_excluded = True
      cleaned_path = raw_path[len(_LEGACY_EXCLUSION_PREFIX) :]
    else:
      is_excluded = False
      cleaned_path = raw_path
    return AasaUnifiedPath(
        path=cleaned_path,
        is_excluded=is_excluded,
        is_case_sensitive=default_case_sensitive,
        is_percent_encoded=default_percent_encoded,
    )


def _compile_wildcard_regex(pattern: str, slash_pattern: str = r'\/') -> str:
  """Compiles an AASA wildcard pattern (* and ?) into a regular expression."""
  regex_parts: list[str] = []
  for char in pattern:
    if char == '*':
      if not regex_parts or regex_parts[-1] != '.*':
        regex_parts.append('.*')
    elif char == '?':
      regex_parts.append('.')
    elif char == '/':
      regex_parts.append(slash_pattern)
    else:
      regex_parts.append(re.escape(char))
  return ''.join(regex_parts)


def pattern_match(
    aasa_pattern: str,
    string_to_match: str,
    pattern_type: PatternType,
    is_percent_encoded: bool = True,
    is_case_sensitive: bool = True,
) -> bool:
  """Matches string_to_match against an AASA wildcard pattern (* and ?).

  Args:
    aasa_pattern: Pattern string from AASA path, query value, or fragment.
    string_to_match: Candidate URL component string to evaluate.
    pattern_type: Component type (PATH applies iOS slash normalization).
    is_percent_encoded: If False, percent-decodes string_to_match before
      comparing against the unencoded aasa_pattern.
    is_case_sensitive: If False, folds case on both pattern and target.

  Returns:
    True if string_to_match matches aasa_pattern across the full component.
  """
  processed_pattern = aasa_pattern
  processed_target = string_to_match
  if not is_percent_encoded:
    # When percentEncoded is false, iOS compares the pattern against the
    # percent-decoded URL component while keeping '*' and '?' in the pattern
    # active as wildcards.
    processed_target = urllib.parse.unquote(processed_target)
  if not is_case_sensitive:
    processed_pattern = processed_pattern.lower()
    processed_target = processed_target.lower()

  if pattern_type != PatternType.PATH:
    aasa_regex = _compile_wildcard_regex(processed_pattern)
    return re.fullmatch(aasa_regex, processed_target) is not None

  collapsed_pattern = re.sub(r'/+', '/', processed_pattern)
  if collapsed_pattern in ('', '/'):
    # Empty ('') and root ('/') path patterns match only root/slash-only URLs.
    aasa_regex = '/*'
  else:
    if collapsed_pattern.endswith('/'):
      collapsed_pattern = collapsed_pattern[:-1]
    if collapsed_pattern == '/*':
      aasa_regex = '/*.*'
    elif collapsed_pattern.endswith('/*'):
      # A trailing '/*' matches the base path itself as well as any subpath
      # beneath it (e.g., '/path/*' matches '/path', '/path/', and '/path/a',
      # while rejecting '/pathfoo').
      base_pattern = collapsed_pattern[:-2]
      leading_slashes = '' if base_pattern.startswith('/') else '/*'
      base_regex = _compile_wildcard_regex(base_pattern, slash_pattern='/+')
      aasa_regex = f'{leading_slashes}{base_regex}(?:/+.*)?/*'
    else:
      leading_slashes = '' if collapsed_pattern.startswith('/') else '/*'
      body_regex = _compile_wildcard_regex(
          collapsed_pattern, slash_pattern='/+'
      )
      aasa_regex = f'{leading_slashes}{body_regex}/*'
  return re.fullmatch(aasa_regex, processed_target) is not None


def matches_path(unified_path: AasaUnifiedPath, final_url: FinalUrl) -> bool:
  """Returns True if final_url's path matches unified_path's path pattern."""
  if unified_path.path is None:
    return True
  # Bare root URLs ('https://example.com') carry an implicit '/' path in HTTP
  # and Universal Links evaluation.
  return pattern_match(
      aasa_pattern=unified_path.path,
      string_to_match=final_url.path or '/',
      pattern_type=PatternType.PATH,
      is_percent_encoded=unified_path.is_percent_encoded,
      is_case_sensitive=unified_path.is_case_sensitive,
  )


def matches_query_params(
    unified_path: AasaUnifiedPath, final_url: FinalUrl
) -> bool:
  """Returns True if all required query parameters in unified_path match."""
  for key, value_pattern in unified_path.query_parameters.items():
    candidate_values = final_url.query_params.get(key)
    if candidate_values is None:
      return False
    if value_pattern is None:
      # String shorthand ('?': 'param') requires a valueless query item
      # ('?param' without '='), matching NSURLQueryItem.value == nil on iOS.
      if any(candidate_val is not None for candidate_val in candidate_values):
        return False
      continue
    for candidate_val in candidate_values:
      if not pattern_match(
          aasa_pattern=value_pattern,
          string_to_match=candidate_val or '',
          pattern_type=PatternType.QUERY_PARAM,
          is_percent_encoded=unified_path.is_percent_encoded,
          is_case_sensitive=unified_path.is_case_sensitive,
      ):
        return False
  return True


def matches_fragment(
    unified_path: AasaUnifiedPath, final_url: FinalUrl
) -> bool:
  """Returns True if final_url's fragment matches unified_path's fragment."""
  if unified_path.url_fragment is None:
    return True
  return pattern_match(
      aasa_pattern=unified_path.url_fragment,
      string_to_match=final_url.url_fragment or '',
      pattern_type=PatternType.FRAGMENT,
      is_percent_encoded=unified_path.is_percent_encoded,
      is_case_sensitive=unified_path.is_case_sensitive,
  )


class AasaPathMatcher:
  """Evaluates URLs sequentially against enumerated AasaUnifiedPath rules."""

  def __init__(self, unified_paths: Sequence[AasaUnifiedPath]):
    """Initializes the matcher with ordered AASA rules (first match wins)."""
    self._unified_paths = tuple(unified_paths)

  def find_matching_rule(self, final_url: FinalUrl) -> AasaUnifiedPath | None:
    """Returns the first rule matching final_url, or None if unmatched.

    Args:
      final_url: Parsed candidate URL to evaluate.

    Returns:
      The first matching AasaUnifiedPath (included or excluded), or None when no
      rule matches.
    """
    for unified_path in self._unified_paths:
      if (
          matches_path(unified_path, final_url)
          and matches_query_params(unified_path, final_url)
          and matches_fragment(unified_path, final_url)
      ):
        return unified_path
    return None


def match_urls_against_aasa_file(
    aasa_path: pathlib.Path,
    app_id: str,
    urls: Sequence[str],
) -> dict[str, Any]:
  """Parses a local AASA file and evaluates each sample URL in order.

  Args:
    aasa_path: Path to the local apple-app-site-association file.
    app_id: Full Apple application identifier ('<team_id>.<bundle_id>').
    urls: Candidate full URLs to match against the AASA rules.

  Returns:
    JSON-serializable summary containing 'aasa_file', 'app_id', 'aasa_status',
    and per-URL match 'results'.

  Raises:
    ValueError: If app_id is empty or any URL is missing a scheme or domain.
  """
  if not app_id or not app_id.strip():
    raise ValueError('--app-id must be a non-empty <team_id>.<bundle_id>.')
  parsed_urls = [(url_str, FinalUrl.from_url(url_str)) for url_str in urls]

  if not aasa_path.is_file():
    return _build_unmatched_report(aasa_path, app_id, 'missing_file', urls)

  applinks_data = parse_aasa_json(
      aasa_path.read_text(encoding='utf-8-sig', errors='replace')
  )
  if applinks_data is None:
    return _build_unmatched_report(aasa_path, app_id, 'invalid_json', urls)

  enumerator = AasaPathEnumerator(applinks_data)
  if not enumerator.has_app(app_id):
    return _build_unmatched_report(aasa_path, app_id, 'app_not_found', urls)

  unified_paths = enumerator.enumerate_paths(app_id)
  matcher = AasaPathMatcher(unified_paths)
  results: list[dict[str, Any]] = []
  for url_str, final_url in parsed_urls:
    matched_path = matcher.find_matching_rule(final_url)
    if matched_path is None:
      results.append(
          {'url': url_str, 'status': 'Unmatched', 'matched_rule': None}
      )
    else:
      status = 'Excluded' if matched_path.is_excluded else 'Matched'
      results.append({
          'url': url_str,
          'status': status,
          'matched_rule': matched_path.to_rule_dict(),
      })

  return {
      'aasa_file': str(aasa_path),
      'app_id': app_id,
      'aasa_status': 'ok',
      'results': results,
  }


def _build_unmatched_report(
    aasa_path: pathlib.Path,
    app_id: str,
    aasa_status: str,
    urls: Sequence[str],
) -> dict[str, Any]:
  """Builds an all-Unmatched report when AASA prerequisites are not met."""
  return {
      'aasa_file': str(aasa_path),
      'app_id': app_id,
      'aasa_status': aasa_status,
      'results': [
          {'url': url_str, 'status': 'Unmatched', 'matched_rule': None}
          for url_str in urls
      ],
  }


def _build_arg_parser() -> argparse.ArgumentParser:
  """Constructs the CLI argument parser."""
  parser = argparse.ArgumentParser(
      description=(
          'Parse a local AASA file and classify sample URLs as Matched, '
          'Excluded, or Unmatched.'
      )
  )
  parser.add_argument(
      '--aasa',
      required=True,
      type=pathlib.Path,
      help='Path to the local apple-app-site-association file.',
  )
  parser.add_argument(
      '--app-id',
      required=True,
      help='Full Apple application identifier (<team_id>.<bundle_id>).',
  )
  parser.add_argument(
      'urls',
      nargs='+',
      help='One or more full sample URLs (https://...) to evaluate.',
  )
  return parser


def main(argv: Sequence[str] | None = None) -> int:
  """CLI entry point returning exit status code."""
  parser = _build_arg_parser()
  args = parser.parse_args(argv)
  try:
    report = match_urls_against_aasa_file(
        aasa_path=args.aasa,
        app_id=args.app_id,
        urls=args.urls,
    )
  except ValueError as err:
    print(f'Error: {err}', file=sys.stderr)
    return 2

  print(json.dumps(report, indent=2))
  return 0


if __name__ == '__main__':
  sys.exit(main())
