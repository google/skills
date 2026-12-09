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

"""Lists the sections of a LiteRT-LM (.litertlm) bundle and its Tensor builds.

A .litertlm file bundles several .tflite models (prefill/decode, embedders,
vision and audio encoders, ...), a tokenizer and LLM metadata. This script
reads the bundle header (the LiteRT-LM flatbuffer schema, parsed with the
standard library only), lists every section, and for each .tflite section
reports whether it is ahead-of-time compiled for a Google Tensor TPU and for
which SoC (the same markers as LiteRT's compiled models: a DISPATCH_OP node
and a LiteRtStamp with the SoC, e.g. Tensor_G5).

From that it derives what the benchmark needs: the SoC the bundle targets,
the modalities it supports (text, vision, audio) and the backend each part
should run on (``npu`` for a Tensor-compiled part, else ``cpu``).

Usage:
  inspect_litertlm.py BUNDLE.litertlm [--expect-target Tensor_G5] [--json]

Exit codes
----------
0 the main (prefill/decode) model is compiled for Google Tensor (and for
  --expect-target, when given)
1 valid bundle that the Google Tensor NPU cannot run: its main model is a
  plain CPU/GPU model (benchmark it with --backend cpu or gpu), it is built
  for another vendor's NPU, or the bundle has no prefill/decode model at all
  (not an LLM bundle; benchmark_litertlm.py refuses it). The Status line
  says which.
2 compiled for a different SoC than --expect-target, or parts compiled for
  different SoCs
3 not a .litertlm file, unreadable, or a header this script cannot parse
"""

from __future__ import annotations

import argparse
import json
import pathlib
import re
import struct
import sys
from typing import Any

MAGIC = b"LITERTLM"
HEADER_END_OFFSET_POS = 24  # uint64: end of the header flatbuffer
HEADER_BEGIN = 32  # the header flatbuffer starts here

# AnySectionDataType in litertlm_header_schema.fbs (index = enum value).
DATA_TYPES = (
    "NONE",
    "GenericBinaryData",
    "Deprecated",
    "TFLiteModel",
    "SP_Tokenizer",
    "LlmMetadataProto",
    "HF_Tokenizer_Zlib",
    "TFLiteWeights",
    "EmbeddingMetadataProto",
    "ExecutorMetadataProto",
    "Text2SpeechMetadataProto",
    "Speech2TextMetadataProto",
    "Text2ImageMetadataProto",
    "Any2AnyMetadataProto",
)
# VData union members (index = union type value); "str" = StringValue.
_VDATA = (
    None, "<B", "<b", "<H", "<h", "<I", "<i", "<f", "<?", "str", "<Q", "<q",
    "<d",
)

# Same markers as LiteRT's compiled .tflite models (see check_compiled.py).
TFLITE_ID = b"TFL3"
DISPATCH_OP = b"DISPATCH_OP"
STAMP = b"LiteRtStamp"
GOOGLE = b"Google"  # SoC manufacturer in a Google Tensor LiteRtStamp
SOC_RE = re.compile(rb"Tensor_G\d+")
LEGACY_TPU_OP = b"edgetpu-custom-op"
_CHUNK = 64 << 20
MAX_HEADER = 64 << 20  # real headers are a few KB; refuse absurd sizes
_OVERLAP = 64

# model_type values of .tflite sections, grouped by the runtime part they
# belong to (LlmMetadata.ModelType in LiteRT-LM, lower-case in the bundle).
MAIN_TYPES = ("tf_lite_prefill_decode", "tf_lite_artisan_text_decoder")
VISION_TYPES = (
    "tf_lite_vision_encoder",
    "tf_lite_vision_adapter",
    "tf_lite_end_of_vision",
)
AUDIO_TYPES = (
    "tf_lite_audio_encoder_hw",
    "tf_lite_audio_frontend",
    "tf_lite_audio_adapter",
    "tf_lite_end_of_audio",
)


class BundleError(Exception):
  """The file is not a readable LiteRT-LM bundle (exit 3)."""


# --------------------------------------------------------------------------
# Minimal flatbuffer reader (tables, vectors, strings, unions)
# --------------------------------------------------------------------------
class _Table:
  """A flatbuffer table at byte offset ``pos`` of ``buf`` (read-only)."""

  def __init__(self, buf: bytes, pos: int):
    self.buf = buf
    self.pos = pos
    if not 0 <= pos <= len(buf) - 4:
      raise struct.error(f"table offset {pos} is outside the header")
    vt = pos - struct.unpack_from("<i", buf, pos)[0]
    # A negative offset would silently index from the end of buf.
    if not 0 <= vt <= len(buf) - 4:
      raise struct.error(f"vtable offset {vt} is outside the header")
    self.vt = vt
    self.vt_len = struct.unpack_from("<H", buf, vt)[0]

  def _field(self, idx: int) -> int:
    off = 4 + 2 * idx
    if off + 2 > self.vt_len:  # the field is past the end of the vtable
      return 0
    return struct.unpack_from("<H", self.buf, self.vt + off)[0]

  def scalar(self, idx: int, fmt: str, default=0):
    o = self._field(idx)
    if not o:
      return default
    return struct.unpack_from(fmt, self.buf, self.pos + o)[0]

  def _ref(self, idx: int) -> int | None:
    o = self._field(idx)
    if not o:
      return None
    at = self.pos + o
    return at + struct.unpack_from("<I", self.buf, at)[0]

  def table(self, idx: int) -> "_Table | None":
    at = self._ref(idx)
    return _Table(self.buf, at) if at is not None else None

  def string(self, idx: int) -> str | None:
    at = self._ref(idx)
    if at is None:
      return None
    n = struct.unpack_from("<I", self.buf, at)[0]
    if at + 4 + n > len(self.buf):
      raise struct.error(f"string at {at} runs past the header")
    return self.buf[at + 4 : at + 4 + n].decode("utf-8", "replace")

  def tables(self, idx: int) -> list["_Table"]:
    """The vector of tables in field ``idx`` ([] if absent)."""
    at = self._ref(idx)
    if at is None:
      return []
    n = struct.unpack_from("<I", self.buf, at)[0]
    if at + 4 + 4 * n > len(self.buf):
      raise struct.error(f"vector at {at} runs past the header")
    out = []
    for i in range(n):
      el = at + 4 + 4 * i
      rel = struct.unpack_from("<I", self.buf, el)[0]
      out.append(_Table(self.buf, el + rel))
    return out


def _kvp(t: _Table) -> tuple[str | None, Any]:
  """KeyValuePair: key (0), value_type (1), value (2)."""
  key = t.string(0)
  vtype = t.scalar(1, "<B")
  value = None
  if 0 < vtype < len(_VDATA):
    inner = t.table(2)
    if inner is not None:
      fmt = _VDATA[vtype]
      value = inner.string(0) if fmt == "str" else inner.scalar(0, fmt)
  return key, value


# --------------------------------------------------------------------------
# Bundle reading
# --------------------------------------------------------------------------
def _scan_section(fh, begin: int, end: int) -> dict[str, Any]:
  """Looks for the Tensor build markers inside one .tflite section."""
  found = {"tflite": False, "dispatch": False, "stamp": False,
           "google": False, "legacy": False}
  socs: set[str] = set()
  fh.seek(begin)
  head = fh.read(min(8, end - begin))  # never read into the next section
  found["tflite"] = len(head) == 8 and head[4:8] == TFLITE_ID
  fh.seek(begin)
  pos = begin
  tail = b""
  while pos < end:
    chunk = fh.read(min(_CHUNK, end - pos))
    if not chunk:
      break
    data = tail + chunk
    found["dispatch"] |= DISPATCH_OP in data
    found["stamp"] |= STAMP in data
    found["google"] |= GOOGLE in data
    found["legacy"] |= LEGACY_TPU_OP in data
    socs.update(m.decode() for m in SOC_RE.findall(data))
    pos += len(chunk)
    tail = data[-_OVERLAP:]
    if found["dispatch"] and found["stamp"] and found["google"] and socs:
      break  # the stamp and the dispatch op are all we need
  # DISPATCH_OP and LiteRtStamp are shared by every LiteRT NPU vendor; only a
  # stamp naming Google and a Tensor SoC makes it a Google Tensor build.
  npu_build = found["tflite"] and found["dispatch"] and found["stamp"]
  compiled = npu_build and found["google"] and bool(socs)
  return {
      "is_tflite": found["tflite"],
      "tensor_compiled": compiled,
      "soc": sorted(socs) if compiled else [],
      "other_npu": npu_build and not compiled,
      "other_toolchain": found["legacy"] and not npu_build,
  }


def read_bundle(path: pathlib.Path) -> dict[str, Any]:
  """Parses the header and scans every .tflite section of ``path``."""
  try:
    size = path.stat().st_size
    fh = open(path, "rb")
  except OSError as e:
    raise BundleError(f"cannot read {path}: {e}") from e
  with fh:
    first = fh.read(HEADER_BEGIN)
    if len(first) < HEADER_BEGIN or first[:8] != MAGIC:
      raise BundleError(
          f"{path} is not a LiteRT-LM bundle (the first 8 bytes are not "
          "'LITERTLM'). Check a single .tflite model with "
          "scripts/check_compiled.py instead."
      )
    major, minor, patch = struct.unpack_from("<III", first, 8)
    header_end = struct.unpack_from("<Q", first, HEADER_END_OFFSET_POS)[0]
    if not HEADER_BEGIN < header_end <= size:
      raise BundleError(f"{path}: header end offset {header_end} is invalid")
    if header_end - HEADER_BEGIN > MAX_HEADER:
      raise BundleError(
          f"{path}: header of {header_end - HEADER_BEGIN} bytes is far larger "
          "than any real bundle header; the file is probably corrupted"
      )
    fh.seek(HEADER_BEGIN)
    buf = fh.read(header_end - HEADER_BEGIN)
    try:
      root = _Table(buf, struct.unpack_from("<I", buf, 0)[0])
      system = {}
      sysmeta = root.table(0)
      if sysmeta is not None:
        for e in sysmeta.tables(0):
          k, v = _kvp(e)
          if k:
            system[k] = v
      secmeta = root.table(1)
      raw = secmeta.tables(0) if secmeta is not None else []
      sections = []
      for i, s in enumerate(raw):
        items = {}
        for t in s.tables(0):
          k, v = _kvp(t)
          if k:
            items[k] = v
        # The runtime loader matches model_type case-insensitively.
        model_type = next((v for k, v in items.items()
                           if k.lower() == "model_type"), None)
        dt = s.scalar(3, "<B")
        sections.append({
            "index": i,
            "data_type": DATA_TYPES[dt] if dt < len(DATA_TYPES) else str(dt),
            "model_type": (model_type.lower() if isinstance(model_type, str)
                           else None),
            "items": items,
            "begin": s.scalar(1, "<Q"),
            "end": s.scalar(2, "<Q"),
        })
    except (struct.error, IndexError, UnicodeDecodeError) as e:
      raise BundleError(
          f"{path}: cannot parse the LiteRT-LM header ({e}); the format may "
          "be newer than this script"
      ) from e
    # Like the runtime loader: an untyped model in an LLM bundle (one with LLM
    # metadata) is the prefill/decode model of older bundles.
    if any(s["data_type"] == "LlmMetadataProto" for s in sections):
      for s in sections:
        if s["data_type"] == "TFLiteModel" and not s["model_type"]:
          s["model_type"] = "tf_lite_prefill_decode"
    for s in sections:
      s["size"] = s["end"] - s["begin"]
      if not 0 <= s["begin"] <= s["end"] <= size:
        raise BundleError(
            f"{path}: section {s['index']} points outside the file"
        )
      if s["data_type"] == "TFLiteModel":
        s.update(_scan_section(fh, s["begin"], s["end"]))
  return {
      "path": str(path),
      "size": size,
      "version": f"{major}.{minor}.{patch}",
      "system_metadata": system,
      "sections": sections,
  }


def summarize(info: dict[str, Any]) -> dict[str, Any]:
  """Adds target SoC, modalities and suggested backends to ``info``."""
  tfl = [s for s in info["sections"] if s["data_type"] == "TFLiteModel"]

  def part(types):
    secs = [s for s in tfl if s.get("model_type") in types]
    if not secs:
      return None
    compiled = [s for s in secs if s.get("tensor_compiled")]
    part_socs = set()
    for s in compiled:
      part_socs.update(s["soc"])
    return {
        "sections": [s["index"] for s in secs],
        "tensor_compiled": bool(compiled),
        "soc": sorted(part_socs),
        "other_npu": any(s.get("other_npu") for s in secs),
    }

  main_part = part(MAIN_TYPES)
  vision = part(VISION_TYPES)
  audio = part(AUDIO_TYPES)
  all_socs = set()
  for s in tfl:
    all_socs.update(s.get("soc", []))
  socs = sorted(all_socs)
  info["main"] = main_part
  info["vision"] = vision
  info["audio"] = audio
  info["target_socs"] = socs
  info["modalities"] = (
      ["text"] + (["vision"] if vision else []) + (["audio"] if audio else [])
  )
  info["suggested_backends"] = {
      "backend": (
          "npu" if main_part and main_part["tensor_compiled"] else "cpu"
      ),
      "vision_backend": (
          ("npu" if vision["tensor_compiled"] else "cpu") if vision else None
      ),
      "audio_backend": (
          ("npu" if audio["tensor_compiled"] else "cpu") if audio else None
      ),
  }
  info["other_toolchain_sections"] = [
      s["index"] for s in tfl if s.get("other_toolchain")
  ]
  return info


def fmt_size(n: int) -> str:
  """Human-readable size in decimal units, e.g. "2.6 GB"."""
  for unit, div in (("GB", 1e9), ("MB", 1e6), ("KB", 1e3)):
    if n >= div:
      return f"{n / div:.1f} {unit}"
  return f"{n} B"


def verdict(info: dict[str, Any], expect: str | None) -> tuple[int, str]:
  """Returns (exit code, status text) for a summarized bundle.

  Args:
    info: The result of summarize().
    expect: The SoC the bundle must target (--expect-target), or None.

  Returns:
    The exit code documented in the module docstring and a one-line status.
  """
  main_part = info["main"]
  socs = info["target_socs"]
  if len(socs) > 1:
    return 2, (
        "parts of this bundle are compiled for different SoCs ("
        + ", ".join(socs)
        + "); a bundle runs only on one Tensor SoC. Rebuild it for one target."
    )
  if not main_part:
    return 1, "no prefill/decode model found; this is not an LLM bundle."
  if not main_part["tensor_compiled"] and main_part["other_npu"]:
    return 1, (
        "built for another vendor's NPU (a LiteRT NPU build without a Google "
        "Tensor stamp): it runs neither on the Google Tensor NPU nor on the "
        "CPU/GPU. Use a Google Tensor build of the model."
    )
  if not main_part["tensor_compiled"]:
    return 1, (
        "NOT compiled for Google Tensor: the prefill/decode model is a plain "
        "model (CPU/GPU bundle). It cannot run on the TPU; benchmark it with "
        "--backend cpu or gpu, or use a Tensor build of the model."
    )
  soc = main_part["soc"][0] if main_part["soc"] else "unknown SoC"
  if expect and soc != expect:
    return 2, (
        f"compiled for {soc}, but {expect} was expected. A Tensor build runs "
        "only on its own SoC (Tensor_G5 = Pixel 10 family, Tensor_G6 = Pixel "
        "11 family); use the matching phone or a build for this one."
    )
  return 0, f"compiled for Google Tensor ({soc})"


def print_report(info: dict[str, Any], status: str) -> None:
  """Prints the section table, modalities, backends and status."""
  print(f"Bundle: {info['path']} ({fmt_size(info['size'])}), "
        f"LiteRT-LM format {info['version']}")
  if info["system_metadata"]:
    meta = ", ".join(f"{k}={v}" for k, v in info["system_metadata"].items())
    print(f"System metadata: {meta}")
  print()
  print("| # | Section | Model type | Size | Google Tensor build |")
  print("|---|---|---|---|---|")
  for s in info["sections"]:
    if s["data_type"] == "TFLiteModel":
      if s.get("tensor_compiled"):
        build = "yes (" + ", ".join(s["soc"]) + ")"
      elif s.get("other_npu"):
        build = "no (another vendor's NPU build)"
      elif s.get("other_toolchain"):
        build = "no (Edge TPU custom op, other toolchain)"
      else:
        build = "no (plain)"
    else:
      build = "-"
    print(f"| {s['index']} | {s['data_type']} | {s.get('model_type') or '-'} "
          f"| {fmt_size(s['size'])} | {build} |")
  print()
  b = info["suggested_backends"]
  print("Modalities: " + ", ".join(info["modalities"]))
  print(
      "Suggested backends: "
      + f"--backend {b['backend']}"
      + (f", vision {b['vision_backend']}" if b["vision_backend"] else "")
      + (f", audio {b['audio_backend']}" if b["audio_backend"] else "")
  )
  print(f"Status: {status}")


def main(argv: list[str] | None = None) -> int:
  """Inspects one bundle.

  Args:
    argv: The arguments (default: sys.argv[1:]).

  Returns:
    The exit code documented in the module docstring.
  """
  p = argparse.ArgumentParser(
      description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
  )
  p.add_argument("bundle", type=pathlib.Path, help="Path to the .litertlm.")
  p.add_argument(
      "--expect-target",
      choices=("Tensor_G5", "Tensor_G6"),
      help="SoC the bundle must be compiled for (the phone's SoC).",
  )
  p.add_argument("--json", action="store_true", help="Print JSON only.")
  p.add_argument(
      "--dry-run", action="store_true",
      help="Accepted for consistency with the other scripts; this check is "
      "read-only, so it changes nothing.",
  )
  args = p.parse_args(argv)
  try:
    info = summarize(read_bundle(args.bundle.expanduser()))
  except BundleError as e:
    print(f"ERROR: {e}", file=sys.stderr)
    return 3
  code, status = verdict(info, args.expect_target)
  info["status"] = status
  info["exit_code"] = code
  if args.json:
    print(json.dumps(info, indent=2))
  else:
    print_report(info, status)
  return code


if __name__ == "__main__":
  sys.exit(main())
