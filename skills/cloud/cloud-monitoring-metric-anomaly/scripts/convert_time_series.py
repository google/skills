#!/usr/bin/env python3
r"""Converts a Cloud Monitoring response into the detector's input files.

Reads one or more saved responses of a time series query, such as the pages of
a ListTimeSeries response or a PromQL QueryRange response, and writes each time
series to its own JSON file in the format that detect_anomalies.py reads:

  [{"timestamp": "<ISO 8601>", "value": <number>}, ...]

A JSON summary of the written files (without the points) is printed to stdout.
The points keep the order of the response. detect_anomalies.py sorts them,
drops invalid and duplicate points, and checks that there are enough, so this
script does not.

Usage:
  python3 convert_time_series.py --input response.json --output_dir series/
  python3 convert_time_series.py --input page1.json page2.json \
      --output_dir series/

Each input file can hold the raw API response or the result of the MCP tool
call (with "structuredContent" or a JSON "content" text block). The format of
each response is detected from its fields. Another response format can be added
by writing an extractor that returns a Page and registering it in _EXTRACTORS;
paging, checks, and file output are shared.

Uses only the Python standard library.
"""

import argparse
from collections.abc import Callable, Mapping, Sequence
import dataclasses
import datetime
import json
import math
import os
import sys
from typing import Any

# Error for distribution points, with the aligners that turn each distribution
# into a number (see the ALIGN_PERCENTILE_* rows of the aligner table in the
# cloud-monitoring-list-time-series-request skill).
_DISTRIBUTION_ERROR = (
    "the detector cannot analyze distribution values directly. Fetch the data"
    " again with a percentile aligner, for example perSeriesAligner"
    " ALIGN_PERCENTILE_99 (or ALIGN_PERCENTILE_95 or ALIGN_PERCENTILE_50)"
)

# Other ListTimeSeries value types that are not numbers.
_NON_NUMERIC_VALUE_KEYS = ("boolValue", "stringValue")


class ConversionError(ValueError):
  """Raised when a response cannot be converted."""


@dataclasses.dataclass
class Series:
  """One time series from a response, with its identity and points.

  Attributes:
    labels: Identity of the series, for example the metric and resource type and
      labels. Series with equal labels from different pages are merged.
    points: Detector input points, {"timestamp": ..., "value": ...}. A point
      whose timestamp or value cannot be read has None there, so that
      detect_anomalies.py drops it and reports it in its warnings.
  """

  labels: dict[str, Any]
  points: list[dict[str, Any]]


@dataclasses.dataclass
class Page:
  """Series extracted from one response page."""

  series: list[Series]
  next_page_token: str = ""
  warnings: list[str] = dataclasses.field(default_factory=list)


def unwrap_response(payload: Any) -> Any:
  """Returns the API response inside an MCP tool result, if it is wrapped.

  Args:
    payload: Decoded JSON of a saved response. It can be the raw API response or
      an MCP CallToolResult with "structuredContent" or "content".

  Returns:
    The API response.

  Raises:
    ConversionError: If the payload is an MCP error result or its text is not
      JSON.
  """
  if not isinstance(payload, dict):
    return payload
  if "content" in payload or "structuredContent" in payload:
    if payload.get("isError"):
      raise ConversionError(
          "The tool call returned an error: " + _content_text(payload)
      )
    structured = payload.get("structuredContent")
    if isinstance(structured, dict):
      return structured
    text = _content_text(payload)
    try:
      return json.loads(text)
    except json.JSONDecodeError:
      raise ConversionError(
          f"The tool result text is not JSON: {text[:200]!r}"
      ) from None
  return payload


def _content_text(result: dict[str, Any]) -> str:
  content = result.get("content")
  if not isinstance(content, list):
    return ""
  return "".join(
      block.get("text", "")
      for block in content
      if isinstance(block, dict) and block.get("type") == "text"
  )


def _point_value(value: Any) -> float | None:
  """Returns the number in a ListTimeSeries TypedValue.

  Args:
    value: The "value" object of a point.

  Returns:
    The value as a float, or None if it is missing, malformed, or not finite.

  Raises:
    ConversionError: For a value type that is not a number.
  """
  if not isinstance(value, dict):
    return None
  if "distributionValue" in value:
    raise ConversionError(_DISTRIBUTION_ERROR)
  for key in _NON_NUMERIC_VALUE_KEYS:
    if key in value:
      raise ConversionError(
          f"the detector cannot analyze {key} points; it needs doubleValue"
          " or int64Value points"
      )
  try:
    if "doubleValue" in value:
      # The JSON encoding of NaN and infinity is a string such as "NaN".
      number = float(value["doubleValue"])
    elif "int64Value" in value:
      # The JSON encoding of int64 is a decimal string.
      number = float(int(value["int64Value"]))
    else:
      return None
  except (TypeError, ValueError):
    return None
  return number if math.isfinite(number) else None


def _series_labels(time_series: dict[str, Any]) -> dict[str, Any]:
  """Returns the identity of a ListTimeSeries series: its type and labels."""
  metric = time_series.get("metric") or {}
  resource = time_series.get("resource") or {}
  labels = {
      "metric_type": metric.get("type", ""),
      "metric_labels": metric.get("labels") or {},
      "resource_type": resource.get("type", ""),
      "resource_labels": resource.get("labels") or {},
  }
  for key, name in (
      ("metricKind", "metric_kind"),
      ("valueType", "value_type"),
      ("unit", "unit"),
  ):
    if time_series.get(key):
      labels[name] = time_series[key]
  return labels


def extract_list_time_series(response: Any) -> Page:
  """Extracts the series of one ListTimeSeriesResponse page.

  Each point's timestamp is its interval.endTime, and its value is the
  doubleValue or int64Value.

  Args:
    response: Decoded JSON of a google.monitoring.v3.ListTimeSeriesResponse.

  Returns:
    The extracted page.

  Raises:
    ConversionError: If the response is an error, is malformed, or has values
      that are not numbers.
  """
  if not isinstance(response, dict):
    raise ConversionError(
        "Expected a ListTimeSeries response (a JSON object with"
        f' "timeSeries"), got {type(response).__name__}.'
    )
  error = response.get("error")
  if error:
    # A REST API error, such as
    # {"error": {"code": 403, "message": "...", "status": "PERMISSION_DENIED"}}.
    if isinstance(error, dict):
      details = " ".join(
          str(error[key]) for key in ("code", "status") if error.get(key)
      )
      message = error.get("message", "")
    else:
      details, message = "", error
    raise ConversionError(
        "The request returned an error"
        + (f" ({details})" if details else "")
        + (f": {message}" if message else ".")
    )
  time_series_list = response.get("timeSeries") or []
  if not isinstance(time_series_list, list):
    raise ConversionError('"timeSeries" must be a list.')
  warnings = []
  for error in response.get("executionErrors") or []:
    message = error.get("message", error) if isinstance(error, dict) else error
    warnings.append(f"The response reports a partial error: {message}")
  unreachable = response.get("unreachable") or []
  if unreachable:
    warnings.append(
        "The data may be incomplete; these regions were unreachable: "
        + ", ".join(str(region) for region in unreachable)
    )

  series = []
  for index, time_series in enumerate(time_series_list):
    if not isinstance(time_series, dict):
      raise ConversionError(f"timeSeries[{index}] is not an object.")
    labels = _series_labels(time_series)
    if "unit" not in labels and response.get("unit"):
      labels["unit"] = response["unit"]
    points = []
    for point in time_series.get("points") or []:
      if not isinstance(point, dict):
        point = {}
      interval = point.get("interval")
      try:
        value = _point_value(point.get("value"))
      except ConversionError as e:
        raise ConversionError(
            f"Series {describe(labels)} has unsupported values: {e}."
        ) from None
      points.append({
          "timestamp": (
              interval.get("endTime") if isinstance(interval, dict) else None
          ),
          "value": value,
      })
    series.append(Series(labels=labels, points=points))
  return Page(
      series=series,
      next_page_token=response.get("nextPageToken") or "",
      warnings=warnings,
  )


def _sample_point(sample: Any) -> dict[str, Any]:
  """Returns the detector input point of a Prometheus [unix_seconds, "value"].

  A timestamp or value that cannot be read, or a value that is not finite
  (Prometheus encodes values as strings, such as "1.5" or "NaN"), becomes None.

  Args:
    sample: One entry of a series' "values".
  """
  timestamp = value = None
  if isinstance(sample, list) and len(sample) == 2:
    try:
      timestamp = datetime.datetime.fromtimestamp(
          float(sample[0]), datetime.timezone.utc
      ).isoformat()
    except (TypeError, ValueError, OverflowError, OSError):
      pass
    try:
      number = float(sample[1])
      value = number if math.isfinite(number) else None
    except (TypeError, ValueError):
      pass
  return {"timestamp": timestamp, "value": value}


def extract_query_range(response: Any) -> Page:
  """Extracts the series of a PromQL QueryRange response.

  The response has the format of the Prometheus HTTP API: each series in
  data.result has "metric" labels and "values" as [unix_seconds, "value"]
  pairs.

  Args:
    response: Decoded JSON of a QueryRange response.

  Returns:
    The extracted page.

  Raises:
    ConversionError: If the response is an error, is malformed, or is not a
      range query result.
  """
  if response.get("status") == "error":
    raise ConversionError(
        f"The query returned an error ({response.get('errorType', '')}):"
        f" {response.get('error', '')}"
    )
  data = response.get("data")
  if not isinstance(data, dict):
    raise ConversionError(
        'Expected a QueryRange response with a "data" object.'
    )
  result_type = data.get("resultType")
  if result_type != "matrix":
    raise ConversionError(
        'Expected a range query result (resultType "matrix"), got'
        f" {result_type!r}. Fetch the data with the query_range tool, with"
        " start, end, and step."
    )
  results = data.get("result") or []
  if not isinstance(results, list):
    raise ConversionError('"data.result" must be a list.')
  warnings = [
      f"The response reports a warning: {warning}"
      for warning in response.get("warnings") or []
  ]

  series = []
  for index, result in enumerate(results):
    if not isinstance(result, dict):
      raise ConversionError(f"data.result[{index}] is not an object.")
    metric = dict(result.get("metric") or {})
    labels = {
        "metric_name": metric.pop("__name__", ""),
        "metric_labels": metric,
    }
    points = [_sample_point(sample) for sample in result.get("values") or []]
    series.append(Series(labels=labels, points=points))
  return Page(series=series, warnings=warnings)


def detect_format(response: Any) -> str:
  """Returns the format of a response, a key of _EXTRACTORS."""
  if (
      isinstance(response, dict)
      and "timeSeries" not in response
      and ("status" in response or "data" in response)
  ):
    return "query_range"
  return "list_time_series"


# Extractors by response format. Each turns one decoded response page into a
# Page.
_EXTRACTORS: dict[str, Callable[[Any], Page]] = {
    "list_time_series": extract_list_time_series,
    "query_range": extract_query_range,
}


def describe(labels: Mapping[str, Any]) -> str:
  """Returns a short readable name for a series."""
  parts = [labels.get("metric_type") or labels.get("metric_name") or "series"]
  label_items = {
      **labels.get("resource_labels", {}),
      **labels.get("metric_labels", {}),
  }
  if label_items:
    parts.append(
        "{"
        + ", ".join(f"{k}={v}" for k, v in sorted(label_items.items()))
        + "}"
    )
  return " ".join(parts)


def merge_pages(pages: Sequence[Page]) -> tuple[list[Series], list[str]]:
  """Merges the series of all pages and checks that no page is missing.

  Args:
    pages: The pages of one response, in any order.

  Returns:
    A tuple of (series, warnings). Series with the same labels are merged.

  Raises:
    ConversionError: If no page is given, or every page has a next page
      token, so the last page is missing.
  """
  if not pages:
    raise ConversionError("Pass at least one response page with --input.")
  tokens = [page.next_page_token for page in pages if page.next_page_token]
  if len(tokens) >= len(pages):
    raise ConversionError(
        "The response is incomplete: the last given page has"
        f" nextPageToken {tokens[-1]!r}. Call the tool again with this"
        " pageToken (and the same other arguments), save each page, and pass"
        " all pages with --input."
    )

  warnings = []
  merged: dict[str, Series] = {}
  for page in pages:
    warnings.extend(page.warnings)
    for series in page.series:
      key = json.dumps(series.labels, sort_keys=True)
      if key not in merged:
        merged[key] = Series(labels=series.labels, points=[])
      merged[key].points.extend(series.points)
  return list(merged.values()), warnings


def convert(
    payloads: Sequence[Any],
    output_dir: str,
) -> dict[str, Any]:
  """Converts response pages and writes one detector input file per series.

  Args:
    payloads: Decoded JSON of each input file, one per page.
    output_dir: Directory for the output files. It is created if needed.

  Returns:
    A summary with the written "series" (file, labels, and point count) and
    "warnings".

  Raises:
    ConversionError: If the response is an error or has no points.
  """
  responses = [unwrap_response(payload) for payload in payloads]
  pages = [
      _EXTRACTORS[detect_format(response)](response) for response in responses
  ]
  series_list, warnings = merge_pages(pages)
  if not series_list:
    raise ConversionError(
        "The response contains no time series. If the request differs from"
        " what the user asked for (for example, a typo in the project or"
        " metric name, or a different time range), correct it and fetch again"
        " once. Otherwise, tell the user that the request returned no data."
    )
  if not any(series.points for series in series_list):
    raise ConversionError(
        "The response has no points. Fetch the data with view FULL (not"
        " HEADERS), and check that the interval covers a time when the"
        " metric had data."
    )

  written = []
  os.makedirs(output_dir, exist_ok=True)
  for series in series_list:
    if not series.points:
      continue
    path = os.path.join(output_dir, f"series_{len(written) + 1:03d}.json")
    with open(path, "w", encoding="utf-8") as f:
      json.dump(series.points, f, indent=1)
    written.append({
        "file": path,
        **series.labels,
        "points": len(series.points),
    })
  return {"series": written, "warnings": warnings}


def main() -> None:
  parser = argparse.ArgumentParser(
      description=(
          "Convert a Cloud Monitoring time series response into one"
          " detect_anomalies.py input file per series."
      )
  )
  parser.add_argument(
      "--input",
      nargs="+",
      required=True,
      help="Saved response files, one per page.",
  )
  parser.add_argument(
      "--output_dir",
      required=True,
      help="Directory for the series_NNN.json output files.",
  )
  args = parser.parse_args()

  payloads = []
  for path in args.input:
    try:
      with open(path, "r", encoding="utf-8") as f:
        payloads.append(json.load(f))
    except (OSError, json.JSONDecodeError) as e:
      print(f"Error reading {path}: {e}", file=sys.stderr)
      sys.exit(1)
  try:
    summary = convert(payloads, args.output_dir)
  except (ConversionError, OSError) as e:
    print(f"Error: {e}", file=sys.stderr)
    sys.exit(1)
  print(json.dumps(summary, indent=2))


if __name__ == "__main__":
  main()
