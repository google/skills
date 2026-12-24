# Remote Pixel on Developer Device Platform (DDP)

Use a remote physical Pixel from Google Cloud's Developer Device Platform
([Device Streaming](https://docs.cloud.google.com/device-streaming/docs/overview.md))
for step 3 (benchmark) and step 7 (install and check the app) when the user has
no qualifying Pixel connected over USB, or asks to use DDP / Google Cloud.

This skill does not reserve devices itself. The
`developer-device-platform-device-streaming` skill handles Google Cloud
sign-in, the device catalog, reservation, the ADB connection and cancellation.
This page only adds what this skill needs on top: which devices to pick, what
to tell the user, and how to run the scripts.

## Contents

- [Requirements](#requirements): Lines 23-37
- [Devices](#devices): Lines 39-59
- [Workflow](#workflow): Lines 61-97
- [Plan only or dry run](#plan-only-or-dry-run): Lines 99-105
- [What differs from a USB phone](#what-differs-from-a-usb-phone): Lines 107-119
- [LiteRT-LM bundles](#litert-lm-bundles): Lines 121-146

## Requirements

- The `developer-device-platform-device-streaming` skill. If it is not
  installed, do not write your own DDP commands or ADB tunnel. Finish the steps
  that need no device (step 1 checks, step 2 compile, `--dry-run`, steps 5-6),
  then give the user this command and say the agent may need a restart to load
  the skill:

  ```bash
  npx skills add google/skills --skill developer-device-platform-device-streaming
  ```

- A Google Cloud project with billing enabled. Device time is billed to the
  user's project.
- `adb` on PATH, as for a USB phone.

## Devices

Pick the device from the **model's SoC stamp** (`check_compiled.py`), then find
its catalog ID in the live DDP catalog with
`developer-device-platform-device-streaming` (never from memory). The device
must be physical and support Device Streaming.

Model SoC   | DDP devices to use (checked 2026-12-04)
----------- | ---------------------------------------
`Tensor_G5` | Pixel 10, Pixel 10 Pro, Pixel 10 Pro XL, Pixel 10 Pro Fold
`Tensor_G6` | Pixel 11, Pixel 11 Pro

**Pixel 10a is not available for this on DDP** (the catalog offered it for
automated tests only, without Device Streaming, on 2026-12-04). If the user
asks for it, say so, do not reserve it, and offer a Pixel 10 family device
from the table (same `Tensor_G5` chip) or a phone connected over USB.

Other Pixel 11 models can also be used if the catalog offers them for Device
Streaming; the benchmark script checks the SoC match itself. For an app that
ships both `Tensor_G5` and `Tensor_G6` builds, step 7 needs one session per SoC,
one after the other.

## Workflow

1.  **Do the device-free work first**, so billed device time covers only the
    device steps: `check_compiled.py` on every model, any compile, and for step
    7 the app build (`install_and_verify.py` builds the bundle, so run the
    project's Gradle build once before reserving).
2.  **Tell the user in one message and wait for approval:**
    -   device time is billed to their Google Cloud project (name it);
    -   the device, and the estimated session length;
    -   their model, `benchmark_model` and the dispatch library (step 3), or
        their app (step 7), are uploaded to a Google-managed device. The
        benchmark script deletes its files on the device afterwards.
3.  **Estimate the session length** and set it when reserving (the
    reservation's `ttl`, for example `"ttl": "900s"`; DDP's default is 15
    minutes). One benchmark of a model up to a few hundred MB, with tile time,
    usually takes under 5 minutes; add time for a CPU baseline of a large model
    or several runs. Step 7 with a prebuilt app usually takes under 5 minutes.
    If more time is needed later, extend with
    `developer-device-platform-device-streaming` (ask the user first; it adds
    cost).
4.  **Reserve and connect** with `developer-device-platform-device-streaming`.
    Keep its Python environment separate from this skill's compile venv. It
    prints the ADB address `localhost:<port>`.
5.  **Run the step with the explicit serial** (also needed when a USB phone is
    attached too):

    ```bash
    python3 SKILL_DIR/scripts/benchmark_on_device.py --model <compiled.tflite> --serial localhost:<port> [...]
    python3 SKILL_DIR/scripts/install_and_verify.py --project <app project> --serial localhost:<port> [...]
    ```

    The ADB connection must stay up while the script runs; this is the one
    background process this skill allows.
6.  **Cancel the session right after the step finishes or fails** with
    `developer-device-platform-device-streaming` ("Stopping a Device Session"),
    which also stops its ADB connection. Keep it only if the user asked to, and
    report the session name and that it was cancelled.

## Plan only or dry run

Never reserve a device. Show the handoff to
`developer-device-platform-device-streaming` as a step, use `localhost:<port>`
as the serial in the commands, include the billing and upload notes from
workflow step 2, and end by asking the user to approve them before any device
is reserved.

## What differs from a USB phone

- **TPU energy** usually reports `unavailable` on DDP devices (the device does
  not expose its power monitor to the shell). Latency and TPU tile time are
  unaffected; say so in the report's Notes.
- **Pixel 10 family:** the log can show `Skipped applying
  edgetpu_performance_mode ... older southbound runtime version` (seen on the
  Pixel 10 Pro family and on a Pixel 10 with Android 16). The requested TPU
  performance mode is not applied on these devices, so latency can be higher
  than on a phone with newer system software. The run is still valid; mention
  it in the Notes when the benchmark reports it.
- If the connection drops mid-run, see the "adb and device" table in
  `troubleshooting.md`.

## LiteRT-LM bundles

The workflow above applies to `benchmark_litertlm.py` too
([litertlm-benchmark.md](litertlm-benchmark.md)), with these differences:

- **Device:** pick it from the bundle's SoC (`inspect_litertlm.py`) with the
  table in [Devices](#devices).
- **Upload notice:** the bundle (often several GB), the LiteRT-LM runtime and
  any image/audio input are uploaded to the Google-managed phone; the script
  deletes them afterwards.
- **Session length:** budget the push plus, per scenario, `--runs` x (one run
  + `--cooldown`). Observed on 2026-12-04: pushing a 2.6 GB bundle took about
  2 minutes and a 5.5 GB bundle about 6 minutes; one run (load, prefill,
  decode) took 30-60 s; text plus image plus audio on a 5.5 GB bundle took
  about 13 minutes after the push. Reserve with some margin (for example
  30-40 minutes), push once and run all scenarios in one call, and cancel as
  soon as it finishes.
- **Run:**

  ```bash
  python3 SKILL_DIR/scripts/benchmark_litertlm.py --model <bundle.litertlm> --serial localhost:<port> [...]
  ```

- **Build:** DDP phones can run other system builds than retail phones;
  report the build line from the report header and do not compare numbers
  across builds without saying so.
