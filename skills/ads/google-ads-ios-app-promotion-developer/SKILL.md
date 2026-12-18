---
name: google-ads-ios-app-promotion-developer
description: >-
  Routes and executes native iOS deep linking, URL routing, and Google
  Analytics for Firebase (GA4F) conversion tracking tasks in Swift and
  Objective-C. Use when implementing iOS Universal Links or custom URL schemes,
  validating or generating Apple App Site Association (AASA) files, configuring
  Associated Domains, matching URLs against routing patterns, verifying deep
  links on the iOS Simulator, or setting up, updating, and instrumenting the
  native iOS Firebase Analytics SDK in Swift or Objective-C (screen views,
  online sales, ecommerce, or conversion events). Strictly native iOS only —
  don't use or load for Android, web frontend routing, Flutter, Dart, React
  Native, Unity, Cordova, Capacitor, or Xamarin/.NET MAUI.
compatibility: >-
  Requires macOS with Xcode command-line tools for building and Simulator
  verification. Conversion tracking tasks optionally use the Firebase CLI to
  fetch app configuration.
metadata:
  version: "1.0.1"
  category: GoogleAds
  publisher: google
---

# Google Ads iOS App Promotion Developer

Route and execute developer tasks for iOS deep linking and Google Analytics for
Firebase (GA4F) conversion tracking.

## Execution Rules

-   **1-Line Summary Before Terminal Commands**: Print a concise 1-line summary
    to the user before running a terminal command (e.g., *"Building the app for
    the iOS Simulator..."*).
-   **Asking the User**: For multiple-choice decisions, use a structured
    question tool if your environment has one (list `(Recommended)` first); for
    open-ended inputs (such as file or project paths) or when no structured tool
    exists, ask in plain text and wait for the answer.
-   **Prefer Guidance Over Rules**: Line counts, turn budgets, and "single
    command" hints in the task references describe the efficient path, not hard
    limits. If a step cannot be completed as written (tool missing, command
    fails, no test target, etc.), use the fallback given in that step; if none
    is given, pick the simplest alternative and note it in the final report
    rather than stopping.

## Pre-Flight iOS Directory Check

Before running project commands or searching directories, check whether the
immediate current directory (`.` only — do not search subdirectories, parent
directories, or external paths, which risks targeting the wrong app checkout)
contains an iOS project (`*.xcodeproj`, `*.xcworkspace`, `Package.swift`, or
`Info.plist`). If not, immediately stop and ask the user in plain text for the
iOS project path; once provided, `cd` into it and re-verify.

## Task Dispatch

Identify developer intent and read the corresponding task playbook before
searching directories or running project commands (if a request combines deep
linking and conversion tracking, load both playbooks, batch all edits before
compiling, and produce one combined report and summary):

-   **Deep Linking**: Universal Links, custom schemes, routing synthesis, AASA
    validation and remediation →
    [iOS deep link integration playbook](references/task_deeplink_integration.md)
-   **Conversion Tracking (GA4F)**: Google Analytics for Firebase iOS SDK setup
    and updates, `GoogleService-Info.plist` configuration, initialization,
    online sales and ecommerce conversion events, screen view tracking, and
    real-time event verification →
    [iOS conversion tracking playbook](references/task_conversion_tracking.md)

## Verification Report & Summary Output

When implementation and verification finish (and only when edits or validations
were executed rather than aborted at a confirmation gate), write
`{artifact_dir}/verification_report.md` (`{artifact_dir}` must be outside the
iOS app repository, e.g., `/tmp` or your environment's scratch/artifact
directory), delete temporary `.orig`, `build.log`, and `xctest.log` files, and
print a concise `## Summary` in chat.

-   **Outcome-Focused, Plain-English Reporting**: Never expose raw internal
    validator enum names (`EXISTENCE`, `APP_IDENTIFIER`, `HTTPS_ACCESSIBILITY`,
    `NON_REDIRECT`, `FILE_FORMAT`, `MATCH`, `NO_MATCH`, `EXCLUDED`) or internal
    test instrumentation (`DeepLinkVerification` or `#if DEBUG` log predicates)
    in `verification_report.md` or `## Summary`.

1.  **Verification Report (`{artifact_dir}/verification_report.md`)** — Always
    include `## Overall Status` at the top (with each applicable subsection
    below: all three when a request combines deep linking and conversion
    tracking) and `## Files Modified & Rationale` at the bottom, plus each
    detail section that applies to the completed task:

    ````markdown
    ## Overall Status

    ### URL Verification

    | Pattern (URL Count) | Sample URL | App Setup | Web Setup |
    | :--- | :--- | :--- | :--- |
    | `/{pattern_1}` ({n}) | `{sample_url_1}` | ✓ Verified / ✓ Added & verified / ✗ Failed / ⏭ Skipped | ✓ Ready *(or actionable fixes needed)* |

    ### Conversion Tracking Events

    | Event / Screen | Trigger Location | Key Parameters | Status |
    | :--- | :--- | :--- | :--- |
    | `{event_or_screen_name}` | `{repo_relative_path}` | `{e.g., currency, value, transaction_id, items / screen_name}` | ✓ Fixed & verified *(runtime log)* / ✓ Implemented *(build + schema)* / ✓ Verified *(already present)* |

    ### Firebase SDK Status

    - **SDK & Configuration**: {Initialized Firebase iOS SDK `{version}` | Upgraded Firebase iOS SDK `{old_version}` -> `{new_version}` | Verified existing Firebase iOS SDK `{version}`} ({SPM | CocoaPods}; `GoogleService-Info.plist` & `FirebaseApp.configure()` status; any deployment-target, swizzling, or `FirebaseAnalyticsCore` migration notes)
    - **Runtime Verification**: {Build & `-FIRDebugEnabled` Simulator console verification status, plus any remaining Firebase Console DebugView or App Store Privacy Nutrition Label steps}

    ## AASA File Update Required

    ### `{domain}` - {Update required | New file required | No update required}
    - **Required Web & AASA Changes**: {Summary of failed checks, added/updated path rules with URL counts, and patterns blocked until deployed}
    - **Artifact & Hosting**: Upload [`aasa_for_{domain_underscored}`](file:///{full_absolute_path}) as `apple-app-site-association` (no `.json`) to `https://{domain}/.well-known/apple-app-site-association` (or matched `AASA_SOURCE[{domain}]`), served directly with `HTTP 200 OK`, `Content-Type: application/json`, and no redirects.

    ```diff
    {Up to 50 lines of unified diff or new file contents, appending ... if truncated}
    ```

    ## Simulator Verification Screenshots

    **Tested Sample URL:** `{sample_url_1}` (pattern: `/{pattern_1}`)
    ![{sample_url_1}](file:///{artifact_dir}/screenshot_0.png)

    ## Files Modified & Rationale
    - `{repo_relative_path}`: {Why routing, view, SDK dependency, configuration, or event logging was modified}
    - **Unit Tests & Build**: {Build and test outcome summary, or state why unit tests were skipped}
    ````

2.  **Chat Output (`## Summary` Only — No `## Details` Section)** — Include
    implemented conversion events, screen views, and Firebase SDK setup or
    version upgrades directly in the first (`Coverage`) bullet alongside any
    deep link verification counts, and omit `Pending ...` bullets that do not
    apply:

    ````markdown
    ## Summary
    - **Coverage**: {Include all completed workflows: e.g., "Verified **({verified_count}/{total_count})** URLs working in-app ({skipped_or_failed_note})." and/or "Firebase iOS SDK {initialized at {version} | upgraded {old_version} -> {new_version}}; implemented {events_or_screens_summary}."}
    - **Pending Domain / AASA Updates**:
      - **`{domain}`**: {Actionable fix}. Upload [`aasa_for_{domain_underscored}`](file:///{full_absolute_path}) to `https://{domain}/.well-known/apple-app-site-association` (no `.json`). `https://` Universal Links for this domain will not open the app until deployed.
        ```diff
        {Max 10-line diff snippet, appending ... if longer}
        ```
    - **Pending Firebase / Analytics Follow-Ups**: {Actionable follow-ups such as supplying `GoogleService-Info.plist`, confirming real-time events in Firebase Console DebugView, linking Firebase to Google Ads and importing new GA4 events as Google Ads conversion actions, or updating App Store Privacy Nutrition Labels}
    - **Files Modified**: `{file_1}`, `{file_2}`
    - **Full Report**: See [verification_report.md](file:///{artifact_dir}/verification_report.md) for full details, verification results, and file-by-file rationale.
    ````

## Playbooks, Knowledge Guides, & Helper Scripts

All bundled markdown references and helper scripts live relative to this
`SKILL.md` (when executing helper scripts from inside the iOS project root,
resolve `scripts/...` against the directory containing `SKILL.md`):

-   **Task Playbooks**:
    -   [iOS deep link integration playbook](references/task_deeplink_integration.md)
    -   [iOS conversion tracking playbook](references/task_conversion_tracking.md)
-   **Conversion Tracking Knowledge Guides**:
    -   [iOS GA4F SDK first-time setup guide](references/knowledge_ios_setup.md)
    -   [iOS GA4F SDK update and migration guide](references/knowledge_ios_sdk_update.md)
    -   [iOS online sales and ecommerce events guide](references/knowledge_ios_ecommerce.md)
    -   [iOS screen view logging guide](references/knowledge_ios_screen_views.md)
-   **Helper Scripts**:
    -   [iOS project discovery, local AASA fetcher, and `--conversion_tracking` / `--sdk_management` inspector](scripts/discover_and_validate.sh)
    -   [Local AASA path and query rule matcher](scripts/aasa_path_matcher.py)
    -   [iOS Simulator URL and `--conversion_tracking` log verifier](scripts/verify_on_simulator.sh)
