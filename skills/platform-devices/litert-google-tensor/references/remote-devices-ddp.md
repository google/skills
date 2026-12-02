# Remote Pixel on Developer Device Platform (DDP)

Use a remote physical Pixel from Google Cloud's Developer Device Platform
([Device Streaming](https://docs.cloud.google.com/device-streaming/docs/overview.md.txt))
for step 3 (benchmark) and step 7 (install and check the app) when the user has
no qualifying Pixel connected over USB, or asks to use DDP / Google Cloud.

This skill does not reserve devices itself. The
`developer-device-platform-basics` skill handles Google Cloud sign-in, the
device catalog, reservation, the ADB connection and cancellation. This page
only adds what this skill needs on top: which devices to pick, what to tell the
user, and how to run the scripts.

## Contents

- [Requirements](#requirements): Lines 22-35
- [Devices](#devices): Lines 37-56
- [Workflow](#workflow): Lines 58-93
- [Plan only or dry run](#plan-only-or-dry-run): Lines 95-99
- [What differs from a USB phone](#what-differs-from-a-usb-phone): Lines 101-112

## Requirements

- The `developer-device-platform-basics` skill. If it is not installed, do not
  write your own DDP commands or ADB tunnel. Finish the steps that need no
  device (step 1 checks, step 2 compile, `--dry-run`, steps 5-6), then give the
  user this command and say the agent may need a restart to load the skill:

  ```bash
  npx skills add google/skills --skill developer-device-platform-basics
  ```

- A Google Cloud project with billing enabled. Device time is billed to the
  user's project.
- `adb` on PATH, as for a USB phone.

## Devices

Pick the device from the **model's SoC stamp** (`check_compiled.py`), then find
its catalog ID in the live DDP catalog with `developer-device-platform-basics`
(never from memory). The device must be physical and support Device Streaming.

Model SoC   | DDP devices to use (checked 2026-11-27)
----------- | ---------------------------------------
`Tensor_G5` | Pixel 10 Pro, Pixel 10 Pro XL, Pixel 10 Pro Fold
`Tensor_G6` | Pixel 11

**Pixel 10 and Pixel 10a are not available for this skill on DDP right now.**
If the user asks for one of them, say exactly that, do not reserve it, and
offer a Pixel 10 Pro / Pro XL / Pro Fold (same `Tensor_G5` chip), a Pixel 11
for `Tensor_G6` builds, or a phone connected over USB.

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
    If more time is needed later, extend with `developer-device-platform-basics`
    (ask the user first; it adds cost).
4.  **Reserve and connect** with `developer-device-platform-basics`. Keep its
    Python environment separate from this skill's compile venv. It prints the
    ADB address `localhost:<port>`.
5.  **Run the step with the explicit serial** (also needed when a USB phone is
    attached too):

    ```bash
    python3 SKILL_DIR/scripts/benchmark_on_device.py --model <compiled.tflite> --serial localhost:<port> [...]
    python3 SKILL_DIR/scripts/install_and_verify.py --project <app project> --serial localhost:<port> [...]
    ```

    The ADB connection must stay up while the script runs; this is the one
    background process this skill allows.
6.  **Cancel the session right after the step finishes or fails** with
    `developer-device-platform-basics` ("Stopping a Device Session"), which also
    stops its ADB connection. Keep it only if the user asked to, and report the
    session name and that it was cancelled.

## Plan only or dry run

Never reserve a device. Show the handoff to `developer-device-platform-basics`
as a step, use `localhost:<port>` as the serial in the commands, and include the
billing and upload notes from workflow step 2.

## What differs from a USB phone

- **TPU energy** usually reports `unavailable` on DDP devices (the device does
  not expose its power monitor to the shell). Latency and TPU tile time are
  unaffected; say so in the report's Notes.
- **Pixel 10 Pro family:** the log can show `Skipped applying
  edgetpu_performance_mode ... older southbound runtime version`. The requested
  TPU performance mode is not applied on these devices, so latency can be higher
  than on a phone with newer system software. Mention it in the Notes when the
  benchmark lists it under unexpected log lines.
- If the connection drops mid-run, see the "adb and device" table in
  `troubleshooting.md`.
