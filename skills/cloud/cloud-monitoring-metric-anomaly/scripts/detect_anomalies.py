#!/usr/bin/env python3
r"""Detects anomalies in a metric time series with the TimesFM 2.5 model.

The series is split by time into an investigation window (by default the last
24 hours) and a history window (the data before it). The history is given to
TimesFM as context, and the model forecasts the investigation window as
quantiles, which are widened into an expected corridor at the chosen
confidence level. Runs of at least k consecutive points above (or below) the
corridor are reported as anomalies. History points are never flagged.

The points are put on a regular time grid, so each point is compared with the
forecast for its own time. Missing points in the history are filled, because
the model needs a value for every step. Missing points in the investigation
window are reported in the warnings and not checked. With --missing_as_zero,
for DELTA count metrics, missing points are 0 instead, from --start_time to
--end_time when they are given.

Usage:
  python3 detect_anomalies.py --data series.json
  python3 detect_anomalies.py --data series.json --investigation_hours HOURS
  python3 detect_anomalies.py --data series.json --investigation_start TIME
  python3 detect_anomalies.py --data counts.json --missing_as_zero \
      --interval_seconds SECONDS --start_time TIME --end_time TIME

Input: a JSON list of {"timestamp": "<ISO 8601>", "value": <number>} objects.
Output: a JSON object with "anomalies" and "metadata", printed to stdout.
"""

import argparse
import bisect
from collections.abc import Sequence
import dataclasses
import datetime
import functools
import json
import math
import statistics
import sys
from typing import Any

try:
  import numpy as np  # pylint: disable=g-import-not-at-top
except ImportError:
  raise SystemExit(
      "Error: 'numpy' Python package is not installed.\n"
      "Install the dependencies as described in the Python Dependencies"
      " section of SKILL.md: CPU-only torch first, then"
      " scripts/requirements.txt."
  ) from None

# Public TimesFM 2.5 checkpoint (Apache-2.0) on Hugging Face.
_MODEL_ID = "google/timesfm-2.5-200m-pytorch"

# TimesFM 2.5 limits: history plus horizon must fit in 16384 points, the
# context is processed in patches of 32 points and the horizon in patches of
# 128, and the continuous quantile head supports horizons up to 1024 points.
_CONTEXT_LIMIT = 16384
_INPUT_PATCH_LEN = 32
_OUTPUT_PATCH_LEN = 128
_MAX_QUANTILE_HEAD_HORIZON = 1024

# Minimum history length: one 32-point input patch.
_MIN_HISTORY_POINTS = 32

# Default length of the investigation window, in hours.
_DEFAULT_INVESTIGATION_HOURS = 24.0

# Cap on the history length when --max_history_hours is not given.
_DEFAULT_MAX_HISTORY_HOURS = 336.0

# Without --max_history_hours, a history shorter than this gets a warning.
_RECOMMENDED_HISTORY_HOURS = 96.0

# Cap on the grid size, far above any real input (about 2 years of 1-minute
# points). A larger grid means a wrong timestamp, such as a date far in the
# past, which would otherwise exhaust memory before the history is trimmed.
_MAX_GRID_POINTS = 1_000_000

# Longest history gap (missing points times the interval) that fill_history
# fills by linear interpolation. Longer gaps take the value from the day before,
# which works better for multi-hour gaps.
_MAX_LINEAR_FILL_SECONDS = 3600.0

# History gaps at least this long get a warning that the results may be less
# reliable; no fill method worked well for them.
_LONG_HISTORY_GAP_SECONDS = 12 * 3600.0

# An anomaly can span up to this many missing points in a row (counted in
# points, like --k), so that a few dropped points don't split it; a longer gap
# ends it.
_MAX_MISSING_IN_ANOMALY = 3

# The warning lists at most this many missing ranges of the investigation
# window.
_MAX_LISTED_RANGES = 5

# Cloud Monitoring can take up to 240 seconds to make a point visible, so with
# --missing_as_zero, missing points from the last 5 minutes (240 seconds rounded
# up) stay missing instead of 0: they may only be late.
_LATE_POINT_DELAY = datetime.timedelta(minutes=5)

# The model returns the q10..q90 deciles; q90 sits this many standard
# deviations above the median of a normal distribution (about 1.28155).
_Z_90 = statistics.NormalDist().inv_cdf(0.9)
_MIN_SIGMA = 1e-6


class MissingDependencyError(RuntimeError):
  """Raised when the timesfm package is not installed."""


@dataclasses.dataclass(frozen=True)
class Corridor:
  """Expected corridor around the median forecast, one entry per point."""

  lower: np.ndarray
  median: np.ndarray
  upper: np.ndarray
  sigma_lower: np.ndarray
  sigma_upper: np.ndarray


@dataclasses.dataclass(frozen=True)
class DetectionResult:
  """Detected anomalies and a mask over the grid slots of the series."""

  anomalies: list[dict[str, Any]]
  anomaly_mask: np.ndarray


def parse_timestamp(text: str) -> datetime.datetime:
  """Parses an ISO 8601 timestamp; timestamps without an offset are UTC."""
  if not isinstance(text, str):
    raise TypeError(f"Timestamp must be a string, got {text!r}.")
  if text.endswith("Z"):
    text = text[:-1] + "+00:00"
  parsed = datetime.datetime.fromisoformat(text)
  if parsed.tzinfo is None:
    parsed = parsed.replace(tzinfo=datetime.timezone.utc)
  return parsed.astimezone(datetime.timezone.utc)


def parse_points(
    raw_points: Any,
) -> tuple[list[datetime.datetime], np.ndarray, list[str]]:
  """Cleans raw {timestamp, value} points into a sorted, deduplicated series.

  The input does not have to be in chronological order. Points with a missing
  or unparsable timestamp, or a non-numeric or non-finite value, are dropped.
  For duplicate timestamps, the first point in the input is kept.

  Args:
    raw_points: Decoded JSON input, expected to be a list of objects with
      "timestamp" and "value" keys.

  Returns:
    A tuple of (timestamps, values, warnings), sorted by timestamp.

  Raises:
    ValueError: If the input is not a list.
  """
  if not isinstance(raw_points, list):
    raise ValueError("Input must be a JSON list of {timestamp, value} objects.")
  values_by_time: dict[datetime.datetime, float] = {}
  invalid_count = 0
  duplicate_count = 0
  for point in raw_points:
    try:
      timestamp = parse_timestamp(point["timestamp"])
      value = point["value"]
    except (KeyError, TypeError, ValueError):
      invalid_count += 1
      continue
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
    ):
      invalid_count += 1
      continue
    if timestamp in values_by_time:
      duplicate_count += 1
      continue
    values_by_time[timestamp] = float(value)

  warnings = []
  if invalid_count:
    warnings.append(
        f"Dropped {invalid_count} points with a missing or invalid timestamp"
        " or value."
    )
  if duplicate_count:
    warnings.append(
        f"Dropped {duplicate_count} points with a duplicate timestamp."
    )
  timestamps = sorted(values_by_time)
  values = np.array([values_by_time[t] for t in timestamps], dtype=np.float64)
  return timestamps, values, warnings


def infer_interval_seconds(timestamps: Sequence[datetime.datetime]) -> float:
  """Returns the sampling interval as the median delta between points.

  The interval is rounded to whole seconds (if at least 1 second), so that
  small timestamp jitter does not make the time grid drift.

  Args:
    timestamps: Sorted timestamps of the series, at least two.

  Returns:
    The interval in seconds.
  """
  deltas = [
      (later - earlier).total_seconds()
      for earlier, later in zip(timestamps, timestamps[1:])
  ]
  interval = statistics.median(deltas)
  return float(round(interval)) if interval >= 1 else interval


def _utc_now() -> datetime.datetime:
  """Returns the current time; a function so that tests can replace it."""
  return datetime.datetime.now(datetime.timezone.utc)


def put_on_grid(
    timestamps: Sequence[datetime.datetime],
    values: Sequence[float],
    interval_seconds: float,
) -> tuple[list[datetime.datetime], list[float], list[str]]:
  """Puts the series on a regular time grid, with NaN where points are missing.

  The grid starts at the first point and has one slot per interval. Each point
  goes to the nearest slot, so timestamps that are a little off still match.

  Args:
    timestamps: Sorted, distinct timestamps of the series.
    values: Values of the series.
    interval_seconds: Sampling interval of the series.

  Returns:
    A tuple of (grid timestamps, grid values, warnings). If two points fall in
    the same slot, the first is kept and the warnings say so.

  Raises:
    ValueError: If the grid would need more than _MAX_GRID_POINTS points.
  """
  start = timestamps[0]
  span_seconds = (timestamps[-1] - start).total_seconds()
  if round(span_seconds / interval_seconds) + 1 > _MAX_GRID_POINTS:
    raise ValueError(
        f"The timestamps span {span_seconds / 86400:,.0f} days at"
        f" {interval_seconds:g}s spacing, which needs more than"
        f" {_MAX_GRID_POINTS:,} points. Check the data for a wrong timestamp,"
        " such as a date far in the past."
    )
  slots: dict[int, float] = {}
  merged = 0
  for timestamp, value in zip(timestamps, values):
    slot = round((timestamp - start).total_seconds() / interval_seconds)
    if slot in slots:
      merged += 1
      continue
    slots[slot] = float(value)
  count = max(slots) + 1
  grid_timestamps = [
      start + datetime.timedelta(seconds=i * interval_seconds)
      for i in range(count)
  ]
  grid_values = [slots.get(i, math.nan) for i in range(count)]
  warnings = []
  if merged:
    warnings.append(
        f"Dropped {merged} points that fell in the same {interval_seconds:g}s"
        " slot as an earlier point."
    )
  return grid_timestamps, grid_values, warnings


def extend_grid(
    timestamps: Sequence[datetime.datetime],
    values: Sequence[float],
    interval_seconds: float,
    start: datetime.datetime,
    end: datetime.datetime,
) -> tuple[list[datetime.datetime], list[float]]:
  """Adds empty (NaN) slots to the grid back to start and forward to end.

  Args:
    timestamps: Grid timestamps of the series.
    values: Grid values of the series.
    interval_seconds: Interval of the grid.
    start: Time to extend the grid back to. Only slots after it are added,
      because a point's timestamp is the end of its sample period, as in
      ListTimeSeries.
    end: Time to extend the grid forward to. Only whole slots are added.

  Returns:
    A tuple of (grid timestamps, grid values).

  Raises:
    ValueError: If the grid would need more than _MAX_GRID_POINTS points.
  """
  step = datetime.timedelta(seconds=interval_seconds)
  before = max(0, math.ceil((timestamps[0] - start) / step) - 1)
  after = max(0, math.floor((end - timestamps[-1]) / step))
  count = before + len(timestamps) + after
  if count > _MAX_GRID_POINTS:
    raise ValueError(
        f"--start_time and --end_time need more than {_MAX_GRID_POINTS:,}"
        f" points at {interval_seconds:g}s spacing. Check them for a wrong"
        " timestamp, such as a date far in the past."
    )
  return (
      [timestamps[0] + (i - before) * step for i in range(count)],
      [math.nan] * before + list(values) + [math.nan] * after,
  )


def _interpolate(values: list[float]) -> None:
  """Fills NaNs in place by linear interpolation between the known neighbors.

  NaNs at either end take the nearest known value.

  Args:
    values: Values with at least one known (non-NaN) value.
  """
  for start, end in find_runs([math.isnan(value) for value in values]):
    left = start - 1 if start > 0 else None
    right = end if end < len(values) else None
    for i in range(start, end):
      if left is None:
        values[i] = values[right]
      elif right is None:
        values[i] = values[left]
      else:
        fraction = (i - left) / (right - left)
        values[i] = values[left] + fraction * (values[right] - values[left])


def fill_history(
    values: Sequence[float], interval_seconds: float
) -> list[float]:
  """Fills the missing (NaN) points of the history for the model.

  Gaps up to _MAX_LINEAR_FILL_SECONDS long are filled by linear interpolation
  between the points around them. Longer gaps take the value at the same time
  one day earlier (or the latest earlier day with a value), which keeps daily
  patterns; points without such a value, and all points when the interval does
  not divide a day evenly, are interpolated too.

  Args:
    values: History values on the grid, with at least one known value.
    interval_seconds: Grid interval.

  Returns:
    The history without NaNs.
  """
  filled = list(values)
  max_linear = max(1, round(_MAX_LINEAR_FILL_SECONDS / interval_seconds))
  per_day = (
      round(86400 / interval_seconds) if 86400 % interval_seconds == 0 else 0
  )
  for start, end in find_runs([math.isnan(value) for value in values]):
    if end - start <= max_linear or per_day < 2:
      continue
    for i in range(start, end):
      earlier = i - per_day
      while earlier >= 0 and math.isnan(values[earlier]):
        earlier -= per_day
      if earlier >= 0:
        filled[i] = values[earlier]
  _interpolate(filled)
  return filled


def _format_range(
    timestamps: Sequence[datetime.datetime], run: tuple[int, int]
) -> str:
  """Formats the [start, end) slots of run as a time or a time range."""
  start, end = run
  if end - start == 1:
    return timestamps[start].isoformat()
  return f"{timestamps[start].isoformat()} to {timestamps[end - 1].isoformat()}"


def missing_data_warnings(
    timestamps: Sequence[datetime.datetime],
    values: Sequence[float],
    split: int,
    interval_seconds: float,
) -> list[str]:
  """Returns warnings about the missing points of both windows.

  Args:
    timestamps: Grid timestamps of the history and investigation windows.
    values: Grid values, NaN where points are missing.
    split: Index of the first investigation point.
    interval_seconds: Grid interval.

  Returns:
    A warning about the filled history gaps, and one listing the times with no
    data in the investigation window, for the windows that have gaps.
  """
  missing = [math.isnan(value) for value in values]
  history_gaps = find_runs(missing[:split])
  window_gaps = [(s + split, e + split) for s, e in find_runs(missing[split:])]
  warnings = []
  if history_gaps:
    longest = max(history_gaps, key=lambda run: run[1] - run[0])
    longest_seconds = (longest[1] - longest[0]) * interval_seconds
    duration = (
        f"{longest_seconds / 3600:g}h"
        if longest_seconds >= 3600
        else f"{longest_seconds / 60:g}min"
    )
    warning = (
        f"Filled {sum(e - s for s, e in history_gaps)} missing points in the"
        f" history; the longest gap is {duration}"
        f" ({_format_range(timestamps, longest)})."
    )
    if longest_seconds >= _LONG_HISTORY_GAP_SECONDS:
      warning += " A history gap this long can make the results less reliable."
    warnings.append(warning)
  if window_gaps:
    listed = [_format_range(timestamps, run) for run in window_gaps]
    text = "; ".join(listed[:_MAX_LISTED_RANGES])
    if len(listed) > _MAX_LISTED_RANGES:
      text += f"; and {len(listed) - _MAX_LISTED_RANGES} more"
    warnings.append(
        f"No data for {sum(e - s for s, e in window_gaps)} of"
        f" {len(values) - split} points in the investigation window, which"
        f" were not checked: {text}."
    )
  return warnings


def select_windows(
    timestamps: Sequence[datetime.datetime],
    interval_seconds: float,
    investigation_hours: float,
    investigation_start: datetime.datetime | None,
    max_history_hours: float | None,
    present: Sequence[bool] | None = None,
) -> tuple[int, int, list[str]]:
  """Splits the series into a history window and an investigation window.

  The investigation window starts at investigation_start or, without it,
  investigation_hours before the last point. The split is by time, so gaps in
  the data do not move it. The history is the data right before the
  investigation window, capped at max_history_hours; older data is not used.
  Without investigation_start, if the series is too short for that, the
  history keeps its first 32 points and the investigation window is shortened.

  Args:
    timestamps: Sorted timestamps of the series.
    interval_seconds: Sampling interval of the series.
    investigation_hours: Length of the investigation window when
      investigation_start is not given.
    investigation_start: Optional start of the range to investigate.
    max_history_hours: Cap on the history length, or None for the default cap.
      When it is given, the short-history warning compares against it.
    present: For grid timestamps, whether each one has a point, or None if all
      do. The history then starts at a point, and the point counts in errors and
      warnings leave out the missing ones.

  Returns:
    A tuple of (first_index, split_index, warnings). The history is
    timestamps[first_index:split_index] and the investigation window is
    timestamps[split_index:].

  Raises:
    ValueError: If the series has too few points or either window would be
      too short.
  """
  count = len(timestamps)
  if present is None:
    present = [True] * count
  warnings = []
  if investigation_start is None:
    start = timestamps[-1] - datetime.timedelta(hours=investigation_hours)
    split = bisect.bisect_left(timestamps, start)
    if sum(present[:split]) < _MIN_HISTORY_POINTS:
      # Keep the minimum history and investigate the rest of the series.
      points = [i for i, is_present in enumerate(present) if is_present]
      if len(points) <= _MIN_HISTORY_POINTS:
        raise ValueError(
            f"Series has {len(points)} valid points; at least"
            f" {_MIN_HISTORY_POINTS + 1} are needed."
        )
      split = points[_MIN_HISTORY_POINTS - 1] + 1
      start = timestamps[split]
      warnings.append(
          f"Series is too short for {investigation_hours:g}h of investigation"
          f" after a {_MIN_HISTORY_POINTS}-point history; investigation window"
          f" shortened to {(timestamps[-1] - start).total_seconds() / 3600:g}h."
      )
  else:
    start = investigation_start
    split = bisect.bisect_left(timestamps, start)
  if not any(present[split:]):
    raise ValueError("No points to check in the investigation window.")

  history_requested = max_history_hours is not None
  if max_history_hours is None:
    max_history_hours = _DEFAULT_MAX_HISTORY_HOURS
  earliest = start - datetime.timedelta(hours=max_history_hours)
  first = bisect.bisect_left(timestamps, earliest)
  while first < split and not present[first]:
    first += 1
  history_points = sum(present[first:split])
  if history_points < _MIN_HISTORY_POINTS:
    raise ValueError(
        f"Only {history_points} points before the investigation start; at"
        f" least {_MIN_HISTORY_POINTS} are needed."
    )
  if any(present[:first]):
    warnings.append(
        f"Ignored {sum(present[:first])} points older than"
        f" {max_history_hours:g}h before the investigation start."
    )
  # When the history length was asked for, the warning compares against it.
  # A fetch for exactly that range can be a point or two short (ListTimeSeries
  # drops the point at startTime), so shortfalls under 1% are not reported.
  history_hours = (split - first) * interval_seconds / 3600
  if history_requested:
    if history_hours < 0.99 * max_history_hours:
      warnings.append(
          f"Only {history_hours:g}h of history before the investigation"
          f" start; {max_history_hours:g}h was requested."
      )
  elif history_hours < _RECOMMENDED_HISTORY_HOURS:
    warnings.append(
        f"Only {history_hours:g}h of history before the investigation start;"
        f" {_RECOMMENDED_HISTORY_HOURS:g}h is recommended."
    )
  return first, split, warnings


def _round_up(value: int, multiple: int) -> int:
  return -(-value // multiple) * multiple


def max_context_points(horizon: int) -> int:
  """Returns the longest history the model accepts for the given horizon."""
  max_horizon = _round_up(horizon, _OUTPUT_PATCH_LEN)
  max_context = (
      (_CONTEXT_LIMIT - max_horizon) // _INPUT_PATCH_LEN * _INPUT_PATCH_LEN
  )
  if max_context < _MIN_HISTORY_POINTS:
    raise ValueError(
        f"Investigation window of {horizon} points is too long; history plus"
        f" investigation must fit in {_CONTEXT_LIMIT} points."
    )
  return max_context


def fit_history_to_model(
    timestamps: Sequence[datetime.datetime],
    present: Sequence[bool],
    first: int,
    split: int,
) -> tuple[int, list[str]]:
  """Drops the oldest history points that do not fit in the model's context.

  Done before detection, so that the reported history is what the model gets.
  If trimmed, the history starts at the first point at or after the cut.

  Args:
    timestamps: Grid timestamps of the series.
    present: Whether each grid timestamp has a point.
    first: Index of the first history point, which must be present.
    split: Index of the first investigation point.

  Returns:
    A tuple of (first, warnings), with first moved forward if the history was
    trimmed. The warning counts the points dropped, not the empty slots.

  Raises:
    ValueError: If fewer than _MIN_HISTORY_POINTS points are left.
  """
  dropped = split - first - max_context_points(len(timestamps) - split)
  if dropped <= 0:
    return first, []
  start = first + dropped
  while start < split and not present[start]:
    start += 1
  left = sum(present[start:split])
  if left < _MIN_HISTORY_POINTS:
    raise ValueError(
        f"Only {left} points are left in the history after fitting it to the"
        f" model's {_CONTEXT_LIMIT}-point limit; at least"
        f" {_MIN_HISTORY_POINTS} are needed."
    )
  return start, [
      f"Dropped the oldest {sum(present[first:start])} history points to fit"
      f" the model's {_CONTEXT_LIMIT}-point limit; the history now starts at"
      f" {timestamps[start].isoformat()}."
  ]


class _Forecaster:
  """TimesFM 2.5 model, recompiled only when the window sizes change."""

  def __init__(self, timesfm_module: Any, model: Any):
    self._timesfm = timesfm_module
    self._model = model
    self._compiled_shape = None

  def forecast_quantiles(self, history: np.ndarray, horizon: int) -> np.ndarray:
    """Returns the q10..q90 forecast, shape (horizon, 9)."""
    max_horizon = _round_up(horizon, _OUTPUT_PATCH_LEN)
    max_context = min(
        _round_up(len(history), _INPUT_PATCH_LEN), max_context_points(horizon)
    )
    if self._compiled_shape != (max_context, max_horizon):
      self._model.compile(
          self._timesfm.ForecastConfig(
              max_context=max_context,
              max_horizon=max_horizon,
              normalize_inputs=True,
              use_continuous_quantile_head=(
                  max_horizon <= _MAX_QUANTILE_HEAD_HORIZON
              ),
              force_flip_invariance=True,
              # Do not clamp forecasts to >= 0, so drops to zero still fall
              # below the corridor.
              infer_is_positive=False,
              fix_quantile_crossing=True,
          )
      )
      self._compiled_shape = (max_context, max_horizon)
    _, quantiles = self._model.forecast(
        horizon=horizon, inputs=[history[-max_context:]]
    )
    # Quantile channel 0 is the mean; channels 1..9 are q10..q90.
    return np.asarray(quantiles)[0, :horizon, 1:10]


@functools.cache
def load_model() -> _Forecaster:
  """Loads the TimesFM 2.5 checkpoint (cached after the first call).

  The checkpoint is downloaded from Hugging Face on first use.

  Returns:
    A forecaster wrapping the loaded model.

  Raises:
    MissingDependencyError: If the timesfm package is not installed.
  """
  try:
    import timesfm  # pylint: disable=g-import-not-at-top
  except ImportError as e:
    raise MissingDependencyError(
        "'timesfm' Python package is not installed. Install the dependencies"
        " as described in the Python Dependencies section of SKILL.md:"
        " CPU-only torch first, then scripts/requirements.txt."
    ) from e
  model = timesfm.TimesFM_2p5_200M_torch.from_pretrained(
      _MODEL_ID, torch_compile=False
  )
  return _Forecaster(timesfm, model)


def extrapolate_prediction_interval(
    quantiles: np.ndarray, confidence_level: float
) -> Corridor:
  """Widens the q10..q90 forecast into a corridor at confidence_level.

  Uses a two-sided half-normal approximation around the median, so the
  corridor can be asymmetric.

  Args:
    quantiles: Array of shape (..., 9) with q10, q20, ..., q90.
    confidence_level: Coverage of the corridor, for example 0.99.

  Returns:
    The corridor and the standard deviation on each side of the median.
  """
  median = quantiles[..., 4]
  sigma_upper = np.maximum((quantiles[..., 8] - median) / _Z_90, _MIN_SIGMA)
  sigma_lower = np.maximum((median - quantiles[..., 0]) / _Z_90, _MIN_SIGMA)
  z = statistics.NormalDist().inv_cdf((1.0 + confidence_level) / 2.0)
  return Corridor(
      lower=median - z * sigma_lower,
      median=median,
      upper=median + z * sigma_upper,
      sigma_lower=sigma_lower,
      sigma_upper=sigma_upper,
  )


def score_points(
    observed: np.ndarray, corridor: Corridor
) -> tuple[np.ndarray, np.ndarray]:
  """Scores points outside the corridor in standard deviations.

  Args:
    observed: Observed values of the investigation window.
    corridor: Corridor for the same points.

  Returns:
    A tuple of (scores, outside_mask). Points inside the corridor score 0.
  """
  above = observed > corridor.upper
  below = observed < corridor.lower
  upper_scores = (observed - corridor.upper) / corridor.sigma_upper
  lower_scores = (corridor.lower - observed) / corridor.sigma_lower
  scores = np.where(above, upper_scores, np.where(below, lower_scores, 0.0))
  return scores, above | below


def find_runs(mask: Sequence[bool]) -> list[tuple[int, int]]:
  """Returns [start, end) index pairs of the contiguous True runs in mask."""
  runs = []
  start = None
  for index, flagged in enumerate(mask):
    if flagged and start is None:
      start = index
    elif not flagged and start is not None:
      runs.append((start, index))
      start = None
  if start is not None:
    runs.append((start, len(mask)))
  return runs


def find_anomalous_runs(
    flagged: Sequence[bool], present: Sequence[int], k: int
) -> list[tuple[int, int]]:
  """Groups flagged points into anomalies, skipping missing points.

  A run continues across up to _MAX_MISSING_IN_ANOMALY missing points in a row,
  and a longer gap ends it.

  Args:
    flagged: Per grid slot, whether the point is flagged (for example, above the
      corridor).
    present: Sorted indices of the slots that have a point.
    k: Minimum number of (present) points in an anomaly.

  Returns:
    [start, end) pairs of indices into present, one per anomaly.
  """
  runs = []
  for start, end in find_runs([flagged[i] for i in present]):
    piece_start = start
    for j in range(start + 1, end):
      if present[j] - present[j - 1] - 1 > _MAX_MISSING_IN_ANOMALY:
        runs.append((piece_start, j))
        piece_start = j
    runs.append((piece_start, end))
  return [(start, end) for start, end in runs if end - start >= k]


def classify_severity(peak_sigma: float, relative_change: float) -> str:
  """Maps peak deviation and relative change of the mean to a severity."""
  if peak_sigma >= 5.0 or relative_change > 2.0:
    return "CRITICAL"
  if peak_sigma >= 3.0 or relative_change > 1.0:
    return "HIGH"
  if peak_sigma >= 2.0 or relative_change > 0.5:
    return "MEDIUM"
  return "LOW"


def build_anomaly(
    timestamps: Sequence[datetime.datetime],
    observed: np.ndarray,
    expected: np.ndarray,
    scores: np.ndarray,
    run: tuple[int, int],
) -> dict[str, Any]:
  """Summarizes one run of anomalous points.

  Args:
    timestamps: Timestamps of the present points of the investigation window.
    observed: Observed values of the same points.
    expected: Median forecast for the same points.
    scores: Deviation scores of the same points.
    run: [start, end) indices of the run.

  Returns:
    The anomaly as a JSON-serializable dict. The start and end times are the
    grid times of the first and last anomalous points.
  """
  start, end = run
  mean_observed = float(np.mean(observed[start:end]))
  mean_expected = float(np.mean(expected[start:end]))
  peak_sigma = float(np.max(scores[start:end]))
  difference = mean_observed - mean_expected
  if abs(mean_expected) > 1e-6:
    relative_change = abs(difference) / abs(mean_expected)
    percentage_change = round(difference / abs(mean_expected) * 100.0, 1)
  else:
    # No meaningful percentage on a zero baseline (such as an error count
    # that is usually 0), so the absolute change stands in for it: going
    # from 0 to 5 counts like a 500% change.
    relative_change = abs(difference)
    percentage_change = None
  return {
      "start": timestamps[start].isoformat(),
      "end": timestamps[end - 1].isoformat(),
      "direction": "above" if difference > 0 else "below",
      "peak_sigma": round(peak_sigma, 2),
      "mean_observed": mean_observed,
      "mean_expected": mean_expected,
      "percentage_change": percentage_change,
      "severity": classify_severity(peak_sigma, relative_change),
  }


def detect(
    timestamps: Sequence[datetime.datetime],
    values: np.ndarray,
    history_points: int,
    confidence_level: float = 0.99,
    k: int = 2,
) -> DetectionResult:
  """Forecasts values[history_points:] from the history and flags anomalies.

  Args:
    timestamps: Timestamps of the series on a regular grid.
    values: Values of the series. The history must not have NaNs; NaNs in the
      investigation window are missing points, which are never flagged.
    history_points: Number of leading points used only as model context.
    confidence_level: Coverage of the expected corridor.
    k: Minimum number of consecutive points above (or below) the corridor that
      form an anomaly.

  Returns:
    The anomalies and a mask over all points (history and missing points are
    False).

  Raises:
    ValueError: If the arguments are out of range.
  """
  if not 0 < history_points < len(values):
    raise ValueError(
        f"history_points must be in [1, {len(values) - 1}], got"
        f" {history_points}."
    )
  if not 0.0 < confidence_level < 1.0:
    raise ValueError(
        f"confidence_level must be in (0, 1), got {confidence_level}."
    )
  if k < 1:
    raise ValueError(f"k must be at least 1, got {k}.")

  observed = np.asarray(values[history_points:], dtype=np.float64)
  quantiles = load_model().forecast_quantiles(
      np.asarray(values[:history_points], dtype=np.float64), len(observed)
  )
  corridor = extrapolate_prediction_interval(quantiles, confidence_level)
  scores, _ = score_points(observed, corridor)
  # Anomalies are built from the present points only, one side at a time so
  # opposite swings do not merge into one anomaly.
  present = [i for i, value in enumerate(observed) if not math.isnan(value)]
  window_timestamps = timestamps[history_points:]
  present_timestamps = [window_timestamps[i] for i in present]
  present_observed = np.array([observed[i] for i in present], dtype=np.float64)
  present_median = np.array(
      [corridor.median[i] for i in present], dtype=np.float64
  )
  present_scores = np.array([scores[i] for i in present], dtype=np.float64)
  runs = sorted(
      find_anomalous_runs(observed > corridor.upper, present, k)
      + find_anomalous_runs(observed < corridor.lower, present, k)
  )
  mask = np.zeros(len(observed), dtype=bool)
  anomalies = []
  for start, end in runs:
    for i in present[start:end]:
      mask[i] = True
    anomalies.append(
        build_anomaly(
            present_timestamps,
            present_observed,
            present_median,
            present_scores,
            (start, end),
        )
    )
  return DetectionResult(
      anomalies=anomalies,
      anomaly_mask=np.concatenate([np.zeros(history_points, dtype=bool), mask]),
  )


def run_detection(
    raw_points: Any,
    investigation_hours: float = _DEFAULT_INVESTIGATION_HOURS,
    investigation_start: datetime.datetime | None = None,
    max_history_hours: float | None = None,
    confidence_level: float = 0.99,
    k: int = 2,
    missing_as_zero: bool = False,
    interval_seconds: float | None = None,
    start_time: datetime.datetime | None = None,
    end_time: datetime.datetime | None = None,
) -> dict[str, Any]:
  """Runs the full pipeline on raw input points.

  Args:
    raw_points: Decoded JSON list of {timestamp, value} objects.
    investigation_hours: Length of the investigation window, ending at the end
      of the series, when investigation_start is not given.
    investigation_start: Optional start of the range to investigate.
    max_history_hours: Upper bound on the history length in both modes, or None
      for the default.
    confidence_level: Coverage of the expected corridor.
    k: Minimum number of consecutive points above (or below) the corridor that
      form an anomaly.
    missing_as_zero: Treat missing points as 0, for DELTA count metrics, where
      Cloud Monitoring writes no point when the count is 0. Needs
      interval_seconds, because such series can be mostly missing.
    interval_seconds: Sampling interval of the data, or None to infer it from
      the timestamps.
    start_time: With missing_as_zero, the start of the time range the data was
      fetched for; the series then starts there, not at the first point.
    end_time: With missing_as_zero, the end of that time range; the series then
      ends there (or now, if that is earlier), not at the last point.

  Returns:
    A JSON-serializable dict with "anomalies" and "metadata". history_points
    is the number of history steps given to the model, including filled ones;
    investigation_points is the number of points checked.

  Raises:
    ValueError: If the input cannot be analyzed.
  """
  if missing_as_zero and interval_seconds is None:
    raise ValueError(
        "--missing_as_zero needs --interval_seconds, the sample period of the"
        " data."
    )
  # Also rejects NaN, and intervals too short for the grid's timedeltas.
  if interval_seconds is not None and not 1 <= interval_seconds < math.inf:
    raise ValueError("--interval_seconds must be at least 1.")
  timestamps, values, warnings = parse_points(raw_points)
  if missing_as_zero:
    # The zeros added on the grid count as points too.
    if not timestamps:
      raise ValueError("Series has no valid points.")
  elif len(timestamps) <= _MIN_HISTORY_POINTS:
    raise ValueError(
        f"Series has {len(timestamps)} valid points; at least"
        f" {_MIN_HISTORY_POINTS + 1} are needed."
    )
  if interval_seconds is None:
    interval_seconds = infer_interval_seconds(timestamps)
  timestamps, grid_values, grid_warnings = put_on_grid(
      timestamps, values, interval_seconds
  )
  warnings.extend(grid_warnings)
  zeroed = [False] * len(grid_values)
  if missing_as_zero:
    cutoff = timestamps[-1]
    if end_time:
      # Times after now have no data yet, and points from the last few
      # minutes may only be late.
      now = _utc_now()
      end_time = min(end_time, now)
      cutoff = max(cutoff, min(end_time, now - _LATE_POINT_DELAY))
    timestamps, grid_values = extend_grid(
        timestamps,
        grid_values,
        interval_seconds,
        start_time or timestamps[0],
        end_time or timestamps[-1],
    )
    zeroed = [
        math.isnan(value) and timestamp <= cutoff
        for timestamp, value in zip(timestamps, grid_values)
    ]
    grid_values = [
        0.0 if is_zero else value for is_zero, value in zip(zeroed, grid_values)
    ]
  present = [not math.isnan(value) for value in grid_values]
  first, split, window_warnings = select_windows(
      timestamps,
      interval_seconds,
      investigation_hours,
      investigation_start,
      max_history_hours,
      present=present,
  )
  warnings.extend(window_warnings)
  first, fit_warnings = fit_history_to_model(timestamps, present, first, split)
  warnings.extend(fit_warnings)
  if any(zeroed[first:]):
    warnings.append(
        f"Treated {sum(zeroed[first:])} missing points as 0"
        " (--missing_as_zero)."
    )
  warnings.extend(
      missing_data_warnings(
          timestamps[first:],
          grid_values[first:],
          split - first,
          interval_seconds,
      )
  )

  history = fill_history(grid_values[first:split], interval_seconds)
  result = detect(
      timestamps[first:],
      np.array(history + grid_values[split:], dtype=np.float64),
      split - first,
      confidence_level,
      k,
  )
  return {
      "anomalies": result.anomalies,
      "metadata": {
          "model": _MODEL_ID,
          "interval_seconds": interval_seconds,
          "history_start": timestamps[first].isoformat(),
          "investigation_start": timestamps[split].isoformat(),
          "investigation_end": timestamps[-1].isoformat(),
          "history_points": split - first,
          "investigation_points": sum(
              not math.isnan(value) for value in grid_values[split:]
          ),
          "confidence_level": confidence_level,
          "k": k,
          "warnings": warnings,
      },
  }


def main() -> None:
  parser = argparse.ArgumentParser(
      description="Detect anomalies in a metric time series with TimesFM."
  )
  parser.add_argument(
      "--data",
      type=str,
      required=True,
      help='JSON file with a list of {"timestamp", "value"} points.',
  )
  parser.add_argument(
      "--investigation_hours",
      type=float,
      default=None,
      help=(
          "Length of the range to investigate, ending at the last point (or at"
          " --end_time), in hours (default"
          f" {_DEFAULT_INVESTIGATION_HOURS:g})."
      ),
  )
  parser.add_argument(
      "--investigation_start",
      type=str,
      default="",
      help=(
          "ISO 8601 start of the range to investigate. The history is then the"
          " data right before it, capped at --max_history_hours."
      ),
  )
  parser.add_argument(
      "--max_history_hours",
      type=float,
      default=None,
      help=(
          "Upper bound on the history length, in hours (default"
          f" {_DEFAULT_MAX_HISTORY_HOURS:g})."
      ),
  )
  parser.add_argument(
      "--confidence_level",
      type=float,
      default=0.99,
      help="Coverage of the expected corridor, in (0, 1).",
  )
  parser.add_argument(
      "--k",
      type=int,
      default=2,
      help=(
          "Minimum consecutive points above (or below) the corridor per"
          " anomaly."
      ),
  )
  parser.add_argument(
      "--missing_as_zero",
      action="store_true",
      help=(
          "Treat missing points as 0, for DELTA count metrics, such as request"
          " or error counts (or their rates), where Cloud Monitoring writes no"
          " point when the count is 0. Needs --interval_seconds."
      ),
  )
  parser.add_argument(
      "--interval_seconds",
      type=float,
      default=None,
      help=(
          "With --missing_as_zero, the sample period of the data in seconds,"
          " such as the alignment period or step it was fetched with."
      ),
  )
  parser.add_argument(
      "--start_time",
      type=str,
      default="",
      help=(
          "With --missing_as_zero, ISO 8601 start of the time range the data"
          " was fetched for, such as the request's startTime."
      ),
  )
  parser.add_argument(
      "--end_time",
      type=str,
      default="",
      help=(
          "With --missing_as_zero, ISO 8601 end of the time range the data was"
          " fetched for, such as the request's endTime."
      ),
  )
  args = parser.parse_args()
  if args.investigation_hours is not None and args.investigation_start:
    parser.error(
        "Pass either --investigation_hours or --investigation_start, not both."
    )
  if (
      args.interval_seconds is not None or args.start_time or args.end_time
  ) and not args.missing_as_zero:
    parser.error(
        "--interval_seconds, --start_time, and --end_time need"
        " --missing_as_zero."
    )
  if args.investigation_hours is None:
    args.investigation_hours = _DEFAULT_INVESTIGATION_HOURS
  if not 0 < args.investigation_hours < math.inf or (
      args.max_history_hours is not None
      and not 0 < args.max_history_hours < math.inf
  ):
    parser.error(
        "--investigation_hours and --max_history_hours must be positive"
        " numbers."
    )

  try:
    with open(args.data, "r", encoding="utf-8") as f:
      raw_points = json.load(f)
  except (OSError, json.JSONDecodeError) as e:
    print(f"Error reading file: {e}", file=sys.stderr)
    sys.exit(1)

  try:
    investigation_start, start_time, end_time = (
        parse_timestamp(text) if text else None
        for text in (args.investigation_start, args.start_time, args.end_time)
    )
    result = run_detection(
        raw_points,
        investigation_hours=args.investigation_hours,
        investigation_start=investigation_start,
        max_history_hours=args.max_history_hours,
        confidence_level=args.confidence_level,
        k=args.k,
        missing_as_zero=args.missing_as_zero,
        interval_seconds=args.interval_seconds,
        start_time=start_time,
        end_time=end_time,
    )
  except (ValueError, MissingDependencyError) as e:
    print(f"Error: {e}", file=sys.stderr)
    sys.exit(1)
  print(json.dumps(result, indent=2))


if __name__ == "__main__":
  main()
