#!/usr/bin/env python3
"""Deterministic validator for OpenTelemetry Transformation Language (OTTL).

Validates OTTL filter conditions (`filter-by-condition:3`, `secops_filter:2`),
transform statements (`transform:2`), and OpenTelemetry Collector YAML pipeline
configs for Bindplane OP and Google SecOps native `logProcessingPipelines`:
  1. Quote syntax (double quotes only; rejects single-quoted literals).
  2. Balanced parentheses `()`, brackets `[]`, braces `{}`, and quotes `""`.
  3. Logical and comparison operators (`and`, `or`, `not`, `==`, `!=`, `<`,
     `<=`, `>`, `>=`; rejects `&&`, `||`, `!`, and single `=`).
  4. Null literal syntax (`nil` only; rejects `null`, `NULL`, `None`).
  5. Statement vs. Condition mode:
     - `statement`: Must start with a known lowercase Editor (`set`,
       `replace_pattern`, etc.) and optionally a `where <condition>` clause.
     - `condition`: Must be a boolean expression; rejects top-level Editors.
  6. Function names against official OTTL Editors (lowercase) and Converters
     (PascalCase) and context path roots (`log`, `resource`, `datapoint`,
     `metric`, `span`, `spanevent`).
  7. Regular expression compilation and double-escaped backslash checks.
  8. Pipeline `body` state (`map` vs `string`), dotted map key fail-open traps
     (`body["a.b"]`), `IsMap(body)` batch-drop guards under
     `error_mode: propagate`, narrow credential redaction scope checks,
     never-drop lateral movement/poisoning ports (`5355`, `137-139`, `445`,
     `135`, `389`, `636`), DNS 0x20 case normalization, and tuple pinning.
"""

import argparse
from collections.abc import Sequence
import difflib
import json
import pathlib
import re
import sys
from typing import Any

KNOWN_EDITORS = frozenset({
    "append",
    "convert_gauge_to_sum",
    "convert_sum_to_gauge",
    "convert_summary_count_val_to_sum",
    "convert_summary_quantile_val_to_gauge",
    "convert_summary_sum_val_to_sum",
    "copy_metric",
    "delete_index",
    "delete_key",
    "delete_matching_keys",
    "extract_count_metric",
    "extract_sum_metric",
    "flatten",
    "keep_keys",
    "keep_matching_keys",
    "limit",
    "merge_histogram_buckets",
    "merge_maps",
    "replace_all_matches",
    "replace_all_patterns",
    "replace_match",
    "replace_pattern",
    "scale_metric",
    "set",
    "set_semconv_span_name",
    "truncate_all",
    "truncate_time",
})

KNOWN_CONVERTERS = frozenset({
    "Append",
    "Base64Decode",
    "Bool",
    "CommunityID",
    "Concat",
    "ConvertAttributesToElementsXML",
    "ConvertCase",
    "ConvertTextToElementsXML",
    "Day",
    "Decode",
    "DeleteKey",
    "Double",
    "Duration",
    "ExtractGrokPatterns",
    "ExtractPatterns",
    "FNV",
    "Format",
    "GetXML",
    "HasPrefix",
    "HasSuffix",
    "Hex",
    "Hour",
    "Hours",
    "InsertXML",
    "Int",
    "IsBool",
    "IsDouble",
    "IsInCIDR",
    "IsInt",
    "IsList",
    "IsMap",
    "IsMatch",
    "IsString",
    "IsValidLuhn",
    "Len",
    "Log",
    "MD5",
    "Microseconds",
    "Milliseconds",
    "Minute",
    "Minutes",
    "Month",
    "Murmur3Hash",
    "Murmur3Hash128",
    "Nanoseconds",
    "Now",
    "ParseCEF",
    "ParseCSV",
    "ParseInt",
    "ParseJSON",
    "ParseKeyValue",
    "ParseLEEF",
    "ParseSeverity",
    "ParseSimplifiedXML",
    "ParseXML",
    "RegexExtract",
    "RemoveXML",
    "ReplaceMatch",
    "ReplacePattern",
    "SHA1",
    "SHA256",
    "SHA512",
    "Second",
    "Seconds",
    "SliceToMap",
    "Sort",
    "SpanID",
    "Split",
    "String",
    "Substring",
    "Time",
    "ToKeyValueString",
    "TraceID",
    "Trim",
    "TruncateTime",
    "UUID",
    "Unix",
    "UnixMicro",
    "UnixMilli",
    "UnixNano",
    "UnixSeconds",
    "Url",
    "UserAgent",
    "Weekday",
    "Year",
})

CONTEXT_PATHS = {
    "log": frozenset({
        "body",
        "attributes",
        "resource",
        "instrumentation_scope",
        "time",
        "time_unix_nano",
        "observed_time",
        "observed_time_unix_nano",
        "severity_number",
        "severity_text",
        "flags",
        "trace_id",
        "span_id",
        "dropped_attributes_count",
        "cache",
        "log",
    }),
    "resource": frozenset({
        "attributes",
        "dropped_attributes_count",
        "cache",
        "resource",
    }),
    "datapoint": frozenset({
        "attributes",
        "time",
        "time_unix_nano",
        "start_time",
        "start_time_unix_nano",
        "value_int",
        "value_double",
        "count",
        "sum",
        "bucket_counts",
        "explicit_bounds",
        "exemplars",
        "flags",
        "min",
        "max",
        "metric",
        "resource",
        "instrumentation_scope",
        "cache",
        "datapoint",
    }),
    "metric": frozenset({
        "name",
        "description",
        "unit",
        "type",
        "aggregation_temporality",
        "is_monotonic",
        "datapoints",
        "resource",
        "instrumentation_scope",
        "cache",
        "metric",
    }),
    "span": frozenset({
        "trace_id",
        "span_id",
        "trace_state",
        "parent_span_id",
        "name",
        "kind",
        "start_time",
        "start_time_unix_nano",
        "end_time",
        "end_time_unix_nano",
        "attributes",
        "dropped_attributes_count",
        "events",
        "dropped_events_count",
        "links",
        "dropped_links_count",
        "status",
        "resource",
        "instrumentation_scope",
        "cache",
        "span",
    }),
    "spanevent": frozenset({
        "time",
        "time_unix_nano",
        "name",
        "attributes",
        "dropped_attributes_count",
        "span",
        "resource",
        "instrumentation_scope",
        "cache",
        "spanevent",
    }),
}

RESERVED_KEYWORDS = frozenset({
    "and",
    "or",
    "not",
    "where",
    "true",
    "false",
    "nil",
})

SEVERITY_ENUMS = frozenset({
    "SEVERITY_NUMBER_UNSPECIFIED",
    "SEVERITY_NUMBER_TRACE",
    "SEVERITY_NUMBER_TRACE2",
    "SEVERITY_NUMBER_TRACE3",
    "SEVERITY_NUMBER_TRACE4",
    "SEVERITY_NUMBER_DEBUG",
    "SEVERITY_NUMBER_DEBUG2",
    "SEVERITY_NUMBER_DEBUG3",
    "SEVERITY_NUMBER_DEBUG4",
    "SEVERITY_NUMBER_INFO",
    "SEVERITY_NUMBER_INFO2",
    "SEVERITY_NUMBER_INFO3",
    "SEVERITY_NUMBER_INFO4",
    "SEVERITY_NUMBER_WARN",
    "SEVERITY_NUMBER_WARN2",
    "SEVERITY_NUMBER_WARN3",
    "SEVERITY_NUMBER_WARN4",
    "SEVERITY_NUMBER_ERROR",
    "SEVERITY_NUMBER_ERROR2",
    "SEVERITY_NUMBER_ERROR3",
    "SEVERITY_NUMBER_ERROR4",
    "SEVERITY_NUMBER_FATAL",
    "SEVERITY_NUMBER_FATAL2",
    "SEVERITY_NUMBER_FATAL3",
    "SEVERITY_NUMBER_FATAL4",
})

VALID_STRING_ESCAPES = frozenset({'"', "\\", "n", "r", "t"})

NEVER_DROP_PORTS = {
    88: "Kerberos authentication traffic",
    135: "MS-RPC (lateral movement / DCOM / WMI)",
    137: (
        "NBT-NS (NetBIOS Name Service - critical for Responder/Inveigh "
        "poisoning detection)"
    ),
    138: "NetBIOS Datagram Service",
    139: "NetBIOS Session Service (SMB over NetBIOS)",
    389: "LDAP (Active Directory reconnaissance / BloodHound)",
    445: "SMB (lateral movement / PsExec / file shares)",
    636: "LDAPS (Active Directory reconnaissance)",
    5355: (
        "LLMNR (Link-Local Multicast Name Resolution - keep only 1900 SSDP "
        "and 5353 mDNS in multicast drop lists)"
    ),
}

TYPO_PORT_WARNINGS = {
    131: (
        "Port 131 is unassigned and is frequently a typo for 137 (NBT-NS). "
        "Neither 131 nor 137 should be dropped."
    ),
}

_REGEX_FN_ARG_INDEX = {
    "IsMatch": 2,
    "replace_pattern": 2,
    "ReplacePattern": 2,
    "replace_all_patterns": 3,
    "delete_matching_keys": 2,
    "keep_matching_keys": 2,
    "ExtractPatterns": 2,
    "RegexExtract": 2,
}
_REGEX_FN_CALL_RE = re.compile(
    r"\b(" + "|".join(_REGEX_FN_ARG_INDEX) + r")\s*\("
)
_STR_PLACEHOLDER_RE = re.compile(r"^__STR_(\d+)__$")
_BODY_SCALAR_FN_RE = re.compile(
    r"\b(IsMatch|replace_pattern|ReplacePattern|HasPrefix|HasSuffix|Concat|"
    r"Split)\s*\(\s*body\s*,"
)
_PORT_COMPARISON_RE = re.compile(
    r'body\[\s*"(?:id\.resp_p|id\.orig_p|dst_port|src_port|port)"\s*\]'
    r"\s*==\s*(\d+)"
)
_DNS_HOST_PIN_RE = re.compile(
    r'body\[\s*"id\.orig_h"\s*\]|attributes\[\s*"host\.name"\s*\]|'
    r'resource\.attributes\[\s*"host\.name"\s*\]'
)


def _starts_with_editor(expr: str) -> bool:
  """Returns True if expr starts with a known lowercase OTTL Editor call."""
  match = re.search(r"^([a-z_][a-z0-9_]*)\s*\(", expr.strip())
  return bool(match and match.group(1) in KNOWN_EDITORS)


def validate_paths(target_path: pathlib.Path) -> pathlib.Path:
  """Verifies target_path exists and suggests close matches on typo."""
  resolved = target_path.expanduser()
  if resolved.exists():
    if not resolved.is_file():
      raise ValueError(f"Path '{resolved}' exists but is not a regular file.")
    return resolved

  parent = resolved.parent if resolved.parent.exists() else pathlib.Path.cwd()
  candidates = [p.name for p in parent.iterdir()]
  close = difflib.get_close_matches(resolved.name, candidates, n=3, cutoff=0.5)
  hint = f" Did you mean: {', '.join(close)}?" if close else ""
  raise FileNotFoundError(f"OTTL input file not found at '{resolved}'.{hint}")


def strip_strings_and_collect_literals(
    expr: str,
) -> tuple[str, list[tuple[int, str]], list[str], list[str]]:
  """Replaces double-quoted literals with placeholders and validates escapes."""
  errors: list[str] = []
  warnings: list[str] = []
  literals: list[tuple[int, str]] = []
  out_chars: list[str] = []

  in_double = False
  i = 0
  n = len(expr)
  current_lit: list[str] = []
  lit_start = 0

  while i < n:
    ch = expr[i]
    if not in_double:
      if ch == '"':
        in_double = True
        lit_start = i
        current_lit = []
        out_chars.append(f"__STR_{len(literals)}__")
      elif ch == "'":
        errors.append(
            f"Single quote found at position {i}. OTTL requires double quotes"
            ' ("...") for all string literals and map keys.'
        )
        out_chars.append(ch)
      else:
        out_chars.append(ch)
      i += 1
    else:
      if ch == "\\":
        if i + 1 >= n:
          errors.append(
              "Trailing backslash at end of string starting at position"
              f" {lit_start}."
          )
          i += 1
        else:
          next_ch = expr[i + 1]
          if next_ch not in VALID_STRING_ESCAPES:
            warnings.append(
                f"Unescaped backslash sequence '\\{next_ch}' inside string"
                f" literal at position {i}. In OTTL strings, regex escapes must"
                f" be double-escaped as '\\\\{next_ch}'."
            )
          current_lit.append(ch)
          current_lit.append(next_ch)
          i += 2
      elif ch == '"':
        in_double = False
        literals.append((lit_start, "".join(current_lit)))
        i += 1
      else:
        current_lit.append(ch)
        i += 1

  if in_double:
    errors.append(f"Unclosed double quote starting at position {lit_start}.")

  return "".join(out_chars), literals, errors, warnings


def check_balanced_delimiters(stripped: str) -> list[str]:
  """Checks balanced (), [], and {} outside string literals."""
  errors: list[str] = []
  stack: list[tuple[str, int]] = []
  pairs = {")": "(", "]": "[", "}": "{"}
  for idx, ch in enumerate(stripped):
    if ch in "([{":
      stack.append((ch, idx))
    elif ch in ")]}":
      if not stack:
        errors.append(f"Unmatched closing '{ch}' at position {idx}.")
      else:
        top_ch, top_idx = stack.pop()
        if pairs[ch] != top_ch:
          errors.append(
              f"Mismatched delimiter '{top_ch}' (at {top_idx}) closed by '{ch}'"
              f" (at {idx})."
          )
  for top_ch, top_idx in stack:
    errors.append(
        f"Unclosed delimiter '{top_ch}' opened at position {top_idx}."
    )
  return errors


def check_forbidden_operators_and_tokens(stripped: str) -> list[str]:
  """Checks for C-style operators (&&, ||, !), single '=', and null/None."""
  errors: list[str] = []
  if "&&" in stripped:
    errors.append("Invalid operator '&&'. Use lowercase 'and' in OTTL.")
  if "||" in stripped:
    errors.append("Invalid operator '||'. Use lowercase 'or' in OTTL.")
  if re.search(r"!(?!=)", stripped):
    errors.append("Invalid operator '!'. Use lowercase 'not' or '!=' in OTTL.")
  if re.search(r"(?<![=!<>])=(?!=)", stripped):
    errors.append(
        "Invalid single '=' operator. Use '==' for equality comparisons or"
        " 'set(target, value)' for assignment."
    )
  for bad_null in ("null", "NULL", "None", "NIL"):
    if re.search(rf"\b{bad_null}\b", stripped):
      errors.append(
          f"Invalid null literal '{bad_null}'. Use lowercase 'nil' in OTTL."
      )
  bad_keywords = ("True", "TRUE", "False", "FALSE", "AND", "OR", "NOT", "WHERE")
  for bad_bool in bad_keywords:
    if re.search(rf"\b{bad_bool}\b", stripped):
      errors.append(
          f"Invalid uppercase keyword '{bad_bool}'. OTTL keywords ('and', 'or',"
          " 'not', 'where', 'true', 'false', 'nil') must be lowercase."
      )
  return errors


def _extract_nth_top_level_arg(
    stripped: str, open_paren_idx: int, arg_index: int
) -> str | None:
  """Extracts the 1-based Nth top-level argument from a call starting at '('.

  Args:
    stripped: OTTL expression with string literals replaced by placeholders.
    open_paren_idx: Index of the opening '(' of the function call.
    arg_index: 1-based positional argument index to extract.

  Returns:
    Trimmed argument text if present, or None if the call has fewer arguments.
  """
  depth = 0
  cur_arg = 1
  arg_start = open_paren_idx + 1
  for idx in range(open_paren_idx + 1, len(stripped)):
    ch = stripped[idx]
    if ch in "([{":
      depth += 1
    elif ch in ")]}":
      if depth == 0:
        if cur_arg == arg_index:
          return stripped[arg_start:idx].strip()
        return None
      depth -= 1
    elif ch == "," and depth == 0:
      if cur_arg == arg_index:
        return stripped[arg_start:idx].strip()
      cur_arg += 1
      arg_start = idx + 1
  return None


def validate_regex_literals(
    stripped: str, literals: list[tuple[int, str]]
) -> list[str]:
  """Compiles regex patterns passed to OTTL regex functions."""
  errors: list[str] = []
  for match in _REGEX_FN_CALL_RE.finditer(stripped):
    fn_name = match.group(1)
    target_idx = _REGEX_FN_ARG_INDEX[fn_name]
    regex_arg = _extract_nth_top_level_arg(
        stripped, match.end() - 1, target_idx
    )
    if not regex_arg:
      continue
    lit_match = _STR_PLACEHOLDER_RE.match(regex_arg)
    if not lit_match:
      continue
    lit_idx = int(lit_match.group(1))
    if 0 <= lit_idx < len(literals):
      raw_lit = literals[lit_idx][1]
      unescaped = re.sub(
          r"\\(.)",
          lambda m: {
              '"': '"',
              "\\": "\\",
              "n": "\n",
              "r": "\r",
              "t": "\t",
          }.get(m.group(1), "\\" + m.group(1)),
          raw_lit,
      )
      try:
        re.compile(unescaped)
      except re.error as exc:
        errors.append(
            f'Invalid regular expression in {fn_name}(..., "{raw_lit}"): {exc}'
        )
  return errors


def validate_functions_and_paths(
    stripped: str, mode: str, context: str
) -> tuple[list[str], list[str]]:
  """Validates function names (Editors vs Converters) and context paths."""
  errors: list[str] = []
  warnings: list[str] = []

  fn_matches = list(re.finditer(r"\b([A-Za-z_][A-Za-z0-9_]*)\s*\(", stripped))
  for idx, match in enumerate(fn_matches):
    fn_name = match.group(1)
    if fn_name in RESERVED_KEYWORDS:
      continue
    if fn_name in KNOWN_EDITORS:
      if mode == "condition":
        errors.append(
            f"Editor '{fn_name}()' cannot be used inside a filter condition."
            " Filter conditions must be pure boolean expressions (use"
            " Converters like IsMatch instead)."
        )
      elif idx > 0 and match.start() > 0:
        errors.append(
            f"Editor '{fn_name}()' can only be called as the top-level"
            " statement, not nested inside another expression."
        )
    elif fn_name in KNOWN_CONVERTERS:
      if (
          mode == "statement"
          and idx == 0
          and match.start() == len(stripped) - len(stripped.lstrip())
      ):
        errors.append(
            f"Converter '{fn_name}()' cannot be used as a standalone transform"
            " statement. Wrap it in an Editor such as 'set(target,"
            f" {fn_name}(...))' or use '--mode condition' for filters."
        )
    else:
      lower_map = {k.lower(): k for k in KNOWN_EDITORS | KNOWN_CONVERTERS}
      suggestion = lower_map.get(fn_name.lower())
      if suggestion:
        errors.append(
            f"Unknown function '{fn_name}()'. Did you mean '{suggestion}()'?"
            " (Editors are lowercase, Converters are PascalCase)."
        )
      else:
        errors.append(f"Unknown OTTL function '{fn_name}()'.")

  clean_stripped = stripped.strip()
  if mode == "statement":
    top_fn_match = re.search(r"^([a-z_][a-z0-9_]*)\s*\(", clean_stripped)
    if not top_fn_match:
      errors.append(
          "Transform statement must begin with a lowercase Editor function call"
          " (e.g., 'set(...)', 'replace_pattern(...)', 'delete_key(...)')."
      )
  elif mode == "condition":
    if re.search(r"\bwhere\b", clean_stripped):
      errors.append(
          "Filter conditions cannot contain a 'where' clause. Write the boolean"
          " condition directly."
      )

  valid_roots = CONTEXT_PATHS.get(context, CONTEXT_PATHS["log"])
  no_strings = re.sub(r"__STR_\d+__", '""', clean_stripped)
  for token_match in re.finditer(
      r"(?<![.\w])([A-Za-z_][A-Za-z0-9_]*)(?:\s*(\(|\.|\[))?", no_strings
  ):
    ident = token_match.group(1)
    next_sym = token_match.group(2)
    if (
        ident in RESERVED_KEYWORDS
        or ident in SEVERITY_ENUMS
        or ident.startswith("0x")
    ):
      continue
    if next_sym == "(":
      continue
    if ident not in valid_roots:
      errors.append(
          f"Unknown context path root '{ident}' for context '{context}'. Valid"
          f" roots for '{context}' are: {', '.join(sorted(valid_roots))}."
      )

  return errors, warnings


def check_detection_and_pipeline_safety(
    expr: str,
    stripped: str,
    literals: list[tuple[int, str]],
    mode: str,
    body_state: str = "any",
) -> tuple[list[str], list[str]]:
  """Checks detection blind spots, body state mismatches, and fail-open keys."""
  errors: list[str] = []
  warnings: list[str] = []

  uses_body_map = bool(re.search(r"\bbody\s*\[", stripped))
  uses_body_as_raw_scalar = bool(_BODY_SCALAR_FN_RE.search(stripped))
  if body_state == "string" and uses_body_map:
    errors.append(
        "Pipeline type mismatch: expression indexes 'body[...]' as a MAP, but"
        " 'body' is a STRING at this point in the pipeline (before 'parse_json'"
        " or after 'google_secops_standardization'). With 'error_mode: ignore',"
        " this fails open and drops nothing."
    )
  if body_state == "map" and uses_body_as_raw_scalar:
    errors.append(
        "Pipeline type mismatch: expression passes 'body' directly to a string"
        " function (e.g., 'IsMatch(body, ...)'), but 'body' is a parsed MAP"
        " (after 'parse_json' and before 'google_secops_standardization'). With"
        " 'error_mode: ignore', this fails open. Match on parsed map fields"
        " such as 'body[\"id.resp_h\"]' instead."
    )

  zeek_flat_keys = ("id.orig_h", "id.orig_p", "id.resp_h", "id.resp_p")
  for lit_idx, (_, lit_val) in enumerate(literals):
    if (
        "." in lit_val
        and lit_val not in zeek_flat_keys
        and re.search(rf"\bbody\s*\[\s*__STR_{lit_idx}__\s*\]", stripped)
    ):
      nested_syntax = "".join(f'["{part}"]' for part in lit_val.split("."))
      warnings.append(
          f"POTENTIAL SILENT FAIL-OPEN: 'body[\"{lit_val}\"]' contains dot"
          " notation inside a single map key string. Parsed JSON objects are"
          f" nested maps; use nested brackets 'body{nested_syntax}' if"
          " traversing nested JSON objects."
      )

  if mode != "condition":
    if uses_body_map and not re.search(
        r"\bIsMap\s*\(\s*body\s*\).*?\bbody\s*\[", stripped
    ):
      idx_pos = stripped.find("body[")
      guard_match = re.search(r"\bwhere\b.*\bIsMap\s*\(\s*body\s*\)", stripped)
      if not guard_match:
        warnings.append(
            "BATCH-DROP HAZARD UNDER error_mode: propagate: Statement indexes"
            " 'body[...]' without an 'IsMap(body)' guard in 'where'. On"
            " heterogeneous or journald pipelines, a single non-Map 'Str' body"
            " raises 'log bodies of type Str cannot be indexed' and drops the"
            " entire batch unless guarded left-to-right with 'where"
            " IsMap(body) and ...' (and 'IsString(body[\"MESSAGE\"])' for"
            f" replace_pattern at position {idx_pos})."
        )
    if re.search(r"^\s*replace_pattern\s*\(", stripped):
      joined_lits = " ".join(lit_val.lower() for _, lit_val in literals)
      if (
          "authorization" in joined_lits
          and "bearer" in joined_lits
          and "cookie" not in joined_lits
      ):
        warnings.append(
            "NARROW CREDENTIAL REDACTION SCOPE: Regex matches 'Authorization:"
            " Bearer ...' only. Mobile/API clients frequently send raw opaque"
            " tokens in 'Authorization' without a 'Bearer ' prefix, and web UIs"
            " send session JWTs in 'Cookie' / 'Set-Cookie' / 'X-Api-Key'."
        )
    return errors, warnings

  for port_match in _PORT_COMPARISON_RE.finditer(expr):
    port_num = int(port_match.group(1))
    if port_num in NEVER_DROP_PORTS:
      warnings.append(
          f"DETECTION BLIND SPOT: Condition matches port {port_num}"
          f" ({NEVER_DROP_PORTS[port_num]}). Never drop port {port_num} in"
          " SecOps collector filters."
      )
    elif port_num in TYPO_PORT_WARNINGS:
      warnings.append(
          f"SUSPICIOUS PORT {port_num}: {TYPO_PORT_WARNINGS[port_num]}"
      )

  if re.search(r'body\[\s*"query"\s*\]', expr) and not re.search(
      r'ConvertCase\s*\(\s*body\[\s*"query"\s*\]\s*,\s*"lower"\s*\)', expr
  ):
    warnings.append(
        "DNS 0x20 CASE SENSITIVITY: 'body[\"query\"]' is compared without"
        ' \'ConvertCase(body["query"], "lower")\'.'
    )

  if re.search(r'body\[\s*"query"\s*\]', expr) and not _DNS_HOST_PIN_RE.search(
      expr
  ):
    warnings.append(
        "UNPINNED FILTER: DNS query filter does not pin source host/IP"
        " ('body[\"id.orig_h\"]' or 'resource.attributes[\"host.name\"]')."
    )

  return errors, warnings


def validate_ottl_expression(
    expr: str,
    mode: str = "condition",
    context: str = "log",
    body_state: str = "any",
) -> dict[str, Any]:
  """Validates a single OTTL expression and returns a structured result dict."""
  expr_trimmed = expr.strip()
  if not expr_trimmed:
    return {
        "expression": expr,
        "mode": mode,
        "context": context,
        "body_state": body_state,
        "valid": False,
        "errors": ["Empty OTTL expression."],
        "warnings": [],
    }

  stripped, literals, str_errors, str_warnings = (
      strip_strings_and_collect_literals(expr_trimmed)
  )
  delim_errors = check_balanced_delimiters(stripped)
  op_errors = check_forbidden_operators_and_tokens(stripped)
  fn_errors, fn_warnings = validate_functions_and_paths(stripped, mode, context)
  regex_errors = validate_regex_literals(stripped, literals)
  safety_errors, safety_warnings = check_detection_and_pipeline_safety(
      expr_trimmed, stripped, literals, mode, body_state=body_state
  )

  all_errors = (
      str_errors
      + delim_errors
      + op_errors
      + fn_errors
      + regex_errors
      + safety_errors
  )
  all_warnings = str_warnings + fn_warnings + safety_warnings

  return {
      "expression": expr_trimmed,
      "mode": mode,
      "context": context,
      "body_state": body_state,
      "valid": not all_errors,
      "errors": all_errors,
      "warnings": all_warnings,
  }


def _extract_expressions_from_text(raw_text: str) -> list[str]:
  """Extracts OTTL expressions from text, joining wrapped lines."""
  lines: list[str] = []
  for raw_ln in raw_text.splitlines():
    ln = raw_ln.strip()
    if not ln or ln.startswith("#") or ln.startswith("```"):
      continue
    lines.append(ln)

  if not lines:
    return []

  expressions: list[str] = []
  current_parts: list[str] = []

  for ln in lines:
    current_parts.append(ln)
    joined = " ".join(current_parts)
    stripped, _, str_errs, _ = strip_strings_and_collect_literals(joined)
    if str_errs:
      continue
    open_balance = sum(
        1 if ch in "([{" else (-1 if ch in ")]}" else 0) for ch in stripped
    )
    ends_with_continuation = bool(
        re.search(r"(?:\b(?:and|or|not|where)|[,=<>!+\-*/])$", stripped.strip())
    )
    if open_balance <= 0 and not ends_with_continuation:
      expressions.append(joined)
      current_parts = []

  if current_parts:
    expressions.append(" ".join(current_parts))

  return expressions


def extract_yaml_ottl_items(raw_text: str) -> list[tuple[str, str, str]]:
  """Extracts (expression, mode, context) items from OTel Collector YAML."""
  items: list[tuple[str, str, str]] = []
  section_mode: str | None = None
  section_indent = -1
  current_context = "log"

  for raw_ln in raw_text.splitlines():
    stripped = raw_ln.strip()
    if not stripped or stripped.startswith("#"):
      continue
    indent = len(raw_ln) - len(raw_ln.lstrip(" "))

    ctx_match = re.fullmatch(r"(?:-\s*)?context:\s*([A-Za-z_]+)\s*", stripped)
    if ctx_match:
      current_context = ctx_match.group(1)
      continue

    if (
        section_mode
        and not stripped.startswith("-")
        and indent <= section_indent
    ):
      section_mode = None

    if stripped in ("log_record:", "conditions:"):
      section_mode = "condition"
      section_indent = indent
      continue
    if stripped == "statements:":
      section_mode = "statement"
      section_indent = indent
      continue

    if section_mode and stripped.startswith("- "):
      val = stripped[2:].strip()
      if len(val) >= 2 and val.startswith("'") and val.endswith("'"):
        val = val[1:-1].replace("''", "'")
      items.append((val, section_mode, current_context))

  return items


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
  """Parses command-line arguments.

  Args:
    argv: Optional sequence of CLI argument strings; defaults to sys.argv[1:].

  Returns:
    Parsed argparse.Namespace instance.
  """
  parser = argparse.ArgumentParser(description=__doc__)
  parser.add_argument(
      "expressions",
      nargs="*",
      help="One or more OTTL expressions (or a file path) to validate.",
  )
  parser.add_argument(
      "--input",
      required=False,
      help="Optional path to an OTTL or Collector YAML file to validate.",
  )
  parser.add_argument(
      "--mode",
      choices=["condition", "statement"],
      default="condition",
      help=(
          "'condition' for filter boolean expressions or 'statement' for"
          " transform Editor statements."
      ),
  )
  parser.add_argument(
      "--context",
      choices=sorted(CONTEXT_PATHS.keys()),
      default="log",
      help="OTTL context ('log', 'resource', 'datapoint', 'metric', 'span').",
  )
  parser.add_argument(
      "--body-state",
      choices=["any", "map", "string"],
      default="any",
      help="Expected type of 'body' ('map', 'string', or 'any').",
  )
  parser.add_argument(
      "--json",
      action="store_true",
      help="Output validation results as JSON.",
  )
  return parser.parse_args(argv)


def _load_work_items_from_path(
    target_path: pathlib.Path, args: argparse.Namespace
) -> list[tuple[str, str, str]]:
  """Loads OTTL (expression, mode, context) tuples from a file path."""
  content = target_path.read_text(encoding="utf-8")
  if target_path.suffix.lower() in (".yaml", ".yml"):
    return extract_yaml_ottl_items(content)
  extracted = _extract_expressions_from_text(content)
  has_editor = any(_starts_with_editor(e) for e in extracted)
  items: list[tuple[str, str, str]] = []
  for expr in extracted:
    eff_mode = args.mode
    if (
        args.mode == "statement"
        and len(extracted) > 1
        and has_editor
        and not _starts_with_editor(expr)
    ):
      eff_mode = "condition"
    items.append((expr, eff_mode, args.context))
  return items


def _collect_work_items(
    args: argparse.Namespace,
) -> list[tuple[str, str, str]]:
  """Resolves CLI inputs into (expression, mode, context) tuples."""
  work_items: list[tuple[str, str, str]] = []

  if args.input:
    work_items.extend(
        _load_work_items_from_path(
            validate_paths(pathlib.Path(args.input)), args
        )
    )

  for item in args.expressions:
    is_file = False
    if len(args.expressions) == 1 and not args.input and len(item) < 240:
      candidate_path = pathlib.Path(item)
      try:
        is_file = candidate_path.exists() and candidate_path.is_file()
      except OSError:
        is_file = False
    if is_file:
      work_items.extend(_load_work_items_from_path(pathlib.Path(item), args))
    else:
      work_items.append((item, args.mode, args.context))

  return work_items


def main(argv: Sequence[str] | None = None) -> int:
  """Entrypoint for validate_ottl CLI.

  Args:
    argv: Optional sequence of CLI argument strings; defaults to sys.argv[1:].

  Returns:
    Process exit code (0 if valid, 1 on validation errors, 2 on usage errors).
  """
  args = parse_args(argv)
  try:
    work_items = _collect_work_items(args)
  except (FileNotFoundError, ValueError, OSError) as exc:
    print(f"ERROR: {exc}", file=sys.stderr)
    return 2
  if not work_items:
    print(
        "ERROR: Provide at least one OTTL expression or --input file.",
        file=sys.stderr,
    )
    return 2

  results = [
      validate_ottl_expression(
          expr,
          mode=eff_mode,
          context=ctx,
          body_state=args.body_state,
      )
      for expr, eff_mode, ctx in work_items
  ]
  all_valid = all(bool(r["valid"]) for r in results)

  if args.json:
    print(json.dumps({"valid": all_valid, "results": results}, indent=2))
  else:
    for res in results:
      status = "VALID" if res["valid"] else "INVALID"
      print(
          f"[{status}] ({res['mode']}, context={res['context']},"
          f" body_state={res['body_state']}): {res['expression']}"
      )
      for err in res["errors"]:
        print(f"  ERROR: {err}")
      for warn in res["warnings"]:
        print(f"  WARNING: {warn}")

  return 0 if all_valid else 1


if __name__ == "__main__":
  raise SystemExit(main())
