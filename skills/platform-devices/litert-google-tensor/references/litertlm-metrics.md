# LiteRT-LM metrics: what the benchmark reports and where it comes from

Every value in `report.md` is parsed from the runner's log
(`litert_lm_advanced_main`), never computed from assumptions. This page says
what each number measures, so the Summary and Notes describe it correctly.

## Contents

- [Scenarios](#scenarios): Lines 17-29
- [Inputs](#inputs): Lines 31-42
- [Columns](#columns): Lines 44-60
- [E2E vs TSO](#e2e-vs-tso): Lines 62-73
- [Where the time goes](#where-the-time-goes): Lines 75-86
- [Comparing numbers](#comparing-numbers): Lines 88-107
- [Example output](#example-output): Lines 109-172

## Scenarios

Scenario | Runner input | What it represents
-------- | ------------ | ------------------
`text` | `--benchmark_prefill_tokens=N --benchmark_decode_tokens=M` (synthetic tokens) | Text chat: prefill N prompt tokens, then generate exactly M tokens. Repeatable; no tokenizer or prompt effects.
`image` | `--input_prompt="[image:<file>] <prompt>"` with `--vision_backend` | Text + image: the vision encoder (and adapter) turn the image into tokens, then the LLM prefills and answers.
`audio` | `--input_prompt="[audio:<file>] <prompt>"` with `--audio_backend` | Text + audio: the audio front end and encoder turn the clip into tokens, then the LLM prefills and answers.

Each scenario runs `--runs` times as **separate processes** (each run loads
the model again) with `--cooldown` seconds in between; the first table shows
the median of the runs, the per-run table every run. Image and audio runs
generate up to `--max-output-tokens` tokens, so their decode numbers cover
fewer tokens than the text scenario.

## Inputs

- **Image:** any `.jpg` or `.png`. The user's own image is best (the vision
  encoder's cost depends on its input size, not on the picture). A public
  sample: `https://storage.googleapis.com/litert/litert_lm/land_grand_canyon_overlook.jpg`
  (download it first; the script takes a local file).
- **Audio:** a speech `.wav` from the user (16 kHz mono is what speech
  encoders usually expect). Audio encoder time grows with clip length; say
  how long the clip is in the Notes.
- **Prompts:** built-in defaults (`--image-prompt`, `--audio-prompt`). They
  affect only the number of prompt and answer tokens, which the per-run
  table shows.

## Columns

Report column | Log line it comes from | Meaning
------------- | ---------------------- | -------
Prefill E2E (tok/s) | `(e2e) Prefill tokens per second` (NPU stats block); else `Prefill Speed` | Prompt tokens per second for the whole prefill: transformer stack on the NPU **plus** the CPU work around it (embedders, per-layer embedder, rope, mask, cache update, input preparation).
Prefill TSO (tok/s) | `(TransformerStackOnly) Prefill tokens per second` | Same tokens divided by the transformer-stack time only: the NPU part.
Decode E2E (tok/s) | `(e2e) Decode tokens per second (avg)`; else `Decode Speed` | Generated tokens per second including everything per step: NPU, CPU parts and sampling.
Decode TSO (tok/s) | `(TransformerStackOnly) Decode tokens per second` | Generated tokens per second of the transformer stack only.
TTFT (s) | `Time to first token` | From the start of the request to the first generated token: prefill (and, for image/audio, the encoders) plus the first decode step. Model loading is not included.
+Vision / +Audio (s) | `Mark Durations`: `vision_executor`, `audio_executor` | Time spent in the vision or audio encoder for that prompt, shown next to TTFT the way team sheets often write it: `0.31 (+1.09s)`.
Init (ms) | `- Init Total` in `BenchmarkInfo` | Loading the bundle, tokenizer and executors (the per-run table only).
Peak NPU (MB) | `Peak accelerator memory usage` | Peak memory the accelerator used (device buffers for the NPU). The log also has a breakdown (`results.json`, `peak_accel_breakdown`).
RSS (MB) | `Peak system ram usage` | Peak resident memory of the runner process. It **can include** memory that is also counted as accelerator memory (shared buffers), so do not add the two columns. `results.json` also has `peak_private_mb` (`Peak private footprint`).
Tokens prefill / decode | `Prefill Turn ...: Processed N tokens`, `Decode Turn ...` | The tokens each run really processed; check them before comparing runs.

The TSO columns need `--enable_npu_debug_logging` (on by default with the
NPU backend; `--no-npu-stats` drops it) and exist only on the NPU path.

## E2E vs TSO

A team asking for "end-to-end numbers with the NPU backend" means the **E2E**
columns: they include the NPU execution and the CPU execution of the other
parts of the pipeline, which is what an app sees. TSO isolates the NPU
transformer stack and is useful to tell an NPU problem from a CPU-side one.

- E2E is always lower than TSO; the gap is the time outside the stack.
- A large gap in **decode** usually means CPU-side work per token (sampling
  over a large vocabulary, per-layer embeddings, cache updates). The
  breakdown table shows which stage.
- Report both, and name which one a comparison uses.

## Where the time goes

The report's last table lists the NPU executor's stage times for the first
run that had an NPU stats block (`Total prefill/decode <stage> latency`).
`llm inference` is the transformer stack on the NPU. The other stages run on
the CPU or around the NPU call:

- `embedder`, `embedder per layer`: token (and per-layer) embedding lookups.
- `rope`, `mask`: position encodings and attention masks.
- `cache update`: writing the new keys and values into the KV cache.
- `sampling`: choosing the next token from the logits (decode only).
- `prepare input tensors`, `token queue`: bookkeeping.

## Comparing numbers

Numbers move with things that are not the model; say which apply:

- **Clocks and thermals:** retail phones (and most DDP phones) have no
  locked CPU/TPU clocks. The per-run table shows the thermal status before
  each run; a rising status explains slower later runs. Keep the phone
  idle, on power, screen off if possible, and use a longer `--cooldown` for
  steadier results.
- **Protocol:** token counts, `--max-num-tokens`, CPU pinning (`--taskset`),
  number of runs, reboots or cooldowns between runs all change results.
  Team benchmark sheets may lock clocks, reboot before each run, pin CPUs
  and use other runtime builds; their numbers are not directly comparable with a
  run of this skill. Compare only runs with the same protocol, runtime
  release and phone build (all in the report header).
- **Prompt content:** the text scenario uses synthetic tokens; image/audio
  scenarios use a real prompt, so their token counts differ run to run only
  if sampling is not greedy.
- **First run after the push:** the bundle may not be in the page cache yet;
  a slower first run is normal. More runs make the median robust to it.

## Example output

Filled from a real validation run (see `verified_litert_lm.evidence` in
`assets/versions.json`). Never copy its numbers into a report.

Pixel 11 (Tensor G6, retail build) on DDP, a multimodal LLM bundle compiled
for Tensor_G6 with its vision and audio parts on the NPU, the skill's
defaults plus `--image` (a 1080x603 JPEG) and `--audio` (a 5 s, 16 kHz speech
clip); 2026-12-04, LiteRT-LM 0.21.0. Only the bundle file name and the
`Logs:` folder are replaced.

```markdown
**Device:** Pixel 11 (serial localhost:45657), SoC Tensor G6, Android 17, build CD1A.261005.003  
**Bundle:** model.litertlm (5.5 GB), compiled for Google Tensor (Tensor_G6); modalities text, vision, audio  
**Backends:** main npu, vision npu, audio npu  
**Runtime:** LiteRT-LM 0.21.0 (litert_lm_advanced_main: cached download of https://storage.googleapis.com/litert/litert_lm/binaries/android_arm64/stable/0.21.0/litert_lm_advanced_main (fetched 2026-12-04 07:57:06 UTC, md5 9E1JtkTkNXKSvc4gB5dnBQ==); libLiteRtDispatch_GoogleTensor.so: cached download of https://storage.googleapis.com/litert/litert_lm/binaries/android_arm64/stable/0.21.0/libLiteRtDispatch_GoogleTensor.so (fetched 2026-12-04 07:57:07 UTC, md5 AP9LnYqi4rrU7S5+6XAvCg==))  
**Protocol:** 3 run(s) per scenario, separate processes, 30 s cooldown, no CPU pinning; values are the median of the runs  
**Thermal before first run:** status 0 (none)  

| Scenario | Prefill E2E / TSO (tok/s) | Decode E2E / TSO (tok/s) | TTFT (+Vision/Audio) (s) | Peak NPU / RSS (MB) |
|---|---|---|---|---|
| Text (prefill 1024 / decode 256 tokens) | 713.80 / 1530.46 | 13.49 / 19.41 | 1.51 | 3247.82 / 573.18 |
| Text + image | 497.56 / 839.18 | 13.73 / 20.43 | 0.35 (+0.79s) | 4098.90 / 585.97 |
| Text + audio | 528.45 / 857.09 | 14.17 / 20.56 | 0.34 (+0.07s) | 3566.29 / 573.51 |

Per run:

| Scenario | Run | Thermal before | Prefill E2E / TSO | Decode E2E / TSO | TTFT (s) | Vision / Audio (s) | Init (ms) | Peak NPU / RSS (MB) | Tokens prefill / decode |
|---|---|---|---|---|---|---|---|---|---|
| text | 1 | status 0 (none) | 722.53 / 1530.46 | 13.28 / 18.98 | 1.49 | - / - | 2773.03 | 3247.82 / 573.02 | 1024 / 256 |
| text | 2 | status 0 (none) | 713.80 / 1541.03 | 13.49 / 19.41 | 1.51 | - / - | 3211.10 | 3247.82 / 573.18 | 1024 / 256 |
| text | 3 | status 0 (none) | 710.08 / 1517.81 | 13.51 / 19.52 | 1.52 | - / - | 2952.58 | 3247.82 / 573.27 | 1024 / 256 |
| image | 1 | status 0 (none) | 492.04 / 839.18 | 13.44 / 20.30 | 0.35 | 0.82 / - | 2930.36 | 4098.90 / 573.66 | 137 / 128 |
| image | 2 | status 0 (none) | 513.64 / 823.84 | 14.08 / 20.43 | 0.34 | 0.75 / - | 2927.31 | 4098.90 / 586.41 | 137 / 128 |
| image | 3 | status 0 (none) | 497.56 / 905.59 | 13.73 / 20.54 | 0.35 | 0.79 / - | 2788.96 | 4098.90 / 585.97 | 137 / 128 |
| audio | 1 | status 0 (none) | 500.21 / 848.19 | 13.87 / 20.56 | 0.35 | - / 0.07 | 2816.10 | 3566.29 / 573.51 | 141 / 34 |
| audio | 2 | status 0 (none) | 528.45 / 857.09 | 14.19 / 20.55 | 0.34 | - / 0.09 | 2658.51 | 3566.29 / 573.67 | 141 / 34 |
| audio | 3 | status 0 (none) | 529.73 / 873.77 | 14.17 / 20.62 | 0.34 | - / 0.07 | 2941.53 | 3566.29 / 573.50 | 141 / 34 |

Where the time goes (first run with an NPU stats block; `llm inference` is the transformer stack on the NPU, the rest runs on the CPU or around the NPU call):

| Stage | Time (ms) | Share of the phase |
|---|---|---|
| prefill prepare input tensors | 1.6 | 0.1% |
| prefill embedder inference | 8.8 | 0.6% |
| prefill embedder per layer inference | 9.3 | 0.7% |
| prefill rope inference | 7.3 | 0.5% |
| prefill mask inference | 2.9 | 0.2% |
| prefill llm inference | 669.1 | 47.2% |
| prefill cache update inference | 678.3 | 47.9% |
| decode prepare input tensors | 4.2 | 0.0% |
| decode embedder inference | 52.4 | 0.3% |
| decode embedder per layer inference | 15.6 | 0.1% |
| decode rope inference | 53.0 | 0.3% |
| decode mask inference | 17.8 | 0.1% |
| decode llm inference | 13487.3 | 70.0% |
| decode cache update inference | 3980.6 | 20.7% |
| decode sampling | 1453.1 | 7.5% |
| decode token queue | 2.0 | 0.0% |

**Log check:** 0 unexpected ERROR line(s), 0 unexpected WARNING line(s), 142 known-benign line(s) across all runs

**Logs:** <output-dir>
```
