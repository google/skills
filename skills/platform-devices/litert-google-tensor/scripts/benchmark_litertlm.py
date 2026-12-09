#!/usr/bin/env python3
# Copyright 2026 The Google AI Edge Authors. All Rights Reserved.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Benchmarks a LiteRT-LM (.litertlm) bundle on a Pixel's Google Tensor NPU.

What it does (all steps are synchronous; nothing is left running):
  1. Reads the bundle (inspect_litertlm.py): which parts are compiled for
     Google Tensor and for which SoC, and which modalities it has.
  2. Picks the adb device (or --serial), reads its SoC (``ro.soc.model``) and
     refuses a bundle compiled for another SoC (exit 4).
  3. Resolves the public LiteRT-LM Android runtime: ``litert_lm_advanced_main``
     and ``libLiteRtDispatch_GoogleTensor.so`` from one release directory of
     the public LiteRT bucket (litert_lm_release in assets/versions.json),
     cached on the host with the fetch date and md5; or local copies
     (--runner-bin / --dispatch-lib).
  4. Pushes the runtime, the bundle and any image/audio inputs to a fresh
     per-run directory /data/local/tmp/litert_lm_benchmark/run-<time>-<pid>/
     (never touching files that were already on the phone).
  5. Runs each scenario --runs times, as separate processes with a cooldown
     in between:
       text    synthetic prompt: --benchmark_prefill_tokens /
               --benchmark_decode_tokens
       image   a real prompt with [image:<file>] (vision encoder + LLM)
       audio   a real prompt with [audio:<file>] (audio encoder + LLM)
     always with --backend (npu for a Tensor build), --enable_npu_debug_logging
     (the NPU executor's stats block: end-to-end and transformer-stack-only
     throughput) and --report_peak_memory_footprint.
  6. Parses every run (time to first token, prefill/decode tokens per second
     end-to-end and transformer-stack-only, vision/audio encoder time, peak
     RSS and peak accelerator memory, init time), prints a Markdown report with
     the median of the runs per scenario (every value read from the run
     logs), writes report.md, results.json and the raw logs to --output-dir,
     and deletes the per-run directory on the phone (also on failure or
     Ctrl-C) unless --keep-device-files is given; the base directory too, but
     only if this run created it and it is empty.

Standard library only; needs ``adb`` on PATH and a phone with USB debugging,
or a remote phone whose adb address is ``localhost:<port>`` (Developer Device
Platform).

Exit codes
----------
0 success                    4 bundle/phone SoC mismatch
2 bad arguments or bundle    5 runtime binaries unavailable
3 adb/device problem         6 a run failed on the phone, or its output had
                               no results this script can parse
"""

from __future__ import annotations

import argparse
import base64
import datetime
import functools
import hashlib
import http.client
import json
import os
import pathlib
import re
import shlex
import shutil
import signal
import statistics
import subprocess
import sys
import tempfile
import time
import types
from typing import Any
import urllib.error
import urllib.request

# The sibling inspect_litertlm.py reads the bundle; never write __pycache__
# into the skill folder.
sys.dont_write_bytecode = True
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import inspect_litertlm  # pylint: disable=g-import-not-at-top,wrong-import-position

SKILL_DIR = pathlib.Path(__file__).resolve().parent.parent
VERSIONS_FILE = SKILL_DIR / "assets" / "versions.json"
BUCKET = (
    "https://storage.googleapis.com/litert/litert_lm/binaries/android_arm64"
)
RUNNER_NAME = "litert_lm_advanced_main"
DISPATCH_NAME = "libLiteRtDispatch_GoogleTensor.so"
DEFAULT_DEVICE_DIR = "/data/local/tmp/litert_lm_benchmark"
# Same cache root as benchmark_on_device.py, in its own litert-lm/ folder.
CACHE_DIR = pathlib.Path(
    os.environ.get(
        "LITERT_GOOGLE_TENSOR_CACHE",
        pathlib.Path.home() / ".cache" / "litert-google-tensor",
    )
) / "litert-lm"
SOC_PROP_TO_TARGET = types.MappingProxyType(
    {"tensor g5": "Tensor_G5", "tensor g6": "Tensor_G6"})
THERMAL_LABELS = types.MappingProxyType({
    0: "none", 1: "light", 2: "moderate", 3: "severe", 4: "critical",
    5: "emergency", 6: "shutdown",
})
DEFAULT_IMAGE_PROMPT = "Describe this image in detail."
DEFAULT_AUDIO_PROMPT = "Transcribe this audio."


class BenchmarkError(Exception):
  """An error that ends the run with a documented exit code."""

  def __init__(self, code: int, message: str):
    """Initializes the error.

    Args:
      code: The exit code (see the module docstring).
      message: What went wrong and how to fix it.
    """
    super().__init__(message)
    self.code = code


# --------------------------------------------------------------------------
# versions.json
# --------------------------------------------------------------------------
_FOLDER_NAME_RE = re.compile(r"[A-Za-z0-9._-]+")


def is_folder_name(value: object) -> bool:
  """Checks that ``value`` is one safe path segment.

  Release and channel names become both a bucket URL segment and a folder of
  the local download cache, so they must not be able to leave either.

  Args:
    value: A release or channel name from versions.json or --release.

  Returns:
    True for a non-empty name of letters, digits, '.', '_' and '-' that is
    not '.' or '..'; False otherwise (including non-strings).
  """
  return (
      isinstance(value, str)
      and bool(_FOLDER_NAME_RE.fullmatch(value))
      and value not in (".", "..")
  )


_SHA256_RE = re.compile(r"[0-9a-f]{64}")


def read_versions() -> tuple[dict[str, Any], str | None]:
  """Reads and checks assets/versions.json; never raises.

  The pinned release is only usable together with a SHA-256 for each runtime
  file, so a missing or malformed pin makes the whole pin unusable (a real
  run then stops with exit 5) instead of silently skipping verification.

  Returns:
    (the file's contents, None), or ({}, why it cannot be used).
  """
  try:
    data = json.loads(VERSIONS_FILE.read_text(encoding="utf-8"))
  except (OSError, ValueError) as e:
    return {}, f"cannot read {VERSIONS_FILE}: {e}"
  if not isinstance(data, dict):
    return {}, f"{VERSIONS_FILE}: not a JSON object"
  if not is_folder_name(data.get("litert_lm_release")):
    return {}, f"{VERSIONS_FILE}: 'litert_lm_release' must look like X.Y.Z"
  if not is_folder_name(data.get("litert_lm_channel")):
    return {}, (f"{VERSIONS_FILE}: 'litert_lm_channel' must be a bucket "
                "folder name")
  pins = data.get("litert_lm_sha256")
  for name in (RUNNER_NAME, DISPATCH_NAME):
    digest = pins.get(name) if isinstance(pins, dict) else None
    if not (isinstance(digest, str) and _SHA256_RE.fullmatch(digest)):
      return {}, (f"{VERSIONS_FILE}: 'litert_lm_sha256' needs a lower-case "
                  f"hex SHA-256 for {name}")
  return data, None


@functools.cache
def get_versions() -> tuple[dict[str, Any], str | None]:
  """read_versions(), read once on first use (not at import time)."""
  return read_versions()


def pinned_sha256(release: str, channel: str, name: str) -> str | None:
  """SHA-256 pinned in versions.json for ``name``, for the pinned release.

  Args:
    release: The release being downloaded.
    channel: The bucket channel being downloaded from.
    name: The runtime file name.

  Returns:
    The 64-hex digest for the pinned release and channel, or None for any
    other release or channel (those are checked against the bucket's md5).
  """
  versions, _ = get_versions()
  if not versions or (release, channel) != (
      versions["litert_lm_release"], versions["litert_lm_channel"]):
    return None
  return versions["litert_lm_sha256"][name]  # validated by read_versions()


# --------------------------------------------------------------------------
# adb
# --------------------------------------------------------------------------
class Adb:
  """Minimal adb wrapper bound to one serial."""

  def __init__(self, serial: str | None, dry_run: bool):
    """Finds adb on PATH.

    Args:
      serial: The device serial, or None for adb's default device.
      dry_run: Only print commands instead of running them.

    Raises:
      BenchmarkError: (exit 3) adb is not on PATH and this is not a dry run.
    """
    self.serial = serial
    self.dry_run = dry_run
    self.adb = shutil.which("adb")
    if not self.adb:
      if dry_run:
        # --dry-run only prints adb commands, so it works without adb.
        self.adb = "adb"
        return
      raise BenchmarkError(
          3,
          "adb not found on PATH. Install Android platform-tools: "
          "https://developer.android.com/tools/releases/platform-tools",
      )

  def cmd(self, *args: str) -> list[str]:
    """The adb command line for ``args``, bound to this serial."""
    return [self.adb] + (["-s", self.serial] if self.serial else []) + list(
        args
    )

  def run(
      self, *args: str, timeout: int = 120, check: bool = True
  ) -> subprocess.CompletedProcess[str]:
    """Runs ``adb [-s serial] <args>``; in dry-run mode only prints it."""
    cmd = self.cmd(*args)
    if self.dry_run:
      print("  [dry-run] " + " ".join(shlex.quote(c) for c in cmd))
      return subprocess.CompletedProcess(cmd, 0, "", "")
    try:
      proc = subprocess.run(
          cmd,
          text=True,
          errors="replace",
          timeout=timeout,
          stdout=subprocess.PIPE,
          stderr=subprocess.STDOUT,
          check=False,
      )
    except subprocess.TimeoutExpired as e:
      raise BenchmarkError(
          3, f"adb command timed out after {timeout}s: {' '.join(cmd)}"
      ) from e
    if check and proc.returncode != 0:
      raise BenchmarkError(
          3,
          f"adb command failed ({proc.returncode}): {' '.join(cmd)}\n"
          f"{(proc.stdout or '').strip()}",
      )
    return proc

  def shell(
      self, command: str, timeout: int = 120, check: bool = True
  ) -> subprocess.CompletedProcess[str]:
    """Runs ``adb shell <command>`` (see run())."""
    return self.run("shell", command, timeout=timeout, check=check)

  def getprop(self, name: str) -> str:
    """A system property of the phone, or "" in a dry run."""
    if self.dry_run:
      return ""
    return self.shell(f"getprop {name}", check=False).stdout.strip()


def list_devices(adb_path: str) -> list[tuple[str, str]]:
  """(serial, state) pairs from ``adb devices``."""
  try:
    out = subprocess.run(
        [adb_path, "devices"], text=True, capture_output=True, check=False,
        timeout=60,
    ).stdout
  except subprocess.TimeoutExpired as e:
    raise BenchmarkError(3, "`adb devices` did not answer in 60 s") from e
  devices = []
  for line in out.splitlines()[1:]:
    parts = line.split()
    if len(parts) >= 2:
      devices.append((parts[0], parts[1]))
  return devices


def _phone_target(adb_path: str, serial: str) -> tuple[str, str | None]:
  """(model name, Tensor target or None) of one ready phone."""
  def prop(name: str) -> str:
    try:
      return subprocess.run(
          [adb_path, "-s", serial, "shell", "getprop", name], text=True,
          capture_output=True, check=False, timeout=30,
      ).stdout.strip()
    except subprocess.TimeoutExpired:
      return ""
  return prop("ro.product.model") or "?", SOC_PROP_TO_TARGET.get(
      prop("ro.soc.model").lower())


_NOT_READY_HELP = types.MappingProxyType({
    "unauthorized": "accept the USB-debugging prompt on the phone",
    "offline": "re-plug the cable, or restart the remote phone's connection "
               "forwarder",
    "no": "allow USB debugging on the phone",
})


def pick_device(serial: str | None, want: list[str]) -> str:
  """Returns the adb serial of the phone to benchmark on.

  USB phones and remote phones (``localhost:<port>``, Developer Device
  Platform) are handled the same way.

  Args:
    serial: The --serial value, or None.
    want: The Tensor targets the bundle is compiled for (e.g. ["Tensor_G6"]).

  Returns:
    ``serial`` if it is ready, else the only ready phone, else the only ready
    phone whose SoC is in ``want``.

  Raises:
    BenchmarkError: (exit 3) adb is missing, the phone is not ready or not
      found, or several phones are ready and none or more than one matches.
  """
  adb_path = shutil.which("adb")
  if not adb_path:
    raise BenchmarkError(
        3, "adb not found on PATH. Install Android platform-tools: "
        "https://developer.android.com/tools/releases/platform-tools"
    )
  devices = list_devices(adb_path)
  if serial:
    for s, state in devices:
      if s == serial:
        if state != "device":
          hint = _NOT_READY_HELP.get(state, "check the connection")
          raise BenchmarkError(3, f"device {serial} is '{state}': {hint}.")
        return serial
    raise BenchmarkError(
        3,
        f"device {serial} not found in `adb devices`. USB: re-plug and "
        "accept the prompt. Remote phone (localhost:<port>): check that the "
        "session is active and its connection forwarder is running.",
    )
  ready = [s for s, st in devices if st == "device"]
  not_ready = [(s, st) for s, st in devices if st != "device"]
  if not ready:
    detail = "".join(
        f" {s} is '{st}' ({_NOT_READY_HELP.get(st, 'check the connection')})."
        for s, st in not_ready
    )
    raise BenchmarkError(
        3,
        "no ready adb device." + detail + " Connect a Pixel 10 or Pixel 11 "
        "with USB debugging on, or reserve a remote one "
        "(references/remote-devices-ddp.md) and pass --serial "
        "localhost:<port>.",
    )
  if len(ready) == 1:
    return ready[0]
  found = [(s, *_phone_target(adb_path, s)) for s in ready]
  matching = [s for s, _, t in found if t and t in want]
  listing = ", ".join(f"{s} ({m}, {t or 'not Tensor G5/G6'})"
                      for s, m, t in found)
  if len(matching) == 1:
    print(f"Several phones connected ({listing}); using {matching[0]}, the "
          "only one matching the bundle's SoC.")
    return matching[0]
  raise BenchmarkError(
      3, f"more than one phone connected ({listing}); pass --serial with "
      "the one to use."
  )


_THERMAL_STATUS_RE = re.compile(r"Thermal Status:\s*(\d+)")
_THERMAL_NPU_RE = re.compile(
    r"Temperature\{mValue=(-?[\d.]+), mType=9, mName=([^,}]+)"
)


def read_thermal(adb: Adb) -> dict[str, Any]:
  """Best-effort ``dumpsys thermalservice`` snapshot (never raises)."""
  info = {"status": None, "label": "unavailable", "npu_c": None}
  if adb.dry_run:
    return info
  try:
    out = adb.shell("dumpsys thermalservice", check=False, timeout=30).stdout
  except BenchmarkError:
    return info
  m = _THERMAL_STATUS_RE.search(out or "")
  if m:
    info["status"] = int(m.group(1))
    info["label"] = THERMAL_LABELS.get(info["status"], "unknown")
  m = _THERMAL_NPU_RE.search(out or "")
  if m:
    info["npu_c"] = float(m.group(1))
  return info


def thermal_text(t: dict[str, Any]) -> str:
  """One-line form of read_thermal()'s result for the report."""
  if t["status"] is None:
    return "unavailable"
  text = f"status {t['status']} ({t['label']})"
  if t["npu_c"] is not None:
    text += f", TPU {t['npu_c']:.1f} C"
  return text


# --------------------------------------------------------------------------
# Runtime binaries
# --------------------------------------------------------------------------
def _sha256(path: pathlib.Path) -> str:
  h = hashlib.sha256()
  with open(path, "rb") as f:
    for chunk in iter(lambda: f.read(1 << 20), b""):
      h.update(chunk)
  return h.hexdigest()


def _hex_md5(digest: str | None) -> str | None:
  """Hex form of an md5 that may be base64 (as GCS sends it) or hex."""
  if not digest or re.fullmatch(r"[0-9a-f]{32}", digest):
    return digest
  try:
    return base64.b64decode(digest + "==").hex()
  except ValueError:
    return digest


def _gcs_md5(headers) -> str | None:
  """Hex md5 from GCS ``x-goog-hash`` (the bucket sends it base64)."""
  for value in headers.get_all("x-goog-hash") or []:
    for part in value.split(","):
      name, sep, digest = part.strip().partition("=")
      if sep and name.lower() == "md5":
        return _hex_md5(digest)
  return None


def _read_meta(meta_path: pathlib.Path) -> dict[str, Any] | None:
  """The cache metadata dict, or None if missing, unreadable or not a dict."""
  try:
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
  except (OSError, ValueError):
    return None
  return meta if isinstance(meta, dict) else None


def _cache_problem(cached: pathlib.Path, meta: dict[str, Any] | None,
                   url: str, expected_sha256: str | None) -> str | None:
  """Why a cached runtime file cannot be reused, or None if it can."""
  if meta is None:
    return "its download record is missing or unreadable"
  if meta.get("url") != url:
    return f"it came from {meta.get('url')}"
  if meta.get("size_bytes") != cached.stat().st_size:
    return "its size changed since the download"
  if not expected_sha256 and not meta.get("gcs_md5"):
    return "it was never verified against a digest"
  if _sha256(cached) != (expected_sha256 or meta.get("sha256")):
    return ("its sha256 does not match versions.json" if expected_sha256
            else "its sha256 changed since the download")
  return None


def _fetch(url: str, folder: pathlib.Path, prefix: str,
           manual_flag: str) -> tuple[pathlib.Path, str, str, Any]:
  """Streams ``url`` into a new temporary file in ``folder``.

  Each run gets its own temporary file, so two runs sharing a cold cache do
  not overwrite each other, and both digests are computed while streaming.

  Args:
    url: The file to download.
    folder: Where the temporary file goes (the cache folder).
    prefix: Temporary file name prefix (the final file name).
    manual_flag: The flag that takes a local copy instead (for messages).

  Returns:
    (temporary file, hex sha256, hex md5, response headers).

  Raises:
    BenchmarkError: (exit 5) the download failed; nothing is left behind.
  """
  sha, md5 = hashlib.sha256(), hashlib.md5()
  with tempfile.NamedTemporaryFile(
      dir=folder, prefix=prefix + ".", suffix=".part", delete=False) as f:
    part = pathlib.Path(f.name)
    try:
      with urllib.request.urlopen(url, timeout=300) as resp:
        for chunk in iter(lambda: resp.read(1 << 20), b""):
          sha.update(chunk)
          md5.update(chunk)
          f.write(chunk)
        headers = resp.headers
    except (urllib.error.URLError, http.client.HTTPException, OSError) as e:
      f.close()
      part.unlink(missing_ok=True)
      raise BenchmarkError(
          5,
          f"download failed ({e!r}). Download {url} yourself and pass "
          f"{manual_flag} <file>.",
      ) from e
  return part, sha.hexdigest(), md5.hexdigest(), headers


def cached_download(
    url: str, release: str, refresh: bool, dry_run: bool, manual_flag: str,
    expected_sha256: str | None = None,
) -> tuple[pathlib.Path, str]:
  """Downloads ``url`` once into the cache; returns (path, provenance).

  The runtime files run on the user's phone, so their bytes are always
  checked: against ``expected_sha256`` (the digest pinned in versions.json
  for the pinned release) when given, otherwise against the md5 the bucket
  sends in ``x-goog-hash``. Without either, the file is refused. A cached
  copy is reused only if its record is intact (same URL and size, verified
  when downloaded) and its SHA-256 still matches; anything else is
  downloaded again.

  Args:
    url: Public bucket URL of the file.
    release: Release folder name, also the cache sub-folder.
    refresh: Download again even if a good cached copy exists.
    dry_run: Only print what would be downloaded.
    manual_flag: The flag that takes a local copy instead (for messages).
    expected_sha256: Pinned hex SHA-256, or None for an unpinned release.

  Returns:
    (local path, provenance text for the report).

  Raises:
    BenchmarkError: (exit 5) the download failed, or its bytes could not be
      verified or did not match.
  """
  cached = CACHE_DIR / release / url.rsplit("/", 1)[-1]
  meta_path = cached.with_name(cached.name + ".json")
  if cached.is_file() and not refresh:
    meta = _read_meta(meta_path)
    problem = _cache_problem(cached, meta, url, expected_sha256)
    if problem is None:
      verified = ("sha256 matches versions.json" if expected_sha256
                  else "sha256 unchanged since its verified download")
      return cached, (
          f"cached download of {url} (fetched {meta.get('fetched_at')}, md5 "
          f"{_hex_md5(meta.get('gcs_md5'))}, {verified})"
      )
    print(f"  cached {cached.name} not reused ({problem}); downloading again")
  if dry_run:
    pin = f", expected sha256 {expected_sha256}" if expected_sha256 else ""
    print(f"  [dry-run] would download {url} -> {cached}{pin}")
    return cached, f"would download {url}"
  cached.parent.mkdir(parents=True, exist_ok=True)
  print(f"Downloading {url} ...")
  part, sha256, md5, headers = _fetch(url, cached.parent, cached.name,
                                      manual_flag)
  gcs_md5 = _gcs_md5(headers)
  if expected_sha256:
    problem = (None if sha256 == expected_sha256 else
               f"sha256 {sha256}, versions.json pins {expected_sha256}")
    check = "sha256 matches versions.json"
  elif gcs_md5:
    problem = (None if md5 == gcs_md5 else
               f"md5 {md5}, the bucket reports {gcs_md5}")
    check = "md5 matches the bucket's x-goog-hash (release not pinned)"
  else:
    problem = ("no pinned digest for this release and no md5 from the "
               "server to check it against")
    check = None
  if problem:
    part.unlink(missing_ok=True)
    raise BenchmarkError(
        5,
        f"{url} could not be verified ({problem}); nothing was kept or "
        "pushed. If the release was re-uploaded, wait for the skill to "
        "update its pin, or verify a copy yourself and pass "
        f"{manual_flag} <file> (troubleshooting.md, \"LiteRT-LM bundles\").",
    )
  part.replace(cached)
  cached.chmod(0o755)
  meta = {
      "url": url,
      "fetched_at": datetime.datetime.now(datetime.timezone.utc).strftime(
          "%Y-%m-%d %H:%M:%S UTC"
      ),
      "size_bytes": cached.stat().st_size,
      "sha256": sha256,
      "gcs_md5": gcs_md5,
  }
  try:
    meta_path.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
  except OSError as e:
    print(f"WARNING: could not write {meta_path} ({e}); the next run will "
          "download the file again.", file=sys.stderr)
  return cached, (
      f"downloaded from {url} (fetched {meta['fetched_at']}, md5 "
      f"{meta['gcs_md5']}, {check})"
  )


def resolve_binaries(args: argparse.Namespace) -> dict[str, Any]:
  """Local paths and provenance of the runner and the dispatch library.

  Args:
    args: The parsed command line (--release, --runner-bin, --dispatch-lib,
      --refresh-binary, --dry-run).

  Returns:
    {"release", "user_provided", RUNNER_NAME: (path, provenance),
    DISPATCH_NAME: (path, provenance)}.

  Raises:
    BenchmarkError: a local file is missing (exit 2), or no release is
      pinned or a download fails or cannot be verified (exit 5).
  """
  versions, versions_error = get_versions()
  release = args.release or (versions.get("litert_lm_release") if versions
                             else None)
  channel = (versions.get("litert_lm_channel", "stable") if versions
             else "stable")
  out: dict[str, Any] = {"release": release, "user_provided": False}
  for name, flag, attr in (
      (RUNNER_NAME, "--runner-bin", "runner_bin"),
      (DISPATCH_NAME, "--dispatch-lib", "dispatch_lib"),
  ):
    local = getattr(args, attr)
    if local:
      p = pathlib.Path(local).expanduser()
      if not p.is_file():
        raise BenchmarkError(2, f"{flag} {p}: no such file")
      out[name] = (p, f"user-provided: {p}")
      out["user_provided"] = True
      continue
    if not release:
      if args.dry_run:
        # Show the plan anyway; a real run needs a release (or local files).
        # Keep `release` unset so every file takes this branch.
        placeholder = "<release>"
        out["release"] = placeholder
        out[name] = (
            CACHE_DIR / placeholder / name,
            f"would download {BUCKET}/{channel}/{placeholder}/{name} "
            f"(no release: {versions_error})",
        )
        print(f"  [dry-run] no release pinned ({versions_error}); a real "
              f"run needs --release X.Y.Z or {flag}")
        continue
      raise BenchmarkError(
          5, f"no release to download ({versions_error}); pass --release "
          f"X.Y.Z or {flag}"
      )
    url = f"{BUCKET}/{channel}/{release}/{name}"
    out[name] = cached_download(
        url, release, args.refresh_binary, args.dry_run, flag,
        pinned_sha256(release, channel, name),
    )
  return out


# --------------------------------------------------------------------------
# Log parsing
# --------------------------------------------------------------------------
_NUM = r"(-?[\d.]+(?:e[+-]?\d+)?)"
_PATTERNS = types.MappingProxyType({
    "init_total_ms": re.compile(r"- Init Total:\s*" + _NUM + r"\s*ms"),
    "init_executor_ms": re.compile(r"- Init Executor:\s*" + _NUM + r"\s*ms"),
    "ttft_s": re.compile(r"Time to first token:\s*" + _NUM + r"\s*s"),
    "init_to_first_token_s": re.compile(
        r"Init to first token:\s*" + _NUM + r"\s*s"
    ),
    "prefill_e2e_tps": re.compile(
        r"\(e2e\) Prefill tokens per second:\s*" + _NUM
    ),
    "prefill_tso_tps": re.compile(
        r"\(TransformerStackOnly\) Prefill tokens per second:\s*" + _NUM
    ),
    "decode_e2e_tps": re.compile(
        r"\(e2e\) Decode tokens per second(?: \(avg\))?:\s*" + _NUM
    ),
    "decode_tso_tps": re.compile(
        r"\(TransformerStackOnly\) Decode tokens per second:\s*" + _NUM
    ),
    "prefill_tokens_npu": re.compile(r"\(e2e\) Prefill num tokens:\s*(\d+)"),
    "decode_tokens_npu": re.compile(r"\(e2e\) Decode num tokens:\s*(\d+)"),
    "prefill_total_us": re.compile(r"Total prefill latency \[us\]:\s*(\d+)"),
    "decode_total_us": re.compile(r"Total decode latency \[us\]:\s*(\d+)"),
    "peak_rss_mb": re.compile(r"Peak system ram usage:\s*" + _NUM + r"\s*MB"),
    "peak_private_mb": re.compile(
        r"Peak private footprint:\s*" + _NUM + r"\s*MB"
    ),
    "peak_accel_mb": re.compile(
        r"Peak accelerator memory usage:\s*" + _NUM + r"\s*MB"
    ),
})
_PREFILL_TURN_RE = re.compile(
    r"Prefill Turn \d+: Processed (\d+) tokens in ([^ ]+) duration"
)
_DECODE_TURN_RE = re.compile(
    r"Decode Turn \d+: Processed (\d+) tokens in ([^ ]+) duration"
)
_PREFILL_SPEED_RE = re.compile(r"Prefill Speed:\s*" + _NUM + r" tokens/sec")
_DECODE_SPEED_RE = re.compile(r"Decode Speed:\s*" + _NUM + r" tokens/sec")
_MARK_RE = re.compile(r"^\s+- (\w+): (\S+)\s*$", re.M)
_BREAKDOWN_RE = re.compile(
    r"Total (prefill|decode) ([\w ]+?) latency \[us\]:\s*(\d+) \(([\d.]+)%\)"
)
_DELEGATE_RE = re.compile(
    r"Replacing (\d+) out of (\d+) node\(s\) with delegate \(DispatchDelegate\)"
)
_ACCEL_BREAKDOWN_RE = re.compile(
    r"Peak accelerator memory usage breakdown:\s*(.+)"
)
_EXIT_RE = re.compile(r"LITERT_LM_EXIT_CODE=(\d+)")
_DURATION_RE = re.compile(r"(-?[\d.]+)(h|ms|us|µs|ns|m|s)")
_DURATION_UNITS = types.MappingProxyType({
    "h": 3600.0, "m": 60.0, "s": 1.0, "ms": 1e-3, "us": 1e-6, "µs": 1e-6,
    "ns": 1e-9,
})


def parse_duration_s(text: str) -> float | None:
  """Seconds from an absl::Duration string such as 1.84s or 1m2.5s.

  Args:
    text: The duration as the runner prints it.

  Returns:
    The duration in seconds, or None if ``text`` is not a duration.
  """
  parts = _DURATION_RE.findall(text)
  if not parts or "".join(a + b for a, b in parts) != text.strip():
    return None
  return sum(float(v) * _DURATION_UNITS[u] for v, u in parts)


def _last(pattern: re.Pattern[str], text: str) -> float | None:
  found = pattern.findall(text)
  return float(found[-1]) if found else None


def parse_run_log(text: str) -> dict[str, Any]:
  """Parses one litert_lm_advanced_main log; missing values are None."""
  r: dict[str, Any] = {k: _last(p, text) for k, p in _PATTERNS.items()}
  # BenchmarkInfo speeds (always printed with --benchmark); used when the
  # NPU stats block is missing (no --enable_npu_debug_logging, or CPU/GPU).
  pre = _PREFILL_TURN_RE.findall(text)
  dec = _DECODE_TURN_RE.findall(text)
  r["prefill_turns"] = [
      {"tokens": int(n), "seconds": parse_duration_s(d)} for n, d in pre
  ]
  r["decode_turns"] = [
      {"tokens": int(n), "seconds": parse_duration_s(d)} for n, d in dec
  ]
  r["prefill_speed_tps"] = _last(_PREFILL_SPEED_RE, text)
  r["decode_speed_tps"] = _last(_DECODE_SPEED_RE, text)
  r["prefill_tokens"] = sum(t["tokens"] for t in r["prefill_turns"]) or None
  r["decode_tokens"] = sum(t["tokens"] for t in r["decode_turns"]) or None
  marks = {}
  block = text.split("Mark Durations", 1)
  if len(block) == 2:
    for name, dur in _MARK_RE.findall(block[1].split("----", 1)[0]):
      s = parse_duration_s(dur)
      if s is not None:
        marks[name] = s
  r["marks_s"] = marks
  r["vision_s"] = marks.get("vision_executor")
  r["audio_s"] = marks.get("audio_executor")
  r["breakdown_us"] = {
      f"{phase} {name.strip()}": int(us)
      for phase, name, us, _ in _BREAKDOWN_RE.findall(text)
  }
  m = _DELEGATE_RE.findall(text)
  r["npu_delegated_nodes"] = [f"{a} of {b}" for a, b in m]
  m = _ACCEL_BREAKDOWN_RE.findall(text)
  r["peak_accel_breakdown"] = m[-1].strip() if m else None
  m = _EXIT_RE.findall(text)
  r["exit_code"] = int(m[-1]) if m else None
  r["npu_stats"] = r["prefill_tso_tps"] is not None
  if r["prefill_e2e_tps"] is None:
    r["prefill_e2e_tps"] = r["prefill_speed_tps"]
  if r["decode_e2e_tps"] is None:
    r["decode_e2e_tps"] = r["decode_speed_tps"]
  return r


_BENIGN = (
    # Bundles without vision/audio parts, or without optional sections.
    "not found for backend constraints",
    "not found for prefer activation type",
    "Section not found:",
    # Audio front end set-up, printed even for text-only runs.
    "in mel-frequency design",
    # The NPU executor has no per-op profiler; the stats block replaces it.
    "GetProfileSummary not implemented",
    "Source Location Trace",
    "llm_executor_base.h",
    "No quantization for logits",
    "returned contradictory buffer requirements",
    # The generic NPU accelerator is not registered; the model runs through
    # the Google Tensor DispatchDelegate instead (checked separately: a run
    # with --backend npu and no DispatchDelegate node fails).
    "NPU accelerator could not be loaded and registered",
    # The NPU runtime's command queue handling (informational).
    "FmqOverflowHandler",
    # Reported as its own header line (see _PERF_MODE_RE).
    "Skipped applying edgetpu_performance_mode",
)
# The phone's system NPU runtime is too old for the requested TPU
# performance mode; latency can then be higher than on newer system software.
_PERF_MODE_RE = re.compile(r"Skipped applying edgetpu_performance_mode")
_GLOG_PREFIX_RE = re.compile(r"^[IWEF]\d{4} [\d:.]+\s+\d+\s+")
_SEVERITY_RE = re.compile(r"^(?:[EF]\d{4} |ERROR: |FATAL|.*Check failed)")
_WARN_RE = re.compile(r"^(?:W\d{4} |WARNING: )")


def check_log(text: str) -> dict[str, Any]:
  """Counts benign and unexpected WARNING/ERROR lines of one run log."""
  errors, warnings, benign = [], [], 0
  seen = set()
  for line in text.splitlines():
    s = line.strip()
    if not s:
      continue
    is_err = bool(_SEVERITY_RE.match(s))
    is_warn = bool(_WARN_RE.match(s))
    if not (is_err or is_warn):
      continue
    if any(b in s for b in _BENIGN):
      benign += 1
      continue
    key = _GLOG_PREFIX_RE.sub("", s)
    if key in seen:
      continue
    seen.add(key)
    (errors if is_err else warnings).append(s[:300])
  return {
      "errors": errors[:30],
      "warnings": warnings[:30],
      "benign": benign,
      "perf_mode_skipped": bool(_PERF_MODE_RE.search(text)),
  }


# --------------------------------------------------------------------------
# Scenarios and runs
# --------------------------------------------------------------------------
def build_scenarios(args: argparse.Namespace,
                    info: dict[str, Any]) -> list[dict[str, Any]]:
  """The text/image/audio scenarios to run, checked against the bundle.

  Args:
    args: The parsed command line.
    info: inspect_litertlm.summarize() of the bundle.

  Returns:
    One dict per scenario: id, title, kind, and for image/audio the input
    file, its name on the phone and the prompt.

  Raises:
    BenchmarkError: (exit 2) nothing to run, a missing input file, or an
      input the bundle has no encoder for.
  """
  scen = []
  if not args.no_text:
    scen.append({
        "id": "text",
        "title": (
            f"Text (prefill {args.prefill_tokens} / decode "
            f"{args.decode_tokens} tokens)"
        ),
        "kind": "text",
    })
  if args.image:
    if not info["vision"]:
      raise BenchmarkError(
          2, "--image given, but the bundle has no vision encoder "
          f"(modalities: {', '.join(info['modalities'])})."
      )
    scen.append({
        "id": "image", "title": "Text + image", "kind": "image",
        "file": pathlib.Path(args.image).expanduser(),
        "prompt": args.image_prompt,
    })
  if args.audio:
    if not info["audio"]:
      raise BenchmarkError(
          2, "--audio given, but the bundle has no audio encoder "
          f"(modalities: {', '.join(info['modalities'])})."
      )
    scen.append({
        "id": "audio", "title": "Text + audio", "kind": "audio",
        "file": pathlib.Path(args.audio).expanduser(),
        "prompt": args.audio_prompt,
    })
  if not scen:
    raise BenchmarkError(2, "nothing to run: --no-text without --image/--audio")
  for s in scen:
    if "file" in s:
      if not s["file"].is_file():
        raise BenchmarkError(2, f"--{s['kind']} {s['file']}: no such file")
      s["remote_name"] = remote_input_name(s["kind"], s["file"])
  return scen


def remote_input_name(kind: str, path: pathlib.Path) -> str:
  """Name of an image/audio input on the phone, safe inside a prompt tag.

  The runner finds media in the prompt with ``[image:<path>]`` and stops the
  path at whitespace or ``]``, so a user's file name such as ``my photo.jpg``
  would silently turn the run into a text-only one. The pushed copy therefore
  gets a fixed name that keeps only a plain extension.

  Args:
    kind: "image" or "audio".
    path: The user's input file on the host.

  Returns:
    For example ``input_image.jpg`` or ``input_audio.wav``.
  """
  suffix = re.sub(r"[^A-Za-z0-9]", "", path.suffix)[:8]
  return f"input_{kind}" + (f".{suffix.lower()}" if suffix else "")


def runner_flags(args: argparse.Namespace, scen: dict[str, Any],
                 backends: dict[str, str | None], dev_dir: str,
                 dev_model: str) -> list[str]:
  """litert_lm_advanced_main flags for one scenario.

  Args:
    args: The parsed command line.
    scen: One scenario from build_scenarios().
    backends: The backend, vision_backend and audio_backend to use.
    dev_dir: This run's folder on the phone.
    dev_model: The bundle's path on the phone.

  Returns:
    The runner flags, unquoted.
  """
  f = [
      f"--model_path={dev_model}",
      f"--backend={backends['backend']}",
      f"--litert_dispatch_lib_dir={dev_dir}",
      "--benchmark=true",
      "--report_peak_memory_footprint=true",
  ]
  if backends["backend"] == "npu" and not args.no_npu_stats:
    f.append("--enable_npu_debug_logging=true")
  if scen["kind"] == "text":
    f += [
        f"--benchmark_prefill_tokens={args.prefill_tokens}",
        f"--benchmark_decode_tokens={args.decode_tokens}",
    ]
  else:
    remote = f"{dev_dir}/{scen['remote_name']}"
    tag = "image" if scen["kind"] == "image" else "audio"
    prompt = f"[{tag}:{remote}] {scen['prompt']}"
    f.append(f"--input_prompt={prompt}")
    if scen["kind"] == "image":
      f.append(f"--vision_backend={backends['vision_backend']}")
    else:
      f.append(f"--audio_backend={backends['audio_backend']}")
    if args.max_output_tokens > 0:
      f.append(f"--max_output_tokens={args.max_output_tokens}")
  if args.max_num_tokens:
    f.append(f"--max_num_tokens={args.max_num_tokens}")
  f += args.extra_arg or []
  return f


def shell_command(args: argparse.Namespace, dev_dir: str,
                  flags: list[str]) -> str:
  """The quoted ``adb shell`` command that runs the runner once.

  Args:
    args: The parsed command line (--taskset).
    dev_dir: This run's folder on the phone.
    flags: The runner flags from runner_flags().

  Returns:
    A shell command that prints LITERT_LM_EXIT_CODE=<code> at the end.
  """
  prefix = f"taskset {args.taskset} " if args.taskset else ""
  return (
      f"cd {shlex.quote(dev_dir)} && LD_LIBRARY_PATH={shlex.quote(dev_dir)} "
      f"{prefix}./{RUNNER_NAME} "
      + " ".join(shlex.quote(x) for x in flags)
      + "; echo LITERT_LM_EXIT_CODE=$?"
  )


_ERE_SPECIAL_RE = re.compile(r"[.\\^$*+?()\[\]{}|]")


def stop_runner(adb: Adb, dev_dir: str) -> None:
  """Stops this run's runner on the phone, if one is still running.

  The runner starts as ./litert_lm_advanced_main, so match its unique
  dispatch-dir flag instead; the [l] keeps the pattern from matching this
  pkill's own shell. Other processes on the phone are never touched.

  Args:
    adb: The adb wrapper for the phone.
    dev_dir: This run's folder on the phone.
  """
  # pkill -f takes an extended regular expression: escape the folder so
  # characters such as '+', '(' or '|' match literally and can never widen
  # the pattern to other processes.
  escaped = _ERE_SPECIAL_RE.sub(r"\\\g<0>", dev_dir)
  pattern = "[l]itert_dispatch_lib_dir=" + escaped
  adb.shell("pkill -f " + shlex.quote(pattern), check=False, timeout=30)


def run_once(adb: Adb, command: str, timeout: int, dev_dir: str) -> str:
  """Runs one benchmark process on the phone; returns its full log."""
  try:
    proc = adb.shell(command, timeout=timeout, check=False)
  except BenchmarkError as e:
    stop_runner(adb, dev_dir)  # adb gave up waiting
    raise BenchmarkError(
        6, f"{e} (increase --timeout for long runs or large bundles)"
    ) from e
  out = proc.stdout or ""
  if proc.returncode != 0 and not _EXIT_RE.search(out):
    # adb itself failed: the phone or its connection went away mid-run.
    state = dict(list_devices(adb.adb)).get(adb.serial, "missing")
    raise BenchmarkError(
        3,
        f"lost the connection to {adb.serial} during a run (adb exit "
        f"{proc.returncode}, device now '{state}'). USB: check the cable and "
        "keep the phone awake. Remote phone: check that the session is still "
        "active and its forwarder is running, then rerun.",
    )
  return out


# --------------------------------------------------------------------------
# Report
# --------------------------------------------------------------------------
_REPORT_KEYS = (
    "prefill_e2e_tps", "prefill_tso_tps", "decode_e2e_tps", "decode_tso_tps",
    "ttft_s", "vision_s", "audio_s", "init_to_first_token_s", "init_total_ms",
    "peak_accel_mb", "peak_rss_mb", "peak_private_mb", "prefill_tokens",
    "decode_tokens",
)


def median_of(runs: list[dict[str, Any]], key: str) -> float | None:
  """Median of ``key`` over the runs that report it, or None."""
  vals = [r[key] for r in runs if r.get(key) is not None]
  return statistics.median(vals) if vals else None


def fmt_num(v: float | int | None, digits: int = 2) -> str:
  """A report cell: the value with ``digits`` decimals, or "-" if missing."""
  if v is None:
    return "-"
  if isinstance(v, float) and v.is_integer() and digits == 0:
    return str(int(v))
  return f"{v:.{digits}f}"


def fmt_pair(a: float | int | None, b: float | int | None,
             digits: int = 2) -> str:
  """Two report values as "a / b"."""
  return f"{fmt_num(a, digits)} / {fmt_num(b, digits)}"


def fmt_ttft(m: dict[str, Any]) -> str:
  """TTFT cell: the TTFT plus "(+Xs)" vision or audio encoder time."""
  cell = fmt_num(m["ttft_s"])
  extra = m.get("vision_s") if m.get("vision_s") is not None else m.get(
      "audio_s")
  if extra is not None:
    cell += f" (+{extra:.2f}s)"
  return cell


def build_report(ctx: dict[str, Any]) -> str:
  """The Markdown report; every value comes from ``ctx`` (device and logs)."""
  lines = []
  d = ctx["device"]
  lines.append(
      f"**Device:** {d['model']} (serial {d['serial']}), SoC {d['soc']}, "
      f"Android {d['android']}, build {d['build']}  "
  )
  info = ctx["bundle"]
  lines.append(
      f"**Bundle:** {pathlib.Path(info['path']).name} "
      f"({inspect_litertlm.fmt_size(info['size'])}), {info['status']}; "
      f"modalities {', '.join(info['modalities'])}  "
  )
  b = ctx["backends"]
  lines.append(
      "**Backends:** main " + b["backend"]
      + (f", vision {b['vision_backend']}" if b.get("vision_backend") else "")
      + (f", audio {b['audio_backend']}" if b.get("audio_backend") else "")
      + "  "
  )
  rt = ctx["runtime"]
  lines.append(
      f"**Runtime:** LiteRT-LM {rt['release'] or 'user-provided'} "
      f"({RUNNER_NAME}: {rt['runner']}; {DISPATCH_NAME}: {rt['dispatch']})  "
  )
  lines.append(
      f"**Protocol:** {ctx['runs']} run(s) per scenario, separate processes, "
      f"{ctx['cooldown']} s cooldown"
      + (f", taskset {ctx['taskset']}" if ctx["taskset"]
         else ", no CPU pinning")
      + "; values are the median of the runs  "
  )
  lines.append(f"**Thermal before first run:** {ctx['thermal_start']}  ")
  if ctx["log_check"].get("perf_mode_skipped"):
    lines.append(
        "**TPU performance mode:** not applied by this phone's system "
        "software (latency can be higher than on phones with newer system "
        "software)  "
    )
  lines.append("")
  lines.append(
      "| Scenario | Prefill E2E / TSO (tok/s) | Decode E2E / TSO (tok/s) | "
      "TTFT (+Vision/Audio) (s) | Peak NPU / RSS (MB) |"
  )
  lines.append("|---|---|---|---|---|")
  for s in ctx["scenarios"]:
    m = s["median"]
    lines.append(
        f"| {s['title']} | "
        f"{fmt_pair(m['prefill_e2e_tps'], m['prefill_tso_tps'])}"
        f" | {fmt_pair(m['decode_e2e_tps'], m['decode_tso_tps'])} | "
        f"{fmt_ttft(m)} | {fmt_pair(m['peak_accel_mb'], m['peak_rss_mb'])} |"
    )
  lines.append("")
  lines.append("Per run:")
  lines.append("")
  lines.append(
      "| Scenario | Run | Thermal before | Prefill E2E / TSO | Decode E2E / "
      "TSO | TTFT (s) | Vision / Audio (s) | Init (ms) | Peak NPU / RSS (MB)"
      " | Tokens prefill / decode |"
  )
  lines.append("|---|---|---|---|---|---|---|---|---|---|")
  for s in ctx["scenarios"]:
    for i, r in enumerate(s["runs"], 1):
      lines.append(
          f"| {s['id']} | {i} | {r['thermal']} | "
          f"{fmt_pair(r['prefill_e2e_tps'], r['prefill_tso_tps'])} | "
          f"{fmt_pair(r['decode_e2e_tps'], r['decode_tso_tps'])} | "
          f"{fmt_num(r['ttft_s'])} | {fmt_pair(r['vision_s'], r['audio_s'])} | "
          f"{fmt_num(r['init_total_ms'])} | "
          f"{fmt_pair(r['peak_accel_mb'], r['peak_rss_mb'])} | "
          f"{fmt_num(r['prefill_tokens'], 0)} / "
          f"{fmt_num(r['decode_tokens'], 0)} |"
      )
  first = None
  for s in ctx["scenarios"]:
    first = next((r for r in s["runs"] if r["breakdown_us"]), None)
    if first:
      break
  if first:
    lines.append("")
    lines.append(
        "Where the time goes (first run with an NPU stats block; "
        "`llm inference` is the transformer stack on the NPU, the rest runs "
        "on the CPU or around the NPU call):"
    )
    lines.append("")
    lines.append("| Stage | Time (ms) | Share of the phase |")
    lines.append("|---|---|---|")
    for k, us in first["breakdown_us"].items():
      total = first.get(
          "prefill_total_us" if k.startswith("prefill") else "decode_total_us"
      )
      share = f"{100.0 * us / total:.1f}%" if total else "-"
      lines.append(f"| {k} | {us / 1000:.1f} | {share} |")
  lines.append("")
  chk = ctx["log_check"]
  lines.append(
      f"**Log check:** {chk['errors']} unexpected ERROR line(s), "
      f"{chk['warnings']} unexpected WARNING line(s), {chk['benign']} "
      "known-benign line(s) across all runs"
  )
  if ctx["unexpected"]:
    lines.append("")
    lines.append(
        "Unexpected log lines (first ones; full logs in --output-dir):"
    )
    for x in ctx["unexpected"][:8]:
      lines.append(f"- `{x}`")
  lines.append("")
  lines.append(f"**Logs:** {ctx['output_dir']}")
  return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------
def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
  """Parses and checks the command line.

  Args:
    argv: The arguments (default: sys.argv[1:]).

  Returns:
    The checked arguments; invalid values exit through argparse (exit 2).
  """
  p = argparse.ArgumentParser(
      description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
  )
  p.add_argument("--model", required=True, help="Path to the .litertlm bundle.")
  p.add_argument(
      "--serial", help="adb serial (USB serial or localhost:<port>)."
  )
  p.add_argument("--prefill-tokens", type=int, default=1024,
                 help="Synthetic prefill tokens, text scenario (default 1024).")
  p.add_argument("--decode-tokens", type=int, default=256,
                 help="Synthetic decode tokens, text scenario (default 256).")
  p.add_argument("--no-text", action="store_true",
                 help="Skip the text scenario (run only --image/--audio).")
  p.add_argument("--image", help="Image file for the text + image scenario.")
  p.add_argument("--image-prompt", default=DEFAULT_IMAGE_PROMPT)
  p.add_argument("--audio", help="Audio file (.wav) for text + audio.")
  p.add_argument("--audio-prompt", default=DEFAULT_AUDIO_PROMPT)
  p.add_argument("--max-output-tokens", type=int, default=128,
                 help="Output limit for image/audio prompts (default 128; "
                 "0 = model default).")
  p.add_argument("--max-num-tokens", type=int, default=0,
                 help="KV-cache size (--max_num_tokens); 0 = bundle default.")
  p.add_argument("--runs", type=int, default=3,
                 help="Runs per scenario, separate processes (default 3).")
  p.add_argument("--cooldown", type=int, default=30,
                 help="Seconds to wait between runs (default 30).")
  p.add_argument("--taskset", help="CPU mask to pin the runner, e.g. 7c.")
  p.add_argument("--backend", choices=("npu", "gpu", "cpu"),
                 help="Main backend (default: npu for a Tensor build).")
  p.add_argument("--vision-backend", choices=("npu", "gpu", "cpu"))
  p.add_argument("--audio-backend", choices=("npu", "gpu", "cpu"))
  p.add_argument("--no-npu-stats", action="store_true",
                 help="Do not pass --enable_npu_debug_logging (no TSO "
                 "columns or breakdown).")
  p.add_argument("--extra-arg", action="append",
                 help="Extra flag for litert_lm_advanced_main (repeatable), "
                 "e.g. --extra-arg=--sampler_top_k=1.")
  p.add_argument("--release", help="LiteRT-LM release to download instead of "
                 "litert_lm_release in assets/versions.json.")
  p.add_argument("--runner-bin", help=f"Local {RUNNER_NAME} (android_arm64).")
  p.add_argument("--dispatch-lib", help=f"Local {DISPATCH_NAME}.")
  p.add_argument("--refresh-binary", action="store_true",
                 help="Download the runtime again even if cached.")
  p.add_argument("--allow-mismatch", action="store_true",
                 help="Run even if the bundle's SoC differs from the phone's "
                 "(it will fail; for diagnosing only).")
  p.add_argument("--device-dir", default=DEFAULT_DEVICE_DIR,
                 help=f"Base folder on the phone (default {DEFAULT_DEVICE_DIR})"
                 "; each run uses a new run-* subfolder.")
  p.add_argument("--keep-device-files", action="store_true",
                 help="Leave the run folder on the phone.")
  p.add_argument("--timeout", type=int, default=1200,
                 help="Seconds per run before giving up (default 1200).")
  p.add_argument("--output-dir", help="Where to write report.md, results.json "
                 "and logs (default ./litertlm_benchmark_<bundle>_<time>).")
  p.add_argument("--dry-run", action="store_true",
                 help="Print what would run; touch neither phone nor network.")
  args = p.parse_args(argv)
  if args.runs < 1 or args.cooldown < 0 or args.timeout < 30:
    p.error("--runs must be >= 1, --cooldown >= 0, --timeout >= 30")
  if args.prefill_tokens < 1 or args.decode_tokens < 1:
    p.error("--prefill-tokens and --decode-tokens must be >= 1")
  if args.taskset and not re.fullmatch(r"[0-9a-fA-F]+", args.taskset):
    p.error("--taskset must be a hex CPU mask such as 7c")
  if not args.device_dir.startswith("/") or not args.device_dir.strip("/"):
    p.error("--device-dir must be an absolute folder on the phone other than "
            "'/', such as /data/local/tmp/litert_lm_benchmark")
  if (args.image or args.audio) and re.search(r"[\s\]]", args.device_dir):
    p.error("--device-dir must not contain whitespace or ']' with --image or "
            "--audio: the runner reads media paths from the prompt and stops "
            "them at those characters")
  if args.release is not None and not is_folder_name(args.release):
    p.error("--release must be a release folder name such as 0.21.0 (no "
            "'/', '.' or '..')")
  return args


def _exit_on_signal(signum, frame):
  """Turns SIGTERM/SIGHUP into SystemExit so the phone clean-up still runs."""
  del frame  # Unused; required by the signal handler signature.
  raise SystemExit(128 + signum)


def inspect_bundle(bundle: pathlib.Path) -> dict[str, Any]:
  """Reads and summarizes the bundle; stops on problems no phone can fix.

  Args:
    bundle: The .litertlm file.

  Returns:
    inspect_litertlm.summarize() of the bundle, plus its "status" line.

  Raises:
    BenchmarkError: (exit 2) not a readable bundle, no prefill/decode model,
      or parts compiled for different SoCs.
  """
  try:
    info = inspect_litertlm.summarize(inspect_litertlm.read_bundle(bundle))
  except inspect_litertlm.BundleError as e:
    raise BenchmarkError(2, str(e)) from e
  _, info["status"] = inspect_litertlm.verdict(info, None)
  if not info["main"]:
    raise BenchmarkError(
        2, f"{bundle.name} has no prefill/decode model, so it is not an LLM "
        "bundle this skill can benchmark."
    )
  if info["main"]["other_npu"] and not info["main"]["tensor_compiled"]:
    raise BenchmarkError(
        2, f"{bundle.name} is built for another vendor's NPU (a LiteRT NPU "
        "build without a Google Tensor stamp); it runs neither on the Google "
        "Tensor NPU nor on the CPU/GPU. Use a Google Tensor build."
    )
  if len(info["target_socs"]) > 1:
    raise BenchmarkError(
        2, "parts of this bundle are compiled for different SoCs ("
        + ", ".join(info["target_socs"]) + "); a bundle runs on one Tensor "
        "SoC only. Rebuild it with every part compiled for one SoC."
    )
  return info


def plan_backends(
    args: argparse.Namespace, info: dict[str, Any],
    scenarios: list[dict[str, Any]],
) -> tuple[dict[str, str | None], list[tuple[str, str, dict[str, Any]]]]:
  """Backends to use and the bundle parts that will run on the NPU.

  Args:
    args: The parsed command line (--backend, --vision-backend, ...).
    info: The summarized bundle.
    scenarios: The scenarios that will run.

  Returns:
    (backends, npu_parts): each NPU part as (label, flag, part info); the
    vision/audio parts only when their scenario runs.

  Raises:
    BenchmarkError: (exit 2) a part asked to run on the NPU is not compiled
      for Google Tensor.
  """
  sug = info["suggested_backends"]
  backends = {
      "backend": args.backend or sug["backend"],
      "vision_backend": args.vision_backend or sug["vision_backend"],
      "audio_backend": args.audio_backend or sug["audio_backend"],
  }
  kinds = {sc["kind"] for sc in scenarios}
  npu_parts = []
  if backends["backend"] == "npu":
    npu_parts.append(("main model", "--backend", info["main"]))
  if "image" in kinds and backends["vision_backend"] == "npu":
    npu_parts.append(("vision encoder", "--vision-backend", info["vision"]))
  if "audio" in kinds and backends["audio_backend"] == "npu":
    npu_parts.append(("audio encoder", "--audio-backend", info["audio"]))
  for label, flag, part in npu_parts:
    if not part["soc"]:
      raise BenchmarkError(
          2, f"the bundle's {label} is not compiled for Google Tensor, so "
          f"it cannot run on the NPU; use {flag} cpu or gpu."
      )
  return backends, npu_parts


def connect_device(
    args: argparse.Namespace, npu_parts: list[tuple[str, str, dict[str, Any]]]
) -> tuple[Adb, dict[str, Any]]:
  """Picks the phone, reads its properties and checks it can run the bundle.

  Args:
    args: The parsed command line (--serial, --dry-run, --allow-mismatch).
    npu_parts: The bundle parts that will run on the NPU.

  Returns:
    (adb bound to the phone, device properties for the report).

  Raises:
    BenchmarkError: no usable phone (exit 3), or a phone whose SoC cannot
      run the bundle's NPU parts (exit 4).
  """
  wanted = set()
  for _, _, part in npu_parts:
    wanted.update(part["soc"])
  wanted_socs = sorted(wanted)
  if args.dry_run:
    serial = args.serial or "<serial>"
  else:
    serial = pick_device(args.serial, wanted_socs)
  adb = Adb(serial, args.dry_run)
  soc_prop = adb.getprop("ro.soc.model")
  phone_target = SOC_PROP_TO_TARGET.get(soc_prop.lower())
  device = {
      "serial": serial,
      "model": adb.getprop("ro.product.model") or "?",
      "soc": soc_prop or "?",
      "target": phone_target,
      "android": adb.getprop("ro.build.version.release") or "?",
      "build": adb.getprop("ro.build.id") or "?",
      "fingerprint": adb.getprop("ro.build.fingerprint") or "?",
      "abi": adb.getprop("ro.product.cpu.abi") or "?",
  }
  print(
      f"Device: {device['model']} ({serial}), SoC '{device['soc']}' -> "
      f"{phone_target}, Android {device['android']}, ABI {device['abi']}"
  )
  if args.dry_run:
    return adb, device
  if device["abi"] != "arm64-v8a":
    raise BenchmarkError(3, f"phone ABI is {device['abi']}, need arm64-v8a")
  if npu_parts and not phone_target:
    raise BenchmarkError(
        4, f"phone SoC '{soc_prop}' is not a Google Tensor G5 or G6; "
        "use a Pixel 10 or Pixel 11 family phone."
    )
  for label, _, part in npu_parts:
    if phone_target not in part["soc"] and not args.allow_mismatch:
      raise BenchmarkError(
          4, f"the bundle's {label} is compiled for "
          f"{', '.join(part['soc'])}, the phone is {phone_target}. A "
          "Tensor build runs only on its own SoC (Tensor_G5 = Pixel 10 "
          "family, Tensor_G6 = Pixel 11 family)."
      )
  return adb, device


def check_free_space(adb: Adb, device_dir: str, need: int) -> None:
  """Checks the free space where the run folder will be created.

  ``df`` runs on the nearest existing folder of ``device_dir`` (the base
  folder may not exist yet), so a custom --device-dir is checked where it
  really is.

  Args:
    adb: The phone.
    device_dir: The --device-dir base folder.
    need: Bytes needed.

  Raises:
    BenchmarkError: (exit 3) less free space than ``need``.
  """
  probe = (
      f"d={shlex.quote(device_dir)}; "
      'while [ ! -e "$d" ] && [ "$d" != / ]; do d=$(dirname "$d"); done; '
      'echo "DIR=$d"; df -k "$d"'
  )
  out = adb.shell(probe, check=False).stdout or ""
  where = re.search(r"^DIR=(.*)$", out, re.M)
  where = where.group(1).strip() if where else device_dir
  m = re.findall(r"\s(\d+)\s+(\d+)\s+(\d+)\s+\d+%", out)
  if m and int(m[-1][2]) * 1024 < need:
    raise BenchmarkError(
        3, f"not enough space in {where}: "
        f"{int(m[-1][2]) * 1024 // (1 << 20)} MB free, "
        f"{need // (1 << 20)} MB needed (free space on the phone, or pass "
        "--device-dir on a partition with more room)"
    )


class _PhoneRun:
  """What this run created on the phone, for the clean-up in main()."""

  def __init__(self) -> None:
    self.adb: Adb | None = None
    self.dev_dir: str | None = None
    self.created_base = False
    self.pushed = False  # set just before the run folder is created


def push_files(
    adb: Adb, args: argparse.Namespace, state: _PhoneRun,
    files: list[tuple[pathlib.Path, str, int]],
) -> None:
  """Creates the run folder and pushes the runtime, bundle and inputs.

  Args:
    adb: The phone.
    args: The parsed command line (--device-dir, --dry-run).
    state: Updated with whether the base folder was created and that the
      run folder exists (so main() cleans it up).
    files: (local path, path on the phone, adb timeout in seconds).
  """
  base = args.device_dir.rstrip("/")
  if not args.dry_run:
    probe = adb.shell(
        f"[ -e {shlex.quote(base)} ] && echo present || echo absent",
        check=False,
    )
    state.created_base = (probe.stdout or "").strip() == "absent"
  state.pushed = True
  adb.shell(f"mkdir -p {shlex.quote(state.dev_dir)}")
  for local, remote, timeout in files:
    adb.run("push", str(local), remote, timeout=timeout)
    if remote.endswith("/" + RUNNER_NAME):
      adb.shell(f"chmod 755 {shlex.quote(remote)}")


def run_scenarios(
    adb: Adb, args: argparse.Namespace, scenarios: list[dict[str, Any]],
    backends: dict[str, str | None], dev_dir: str, dev_model: str,
    out_dir: pathlib.Path,
) -> tuple[dict[str, Any], list[str]]:
  """Runs every scenario --runs times and parses each run.

  Fills each scenario's "command", "runs" and "median" in place and writes
  the run logs to ``out_dir``.

  Args:
    adb: The phone.
    args: The parsed command line.
    scenarios: From build_scenarios().
    backends: From plan_backends().
    dev_dir: This run's folder on the phone.
    dev_model: The bundle's path on the phone.
    out_dir: Where the run logs go.

  Returns:
    (log check totals over all runs, unexpected log lines).

  Raises:
    BenchmarkError: (exit 6) a run failed, printed nothing parseable, or
      did not use the NPU; (exit 3) the phone disconnected.
  """
  totals = {"errors": 0, "warnings": 0, "benign": 0, "perf_mode_skipped": None}
  unexpected: list[str] = []
  first = True
  for s in scenarios:
    command = shell_command(args, dev_dir,
                            runner_flags(args, s, backends, dev_dir, dev_model))
    s["command"] = command
    s["runs"] = []
    for i in range(1, args.runs + 1):
      if not first and args.cooldown and not args.dry_run:
        print(f"  cooldown {args.cooldown} s ...")
        time.sleep(args.cooldown)
      first = False
      th = thermal_text(read_thermal(adb))
      print(f"\n[{s['id']} run {i}/{args.runs}] thermal {th}\n  adb shell "
            f"{command}")
      if args.dry_run:
        continue
      log_path = out_dir / f"{s['id']}_run{i}.log"
      log = run_once(adb, command, args.timeout, dev_dir)
      log_path.write_text(log, encoding="utf-8")
      r = parse_run_log(log)
      r["thermal"] = th
      chk = check_log(log)
      r["log_check"] = chk
      totals["errors"] += len(chk["errors"])
      totals["warnings"] += len(chk["warnings"])
      totals["benign"] += chk["benign"]
      if chk["perf_mode_skipped"]:
        totals["perf_mode_skipped"] = True
      unexpected += [x for x in chk["errors"] + chk["warnings"]
                     if x not in unexpected]
      if r["exit_code"] != 0 or (r["ttft_s"] is None
                                 and r["prefill_e2e_tps"] is None):
        tail = "\n".join(log.strip().splitlines()[-15:])
        raise BenchmarkError(
            6, f"{s['id']} run {i} failed on the phone (exit code "
            f"{r['exit_code']}, no results parsed). Last lines:\n{tail}\n"
            f"Full log: {log_path}. See references/troubleshooting.md."
        )
      if backends["backend"] == "npu" and not r["npu_delegated_nodes"]:
        raise BenchmarkError(
            6, f"{s['id']} run {i}: the log shows no DispatchDelegate node, "
            "so the model did not run on the Google Tensor NPU. Full log: "
            f"{log_path}. See references/troubleshooting.md."
        )
      print(
          f"  prefill {fmt_num(r['prefill_e2e_tps'])} / "
          f"{fmt_num(r['prefill_tso_tps'])} tok/s (e2e / TSO), decode "
          f"{fmt_num(r['decode_e2e_tps'])} / {fmt_num(r['decode_tso_tps'])} "
          f"tok/s, TTFT {fmt_num(r['ttft_s'])} s"
      )
      s["runs"].append(r)
    s["median"] = {k: median_of(s["runs"], k) for k in _REPORT_KEYS}
  return totals, unexpected


def write_outputs(ctx: dict[str, Any], out_dir: pathlib.Path) -> None:
  """Prints the report and writes report.md and results.json.

  Args:
    ctx: Everything build_report() needs (device, bundle, scenarios, ...).
    out_dir: The results folder.
  """
  report = build_report(ctx)
  print("\n" + report)
  (out_dir / "report.md").write_text(report, encoding="utf-8")
  info = ctx["bundle"]
  results = dict(ctx)
  results["bundle"] = {k: v for k, v in info.items() if k != "sections"}
  results["bundle"]["sections"] = [
      {k: v for k, v in sec.items() if k != "items"}
      for sec in info["sections"]
  ]
  results["scenarios"] = [
      {k: (str(v) if isinstance(v, pathlib.Path) else v) for k, v in s.items()}
      for s in ctx["scenarios"]
  ]
  results["markdown"] = report
  (out_dir / "results.json").write_text(
      json.dumps(results, indent=2, default=str) + "\n", encoding="utf-8"
  )
  print(f"Wrote {out_dir / 'report.md'} and {out_dir / 'results.json'}")


def clean_up(state: _PhoneRun, args: argparse.Namespace) -> None:
  """Stops this run's runner and removes the run folder it created.

  Does nothing when the run stopped before creating its folder. The base
  folder is removed only if this run created it and it is empty.

  Args:
    state: What this run created on the phone.
    args: The parsed command line (--keep-device-files, --device-dir).
  """
  adb, dev_dir = state.adb, state.dev_dir
  if not (adb and dev_dir and state.pushed) or args.dry_run:
    return
  if args.keep_device_files:
    print(f"Kept {dev_dir} on the phone (--keep-device-files).")
    return
  try:
    # A Ctrl-C or signal can land mid-run; stop the runner first.
    stop_runner(adb, dev_dir)
    rm = adb.shell(f"rm -rf {shlex.quote(dev_dir)}", check=False, timeout=60)
    if rm.returncode != 0:
      # One quoted argument for the host shell, so the phone's shell gets
      # the folder quoted too (it may contain spaces).
      manual = (f"adb -s {shlex.quote(adb.serial or '')} shell "
                + shlex.quote(f"rm -rf {shlex.quote(dev_dir)}"))
      raise BenchmarkError(
          3, f"adb exit {rm.returncode}; remove it by hand with {manual}")
    print(f"Cleaned up {dev_dir} on the phone.")
    if state.created_base:
      # Only a base folder this run created, and only while it is empty
      # (rmdir refuses otherwise); never a folder that existed.
      base = args.device_dir.rstrip("/")
      adb.shell(f"rmdir {shlex.quote(base)}", check=False, timeout=30)
  except BenchmarkError as e:
    print(f"WARNING: could not remove {dev_dir}: {e}", file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
  """Runs the whole benchmark.

  Args:
    argv: The arguments (default: sys.argv[1:]).

  Returns:
    The exit code documented in the module docstring.
  """
  args = parse_args(argv)
  # A tool runner that times out sends SIGTERM (or SIGHUP when its terminal
  # closes); without a handler Python exits without the clean-up below and
  # leaves the run folder (often several GB) on the phone. The previous
  # handlers are restored on return.
  previous = {}
  for sig in (signal.SIGTERM, getattr(signal, "SIGHUP", None)):
    if sig is not None:
      previous[sig] = signal.signal(sig, _exit_on_signal)
  bundle = pathlib.Path(args.model).expanduser().resolve()
  state = _PhoneRun()
  try:
    info = inspect_bundle(bundle)
    scenarios = build_scenarios(args, info)
    backends, npu_parts = plan_backends(args, info, scenarios)
    adb, device = connect_device(args, npu_parts)
    state.adb = adb
    print(f"Bundle: {bundle.name}: {info['status']}")

    runtime = resolve_binaries(args)
    runner, runner_src = runtime[RUNNER_NAME]
    dispatch, dispatch_src = runtime[DISPATCH_NAME]
    print(f"Runner: {runner_src}")
    print(f"Dispatch library: {dispatch_src}")

    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    out_dir = pathlib.Path(
        args.output_dir or f"litertlm_benchmark_{bundle.stem}_{stamp}"
    ).expanduser().resolve()
    state.dev_dir = dev_dir = (
        f"{args.device_dir.rstrip('/')}/run-{stamp}-{os.getpid()}")
    dev_model = f"{dev_dir}/{bundle.name}"
    print(f"Phone run folder: {dev_dir}")
    print(f"Results folder: {out_dir}")

    if not args.dry_run:
      check_free_space(adb, args.device_dir,
                       info["size"] + runner.stat().st_size + (64 << 20))
    print("\nPushing runtime and bundle (a multi-GB bundle takes minutes) ...")
    files = [
        (runner, f"{dev_dir}/{RUNNER_NAME}", 600),
        (dispatch, f"{dev_dir}/{DISPATCH_NAME}", 600),
        (bundle, dev_model, 7200),
    ] + [(s["file"], f"{dev_dir}/{s['remote_name']}", 120)
         for s in scenarios if "file" in s]
    push_files(adb, args, state, files)

    if not args.dry_run:
      out_dir.mkdir(parents=True, exist_ok=True)
    thermal_start = thermal_text(read_thermal(adb))
    print(f"Thermal: {thermal_start}")
    totals, unexpected = run_scenarios(adb, args, scenarios, backends, dev_dir,
                                       dev_model, out_dir)
    if args.dry_run:
      print("\n--dry-run: nothing was pushed or run, and the phone was not "
            "contacted (so the SoC match was not checked).")
      return 0
    write_outputs({
        "device": device,
        "bundle": info,
        "backends": backends,
        "runtime": {
            "release": None if runtime["user_provided"] else runtime["release"],
            "runner": runner_src,
            "dispatch": dispatch_src,
        },
        "runs": args.runs,
        "cooldown": args.cooldown,
        "taskset": args.taskset,
        "thermal_start": thermal_start,
        "scenarios": scenarios,
        "log_check": totals,
        "unexpected": unexpected,
        "output_dir": str(out_dir),
    }, out_dir)
    return 0
  except BenchmarkError as e:
    print(f"ERROR: {e}", file=sys.stderr)
    return e.code
  except KeyboardInterrupt:
    print("\nInterrupted.", file=sys.stderr)
    return 130
  except SystemExit as e:
    print(f"\nStopped by a signal (exit {e.code}).", file=sys.stderr)
    return int(e.code) if isinstance(e.code, int) else 1
  finally:
    clean_up(state, args)
    for sig, handler in previous.items():
      signal.signal(sig, handler)


if __name__ == "__main__":
  sys.exit(main())
