# LiteRT-LM bundles (`.litertlm`): inspect and benchmark

Details for the "LiteRT-LM bundles" section of `SKILL.md`. A LiteRT-LM bundle
holds an LLM's models (prefill/decode, often vision and audio encoders) plus
its tokenizer in one file. The `.tflite` scripts of this skill refuse it;
`scripts/inspect_litertlm.py` and `scripts/benchmark_litertlm.py` handle it.
They benchmark bundles that are **already compiled** for the phone's SoC; they
never compile, quantize or repack a bundle.

## Contents

- [Prerequisites](#prerequisites): Lines 20-31
- [Parameters](#parameters): Lines 33-45
- [Inspect](#inspect): Lines 47-64
- [Device](#device): Lines 66-79
- [Benchmark](#benchmark): Lines 81-127
- [Report](#report): Lines 129-156
- [Commands or a plan only](#commands-or-a-plan-only): Lines 158-164

## Prerequisites

| Need | Inspect | Benchmark |
|---|---|---|
| A `.litertlm` bundle on the host | required | required |
| A bundle **compiled for the phone's SoC** (Tensor_G5 = Pixel 10 family, Tensor_G6 = Pixel 11 family), built elsewhere | - | required for the NPU |
| Any OS with `python3` (standard library only) | yes | yes |
| `adb` on PATH and a Pixel 10/11 with USB debugging, **or** a remote Pixel in DDP ([remote-devices-ddp.md](remote-devices-ddp.md#litert-lm-bundles)) | - | required |
| Internet once to fetch the public LiteRT-LM runtime (`litert_lm_advanced_main` and `libLiteRtDispatch_GoogleTensor.so`, cached in `~/.cache/litert-google-tensor/litert-lm/`), unless `--runner-bin` and `--dispatch-lib` point to local copies | - | yes |
| Free space on the phone: the bundle size plus about 100 MB | - | yes |

No root, userdebug build, compiler or Beta SDK is needed.

## Parameters

Ask only for what is missing; never invent values.

Parameter | How to get it
--------- | -------------
Bundle path | Absolute path to the `.litertlm`; confirm it exists.
Goal | inspect only, or benchmark. "How fast is it", "tokens per second", "TTFT", "memory" = benchmark.
Device | `adb devices -l`. A Pixel 10/11 listed as `device` (USB, or a remote phone already connected as `localhost:<port>`) is used directly. None, or the user asks for a remote phone: DDP. The phone must match the bundle's SoC.
Scenarios | Text always runs (synthetic prompt). Image and audio only when the bundle has those parts (inspect) **and** the user wants them; ask for an image (`.jpg`/`.png`) and a speech `.wav` of their own, or offer the public sample image in [litertlm-metrics.md](litertlm-metrics.md#inputs). Tell the user how the result reads: for image/audio prompts the TTFT column shows the encoder time next to TTFT, for example `0.35 (+0.79s)` = time to first token, plus the vision (or audio) encoder time.
Token counts | Defaults 1024 prefill / 256 decode tokens. Use the user's numbers when they give them (for example their team's protocol).
Runs and cooldown | Defaults 3 runs per scenario, 30 s cooldown. More runs for a steadier median; say that a retail phone has no locked clocks.
Prompts | Image and audio use built-in prompts (`--image-prompt`, `--audio-prompt` to change); `--max-output-tokens` (default 128) limits the answer.

## Inspect

```bash
python3 SKILL_DIR/scripts/inspect_litertlm.py /abs/path/model.litertlm [--expect-target Tensor_G5]
```

For a benchmark, read the phone's SoC first (`adb shell getprop ro.soc.model`
prints `Tensor G5` or `Tensor G6`) and pass the underscore form as
`--expect-target`. The script prints a section table (which `.tflite` parts
are compiled for Google Tensor and for which SoC), the modalities and the
backends the benchmark will use.

| Exit | Meaning | Next action |
|---|---|---|
| 0 | main model compiled for Google Tensor (SoC printed) | benchmark |
| 1 | the Google Tensor NPU cannot run it; the `Status:` line says why: a plain CPU/GPU main model, a build for another vendor's NPU, or no prefill/decode model (not an LLM bundle) | Say so. Offer a Google Tensor build of the model; offer a CPU/GPU run (`--backend cpu` or `gpu`; no TSO columns) only for a plain CPU/GPU bundle and only if the user asks (the benchmark refuses the other two with exit 2) |
| 2 | compiled for another SoC than `--expect-target`, or parts for different SoCs | a Tensor build runs only on its own SoC; offer the matching phone (USB or DDP) or a build for this one. Never use `--allow-mismatch` to "make it work" |
| 3 | not a `.litertlm` / unreadable / header not parseable | fix the path; a single `.tflite` goes through `check_compiled.py` (`SKILL.md` step 1) |

## Device

Both paths run the same script; only the serial differs.

- **Phone on this machine (USB):** `adb devices -l` must list it as
  `device` (an `unauthorized` phone needs the USB-debugging prompt
  accepted). With one phone, no `--serial` is needed. With several, the
  script picks the only one whose SoC matches the bundle, or stops and lists
  them all so you can pass `--serial`.
- **Remote phone (DDP):** follow
  [remote-devices-ddp.md](remote-devices-ddp.md#litert-lm-bundles) and run
  with `--serial localhost:<port>`; cancel the session right after.
- **Connection lost mid-run** (cable, sleep, an expired DDP session): the
  script stops with exit 3 and says so; fix the connection and rerun.

## Benchmark

```bash
python3 SKILL_DIR/scripts/benchmark_litertlm.py --model /abs/path/model.litertlm \
  [--serial SERIAL] [--image /abs/path/photo.jpg] [--audio /abs/path/speech.wav] \
  [--prefill-tokens 1024 --decode-tokens 256] [--runs 3 --cooldown 30] \
  [--output-dir /abs/path/results]
```

Run `--dry-run` first when the user wants to see the commands; it contacts
neither the phone nor the network. The script checks the bundle (no
prefill/decode model, parts for different SoCs or an NPU part that is not
Tensor-compiled stop it before any push) and the phone's SoC against every
part that runs on the NPU (exit 4 on a mismatch), downloads the runtime once
into `~/.cache/litert-google-tensor/litert-lm/` (before that first download,
show the user the `would download` lines of `--dry-run` and get their
explicit OK, or pass `--runner-bin` and `--dispatch-lib`; each file must match
the SHA-256 pinned in `versions.json`, or exit 5), pushes the runtime
and bundle to a fresh
`/data/local/tmp/litert_lm_benchmark/run-*` folder, runs each scenario
`--runs` times as separate processes, and deletes the folder afterwards, also
on failure, Ctrl-C or SIGTERM.

- **Time:** pushing a multi-GB bundle takes a few minutes (USB or DDP); each
  text run takes init plus prefill plus decode (often 10 s to over a minute).
  Set the tool's wait accordingly and do not start another run meanwhile.
- **Backends** come from the inspection: `npu` for every Tensor-compiled
  part, `cpu` for the others. Override only on request (`--backend`,
  `--vision-backend`, `--audio-backend`).
- **NPU stats** (`--enable_npu_debug_logging`) are on by default: they give
  the transformer-stack-only (TSO) columns and the stage breakdown.
  `--no-npu-stats` drops them.
- **CPU pinning:** none by default. `--taskset <hex mask>` pins the runner
  (for example to match a team protocol); say which mask was used.
- Other options (`--max-num-tokens`, `--extra-arg`, `--release`,
  `--runner-bin`, `--dispatch-lib`, `--keep-device-files`, `--timeout`) are
  in `--help`. `--release` takes a release folder name only.

Exit codes: 0 ok, 2 bad arguments or bundle (no prefill/decode model, a build
for another vendor's NPU, parts for different SoCs, an NPU part that is not
Tensor-compiled, or `--image`/`--audio` for a bundle without that part), 3
adb/device problem (not connected, several phones, ABI, space, connection lost
during a run), 4 bundle/phone SoC mismatch,
5 runtime binaries unavailable, 6 a run failed on the phone, printed nothing
parseable, or did not use the NPU; 128 + N when stopped by signal N (after
clean-up). Fixes:
[troubleshooting.md](troubleshooting.md#litert-lm-bundles).

## Report

The script prints a Markdown block (also saved as `report.md` and in the
`markdown` field of `results.json`) in which every value comes from the
phone or the run logs. Paste it verbatim and add only what the script cannot
know:

```markdown
**Summary:** <one sentence per scenario with the median values from the first table: prefill E2E/TSO, decode E2E/TSO, TTFT (+vision/audio), peak NPU/RSS>

<the block exactly as printed by benchmark_litertlm.py>

**Notes:** <what the log check reports, thermal changes between runs, and the caveats from litertlm-metrics.md that apply (retail phone without locked clocks, synthetic prompt, DDP)>
```

E2E (end-to-end) prefill and decode include the NPU transformer stack **and**
the parts that run on the CPU (embedder, sampling, cache updates); TSO covers
the NPU transformer stack only. Report E2E when the user asks for "the
numbers with the NPU backend". When nothing ran, report the script's `ERROR`
line verbatim, the device and the `Status:` line of `inspect_litertlm.py`,
and the options from the inspect table or troubleshooting.

- NEVER type, round or tidy numbers, and NEVER reuse values from an earlier
  run or from an example in this skill: copy the script output. Never edit
  `report.md`; write a `summary.md` next to it if the user wants one.
- Before writing the Summary and Notes, read
  [litertlm-metrics.md](litertlm-metrics.md) (E2E vs TSO, what the memory
  numbers include, why runs differ, comparing with other teams' numbers).

## Commands or a plan only

Run nothing, not even the read-only scripts. Give the steps in order as
commands to paste: `inspect_litertlm.py` with `--expect-target` first, then
the benchmark command (with `--serial localhost:<port>` and the DDP handoff
for a remote phone). Give no numbers, not even estimates: they come only from
the script's report.
