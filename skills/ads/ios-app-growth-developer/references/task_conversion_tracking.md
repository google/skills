# iOS Conversion Tracking & Firebase Analytics Playbook

Complete guide and workflow for Google Analytics for Firebase (GA4F) on iOS,
covering base dependency setup, SDK updates and migrations, configuration file
placement (`GoogleService-Info.plist`), initialization, online sales and
ecommerce conversion events, screen tracking, and real-time event verification.

## Workflow Checklist

Ensure the pre-flight iOS directory check in `SKILL.md` has passed before
starting Step 1.

-   [ ] **[Step 1](#step-1-upfront-discovery-sub-task-dispatch)** (Lines
    34–119): Ingest conversion goals (prompt or optional Ads MCP), run
    `scripts/discover_and_validate.sh` (`--conversion_tracking` and/or
    `--sdk_management`), check `FRAMEWORK_CHECK`, & read matching
    `knowledge_ios_*.md` guide(s)
-   [ ]
    **[Step 2](#step-2-confirmation-gate-dirty-target-files-or-missing-plist)**
    (Lines 121–140): Confirmation gate (only on uncommitted target files or
    missing `GoogleService-Info.plist`)
-   [ ]
    **[Step 3](#step-3-apply-sdk-configuration-event-edits-before-building)**
    (Lines 142–176): Apply all dependency, plist, `FirebaseApp.configure()`, &
    event logging edits before `xcodebuild`
-   [ ] **[Step 4](#step-4-build-verify-console-logs-clean-up-debug-flags)**
    (Lines 178–202): Build with `xcodebuild`, run
    `scripts/verify_on_simulator.sh --conversion_tracking` when Simulator is
    available, & clean up debug flags
-   [ ] **[Step 5](#step-5-verification-artifact-concise-summary)** (Lines
    204–223): Write `verification_report.md` & output concise `## Summary` per
    `SKILL.md`

## Step 1: Upfront Discovery & Sub-Task Dispatch

### 1. Ingest Target Conversions & Run Upfront Discovery

1.  **Ingest Target Conversions (Prompt or Optional Companion Ads MCP)**: Accept
    conversion events, screens, or SDK setup/upgrade goals from the user prompt.
    If the user asks to implement missing Google Ads app conversions without
    specifying concrete events, query `search_missing_app_conversions` in the
    companion Google Ads MCP server when configured (calling `list_ads_accounts`
    first if `externalCustomerId` is unknown, and passing
    `os: "OPERATING_SYSTEM_IOS"`). If no target events or SDK tasks are
    specified and the MCP server is not configured, ask the user which events or
    funnels to instrument.
2.  **Run Upfront Discovery**: Run `scripts/discover_and_validate.sh` from the
    iOS project root (`{artifact_dir}` must be outside the app repo; pass
    `--sdk_management` for first-time SDK setup or version/package-manager
    upgrades, `--conversion_tracking` for event/screen/consent instrumentation,
    or **both flags** when both apply; skip if it already ran with those flags
    during a combined deep link + conversion tracking task):

    ```bash
    bash "scripts/discover_and_validate.sh" --conversion_tracking --sdk_management "{artifact_dir}"
    ```

    This single command outputs `GIT_STATUS`, `FRAMEWORK_CHECK`,
    `FIREBASE_PROJECT_STATE` (package manifests, `IPHONEOS_DEPLOYMENT_TARGET`,
    `GoogleService-Info.plist` keys, `FirebaseAppDelegateProxyEnabled`, and
    existing Firebase call sites), `SCREEN_FILES` (capped screen file list when
    `--conversion_tracking` is passed), `LATEST_FIREBASE_IOS_SDK` (latest
    `firebase-ios-sdk` GitHub release tag, so you do not need to re-run `curl`),
    `BUILD_TARGETS`, `SIMULATOR_UDID` (pre-booted), and `APP_IDENTIFIERS`.

### 2. Supported Languages & Platforms (`FRAMEWORK_CHECK`)

*   **iOS:** Swift and Objective-C (Swift Package Manager, CocoaPods).

> [!WARNING]
>
> **Unsupported App Frameworks**
>
> Cross-platform app frameworks such as **Unity**, **Flutter**, and **React
> Native** (along with Cordova, Capacitor, or Xamarin/.NET MAUI) **are not
> supported** by this skill. If `FRAMEWORK_CHECK` reports
> `UNSUPPORTED_FRAMEWORK_MARKER` (`pubspec.yaml`, `package.json`, or Unity
> `ProjectSettings/`), **do not** edit native Xcode wrapper projects
> (`ios/Runner.xcodeproj`, etc.) — stop and direct the developer to the
> framework-specific plugin (`firebase_analytics` for Flutter,
> `@react-native-firebase/analytics` for React Native, Firebase Unity SDK for
> Unity).

### 3. Prerequisites & Sub-Task Dispatch

An active Firebase project
[linked to a Google Analytics property](https://support.google.com/analytics/answer/9289234)
is required (see the
[firebase-basics](https://github.com/firebase/agent-skills/tree/main/skills/firebase-basics)
skill for CLI login and
`npx -y firebase-tools@latest apps:sdkconfig IOS <App-ID>` when available).
Identify the requested GA4F workflow from `FIREBASE_PROJECT_STATE` and **read
the corresponding knowledge reference(s) before making edits** (if instrumenting
events or screens in an app where GA4F is not yet configured, complete **SDK
Setup** first):

*   **SDK Setup** (first-time GA4F integration):
    [knowledge_ios_setup.md](knowledge_ios_setup.md)
*   **SDK Update** (upgrading an existing Firebase Analytics SDK or migrating
    `10.x` / `11.x` → `12.x` / `13.x` or CocoaPods → SPM):
    [knowledge_ios_sdk_update.md](knowledge_ios_sdk_update.md)
*   **SDK Usage** (events, user properties, screens, and consent):
    *   **Online Sales & Ecommerce Conversion Events** (recommended 14 ecommerce
        events): [knowledge_ios_ecommerce.md](knowledge_ios_ecommerce.md)
    *   **Custom Conversion Events**: `Analytics.logEvent(_:parameters:)`
        (Swift) / `[FIRAnalytics logEventWithName:parameters:]` (Obj-C) using
        `snake_case` names (≤ 40 chars, starting with a letter, never using
        reserved `firebase_`, `google_`, or `ga_` prefixes).
    *   **Track Screens**:
        [knowledge_ios_screen_views.md](knowledge_ios_screen_views.md)
    *   **Set User Properties**: `Analytics.setUserProperty(_:forName:)` (≤ 24
        chars `snake_case` name, ≤ 36 chars value).
    *   **Configure Consent Mode**: `Analytics.setConsent([.analyticsStorage:
        .granted, .adStorage: .granted, .adUserData: .granted,
        .adPersonalization: .granted])` (or `.denied` per user choice).

To customize event logging and configure advanced behaviors beyond the bundled
guides, consult
[Get started with Google Analytics for iOS+](https://firebase.google.com/docs/analytics/ios/get-started).

## Step 2: Confirmation Gate (Dirty Target Files or Missing Plist)

Ask the user **only** when one of the conditions below applies (otherwise
proceed directly to Step 3):

1.  **Target Files Have Uncommitted Git Changes** (`GIT_STATUS`):
    1.  `(Recommended) Continue and apply changes alongside existing edits`
    2.  `Stash existing changes first ("git stash push -m 'Temporarily stashing
        changes to work on app growth'")`
    3.  `Abort current operation`
2.  **Missing `GoogleService-Info.plist` During First-Time Setup**:
    *   Use `FIREBASE_PROJECT_STATE` to check whether `GoogleService-Info.plist`
        exists and `<key>BUNDLE_ID</key>` matches `BUNDLE_ID` with
        `IS_ANALYTICS_ENABLED` not `<false/>`.
    *   If missing and Firebase CLI (`npx -y firebase-tools@latest`) cannot
        fetch it, ask the user for the path to `GoogleService-Info.plist` (or if
        non-interactive, complete code/dependency setup and flag adding
        `GoogleService-Info.plist` under **Pending Firebase / Analytics
        Follow-Ups**). **Never fabricate placeholder `GOOGLE_APP_ID` or API
        keys.**

## Step 3: Apply SDK, Configuration, & Event Edits Before Building

Batch all dependency, plist, initialization, and event logging edits before
running `xcodebuild` so the project normally compiles once (unless executing
10-screen build checkpoints in
[knowledge_ios_screen_views.md](knowledge_ios_screen_views.md)):

*   **Match Existing Package Manager**: Add/update `firebase-ios-sdk` in the
    project's active manager (`Package.swift` / Xcode SPM package references or
    `Podfile`) rather than mixing CocoaPods and SPM. For SPM projects on Xcode
    26.2+ (targeting watchOS 8.0+ / macOS 11.0+ when applicable), use
    `LATEST_FIREBASE_IOS_SDK` (`13.x`); for SPM projects on Xcode 16.2–26.1 (or
    targeting watchOS < 8.0 / macOS < 11.0) and for `Podfile` (CocoaPods)
    projects, cap at `12.x` (the final major version published to CocoaPods) or
    migrate to SPM per
    [knowledge_ios_sdk_update.md](knowledge_ios_sdk_update.md).
*   **Single Entry-Point Initialization (`FirebaseCore`)**: When configuring
    Firebase for the first time (and external `firebase-basics` docs are not
    loaded), `import FirebaseCore` (`@import FirebaseCore;` in Obj-C) and call
    `FirebaseApp.configure()` **exactly once** at startup (`init()` on the
    SwiftUI `@main App` struct or
    `application(_:didFinishLaunchingWithOptions:)` in `AppDelegate` / initial
    `SceneDelegate` setup — never in multiple entry points, which crashes at
    launch).
    *   **Deferred `GoogleService-Info.plist` Guard**: Only when
        `GoogleService-Info.plist` is not yet in the app bundle (deferred to the
        developer in Step 2), guard startup with `if
        Bundle.main.path(forResource: "GoogleService-Info", ofType: "plist") !=
        nil { FirebaseApp.configure() }` (and log a clear warning in the `else`
        branch) so Simulator launches do not crash on startup (critical in
        combined deep-link verification runs), and flag supplying
        `GoogleService-Info.plist` under **Pending Firebase / Analytics
        Follow-Ups**. When `GoogleService-Info.plist` is already present, call
        `FirebaseApp.configure()` unconditionally so broken target membership
        fails loudly instead of silently disabling analytics.

## Step 4: Build, Verify Console Logs, & Clean Up Debug Flags

1.  **Build**: Using `BUILD_CONTAINER`, `MAIN_SCHEME`, and `SIMULATOR_UDID` from
    Step 1, compile the app target (`-quiet` saves diagnostics to
    `{artifact_dir}/build.log`):

    ```bash
    xcodebuild {build_container} -scheme {main_scheme} -destination 'platform=iOS Simulator,id={device_udid}' -quiet build > "{artifact_dir}/build.log" 2>&1; echo "BUILD_EXIT=$?"
    ```

    *(Fall back to `-destination 'generic/platform=iOS Simulator'` if no
    Simulator UDID is available. On `BUILD_EXIT != 0`, inspect
    `{artifact_dir}/build.log`, fix errors, and rebuild.)*

2.  **Simulator Debug Logging & Cleanup**: When `SIMULATOR_UDID` and `APP_PATH`
    are available, run `scripts/verify_on_simulator.sh --conversion_tracking` to
    install `.app`, launch with `-FIRDebugEnabled`, and query
    `FIREBASE_DEBUG_LOGS`:

    ```bash
    bash "scripts/verify_on_simulator.sh" --conversion_tracking "{artifact_dir}" "{device_udid}" "{bundle_id}" "{app_path}"
    ```

    **Never leave `-FIRDebugEnabled` persisted in committed `.xcscheme` files**
    after verification finishes.

## Step 5: Verification Artifact & Concise Summary

Delete temporary `build.log` files, write
`{artifact_dir}/verification_report.md`, and print the chat `## Summary` using
the unified templates in `SKILL.md` (`## Verification Report & Summary Output`):

*   Include `## Overall Status` (with `### Conversion Tracking Events` listing
    conversion events or screens fixed/implemented or verified as already
    present, and `### Firebase SDK Status`) and `## Files Modified & Rationale`
    in `verification_report.md` (referencing
    `{artifact_dir}/firebase_analytics_screens_plan.md` when screen tracking
    ran; mark existing unchanged events as `✓ Verified (already present)`,
    events confirmed in Simulator console logs as
    `✓ Fixed & verified (runtime log)`, and interactive funnel events verified
    via build + static schema checks as `✓ Implemented (build + schema)`).
*   Surface the Firebase SDK setup or version upgrade (`{old} -> {new}`) and all
    implemented conversion/screen-view events directly in the first (`Coverage`)
    bullet of `## Summary`, and remind the user under **Pending Firebase /
    Analytics Follow-Ups** to link Firebase to Google Ads and import newly added
    GA4 conversion events as Google Ads conversion actions when applicable.
