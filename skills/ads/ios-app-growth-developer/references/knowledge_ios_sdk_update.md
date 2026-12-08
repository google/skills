# Google Analytics for Firebase (GA4F) SDK iOS Update & Upgrade Guide

This guide covers updating and upgrading the Google Analytics for Firebase
(GA4F) SDK in existing iOS applications written in **Swift** or **Objective-C**.
It includes migration pathways for upgrading across major versions (**10.x →
11.x**, **11.x → 12.x**, and **10.x → 12.x**), toolchain requirements, and API
changes.

## Table of Contents

-   [Scope & Framework Support](#scope-framework-support) (Lines 20–49)
-   [Major Version Compatibility Matrix](#major-version-compatibility-matrix) (Lines 53–100)
-   [When to Use This Guide](#when-to-use-this-guide) (Lines 104–117)
-   [Update Steps](#update-steps) (Lines 121–238)
-   [Major Version Migration Pathways](#major-version-migration-pathways) (Lines 242–341)
-   [General Best Practices & Critical Gotchas](#general-best-practices-critical-gotchas) (Lines 345–389)
-   [Build & Runtime Verification](#build-runtime-verification) (Lines 393–422)
-   [Documentation URLs](#documentation-urls) (Lines 426–455)

## Scope & Framework Support

*   **Supported Languages:** **Swift** and **Objective-C**.
*   **Supported UI Frameworks:** SwiftUI and UIKit.
*   **Supported Dependency Managers:** **Swift Package Manager (SPM —
    recommended)** and **CocoaPods (legacy / maintenance)**.

> [!WARNING]
>
> **Unsupported App Frameworks**
>
> Cross-platform application frameworks (such as **Unity**, **Flutter**, **React
> Native**, Cordova, Capacitor, and Xamarin/.NET MAUI) **are NOT supported** by
> this skill.
>
> If the application uses one of these frameworks:
>
> *   **Do NOT** attempt to manually edit native Xcode projects or inject native
>     Apple SDK dependencies directly.
> *   **Direct the developer** to the respective framework-specific package or
>     plugin manager:
>     *   **Flutter:** Use the official
>         [`firebase_analytics`](https://pub.dev/packages/firebase_analytics)
>         package in `pubspec.yaml`.
>     *   **React Native:** Use
>         [`@react-native-firebase/analytics`](https://rnfirebase.io/analytics/usage)
>         via `npm` / `yarn`.
>     *   **Unity:** Use the
>         [Firebase Unity SDK](https://firebase.google.com/docs/unity/setup)
>         `.unitypackage` or Unity Package Manager (UPM).

--------------------------------------------------------------------------------

## Major Version Compatibility Matrix

> [!TIP] **Always Target the Latest SDK Version (Firebase 12.x — Recommended)**
>
> When updating Firebase Analytics, **always aim to upgrade to the latest
> available release (Firebase 12.x)**. Upgrading to the latest release provides:
>
> *   Full compatibility with modern Apple toolchains (Xcode 16.2+, Swift 6.0
>     strict concurrency).
> *   Up-to-date compliance with Apple's Required Reason API rules in underlying
>     utility dependencies, avoiding ITMS-91053 App Store warnings.
> *   Streamlined analytics architecture (unified `FirebaseAnalytics` module
>     without confusing deprecated subspecs).
> *   Access to modern StoreKit 2 and the latest in-app purchase measurement
>     capabilities.
>
> If the application is temporarily constrained by a requirement to support iOS
> 13 or 14 (preventing a bump to iOS 15.0), upgrade to the latest **Firebase
> 11.x** release as an intermediate step, but plan to adopt Firebase 12.x as
> soon as feasible.

Review minimum platform, Xcode, and API requirements before upgrading:

| Requirement | Firebase 10.x (Legacy)                | Firebase 11.x (Maintenance)           | Firebase 12.x           |
: / Change    :                                       :                                       : (Recommended / Latest)  :
| :---------- | :------------------------------------ | :------------------------------------ | :---------------------- |
| **Minimum   | iOS 11.0                              | **iOS 13.0** (Analytics supported     | **iOS 15.0**            |
: iOS         :                                       : 12.0)                                 :                         :
: Target**    :                                       :                                       :                         :
| **Minimum   | tvOS 12.0                             | tvOS 13.0                             | **tvOS 15.0**           |
: tvOS        :                                       :                                       :                         :
: Target**    :                                       :                                       :                         :
| **Minimum   | macOS 10.13                           | macOS 10.15                           | macOS 10.15             |
: macOS       :                                       :                                       :                         :
: Target**    :                                       :                                       :                         :
| **Minimum   | watchOS 6.0                           | watchOS 7.0                           | watchOS 7.0             |
: watchOS**   :                                       :                                       :                         :
| **Xcode /   | Xcode 13.3.1+ (Swift 5.6+)            | Xcode 15.2+ (Swift 5.9+)              | **Xcode 16.2+ (Swift    |
: Swift       :                                       :                                       : 6.0)**                  :
: Toolchain** :                                       :                                       :                         :
| **Swift     | `FirebaseAnalyticsSwift` (deprecated) | **Removed** (merged into              | **Removed**             |
: Extension   :                                       : `FirebaseAnalytics`)                  :                         :
: Module**    :                                       :                                       :                         :
| **ATT /     | `FirebaseAnalyticsWithoutAdIdSupport` | `FirebaseAnalyticsWithoutAdIdSupport` | **Removed** (use        |
: No-IDFA     :                                       : (deprecated in 11.14.0)               : `FirebaseAnalyticsCore` :
: Target**    :                                       :                                       : or `FirebaseAnalytics`  :
:             :                                       :                                       : without                 :
:             :                                       :                                       : `AdSupport.framework`)  :

--------------------------------------------------------------------------------

## When to Use This Guide

*   **Routine Maintenance & Upgrades:** Use this guide when the user asks to
    update, upgrade, or modernize the Google Analytics for Firebase SDK in an
    existing iOS application.
*   **Major Version Upgrades (10.x → 11.x, 11.x → 12.x, 10.x → 12.x):** Use when
    navigating breaking changes, updated minimum deployment targets (iOS 13.0+ /
    15.0+), Swift 6.0 toolchain requirements, or module removals.
*   **CocoaPods to SPM Migration:** Use when transitioning existing iOS projects
    from CocoaPods to Swift Package Manager as CocoaPods transitions to
    maintenance mode.
*   **Privacy & Compliance:** Use when configuring App Tracking Transparency
    (ATT), Apple App Store Privacy Nutrition Labels, or On-Device Conversion
    Measurement (ODM).

--------------------------------------------------------------------------------

## Update Steps

### Step 1: Detect Current SDK Version, Package Manager & iOS Target

Before initiating an update, inspect the project environment:

1.  **Check Minimum iOS Deployment Target:** Open
    `YourApp.xcodeproj/project.pbxproj` or inspect the Target Build Settings in
    Xcode for `IPHONEOS_DEPLOYMENT_TARGET`:
    *   If targeting **Firebase 11.x**: Deployment target must be **iOS 13.0+**.
    *   If targeting **Firebase 12.x**: Deployment target must be **iOS 15.0+**.
2.  **Swift Package Manager (SPM):** Inspect `Package.resolved` (in the project
    root or inside
    `YourApp.xcodeproj/project.xcworkspace/xcshareddata/swiftpm/Package.resolved`):

    ```json
    {
      "identity": "firebase-ios-sdk",
      "state": {
        "version": "10.28.0"
      }
    }
    ```
3.  **CocoaPods:** Inspect `Podfile.lock` for the current version:

    ```yaml
    - FirebaseAnalytics (10.28.0):
    ```

--------------------------------------------------------------------------------

### Step 2: Query Latest Available Version

Use `LATEST_FIREBASE_IOS_SDK` from `scripts/discover_and_validate.sh` (run in
Step 1 of `references/task_conversion_tracking.md`). Only if running standalone
without discovery output, fetch the latest `firebase-ios-sdk` release tag via
GitHub's release API:

```bash
curl -s https://api.github.com/repos/firebase/firebase-ios-sdk/releases/latest | grep '"tag_name":' | sed -E 's/.*"([^"]+)".*/\1/'
```

--------------------------------------------------------------------------------

### Step 3: Apply the Updates

#### Option A: Swift Package Manager (SPM — Recommended)

1.  **Update via Xcode GUI:**
    *   Select the project in the Project Navigator.
    *   Select the app under **Project** > **Package Dependencies**.
    *   Double-click `firebase-ios-sdk` and update the dependency rule (e.g.
        **Up to Next Major Version** or **Exact Version** to
        `<latest_version>`).
    *   Alternatively, choose **File > Packages > Update to Latest Package
        Versions**.
2.  **Update via `Package.swift` (if using Swift Package manifest):**

    ```swift
    .package(url: "https://github.com/firebase/firebase-ios-sdk.git", from: "<latest_version>")
    ```
3.  **Resolve Package Dependencies:**

    ```bash
    xcodebuild -resolvePackageDependencies
    ```

#### Option B: CocoaPods (Legacy / Maintenance)

1.  Open the `Podfile`.
2.  Update the version constraint for `FirebaseAnalytics`:

    ```ruby
    # For Firebase 11.x (or when retaining WithoutAdIdSupport prior to 12.x):
    pod 'FirebaseAnalyticsWithoutAdIdSupport', '~> 11.14.0'

    # For Firebase 12.x+ (WithoutAdIdSupport removed):
    pod 'FirebaseAnalytics', '~> 12.0.0'
    # Or to ensure no IDFA collection without linking AdSupport:
    pod 'FirebaseAnalytics/Core', '~> 12.0.0'
    ```
3.  Execute the CocoaPods update:

    ```bash
    pod update FirebaseAnalytics
    ```

#### Option C: Migrating from CocoaPods to SPM

Because CocoaPods is entering a maintenance phase and Xcode natively supports
SPM, migrating to Swift Package Manager is recommended **when safe for the
project's dependency graph**:

1.  **Guard Against Multi-Pod Deletion (`Podfile` Audit):** Inspect `Podfile`
    before running `pod deintegrate`:

    *   **Firebase-only `Podfile`:** If `Firebase*` (or `GoogleAnalytics*`) pods
        are the *only* dependencies in `Podfile`, deintegrate CocoaPods cleanly:

        ```bash
        pod deintegrate && rm Podfile Podfile.lock
        ```

    *   **Multi-pod `Podfile` (e.g., AppsFlyer, Branch, Alamofire):** **Never**
        delete `Podfile` or run `pod deintegrate` when other third-party SDKs
        still rely on CocoaPods. Either update `FirebaseAnalytics` in `Podfile`
        per **Option B**, or remove only the `Firebase*` pod lines from
        `Podfile` and run `pod install` (keeping `.xcworkspace` intact) before
        adding `firebase-ios-sdk` via SPM.
2.  **Add SPM Package in Xcode:**

    *   Open `.xcworkspace` (if other CocoaPods remain) or `YourApp.xcodeproj`
        (if CocoaPods was fully deintegrated).
    *   Navigate to **File > Add Package Dependencies...**
    *   Enter repository URL:
        `https://github.com/firebase/firebase-ios-sdk.git`.
    *   Select `FirebaseAnalytics` (or `FirebaseAnalyticsCore`, plus other
        required Firebase products) and attach to the main application target.

--------------------------------------------------------------------------------

## Major Version Migration Pathways

Upgrading directly to **Firebase 12.x (Latest)** is strongly recommended for all
active projects:

*   Follow **Pathway 1** (if on 11.x) or **Pathway 3** (if jumping directly from
    10.x) as the **primary recommended path** to reach Firebase 12.x.
*   Use **Pathway 2** (10.x → 11.x) only as an intermediate step if the app is
    temporarily blocked from raising its deployment target to iOS 15.0.

### Pathway 1 (Recommended): Upgrading from 11.x to 12.x

When upgrading from Firebase 11.x to 12.x, execute the following checklist:

1.  **Bump Deployment Target to iOS 15.0+:** Firebase 12 drops support for iOS
    13 and 14. In Xcode, set **Minimum Deployments > iOS** to **15.0** or
    higher.
2.  **Verify Swift 6.0 Toolchain (Xcode 16.2+):** Firebase 12 requires the Swift
    6.0 toolchain. Ensure compilation runs in Xcode 16.2 or later.
3.  **Remove `WithoutAdIdSupport` and `AdIdSupport` Targets:**
    *   *Change:* The `WithoutAdIdSupport` and `AdIdSupport` subspecs/targets,
        along with `FirebaseAnalyticsOnDeviceConversion`, were removed in
        Firebase 12.0.
    *   *Action (SPM):* If the target previously linked
        `FirebaseAnalyticsWithoutAdIdSupport`, update target dependencies to
        `FirebaseAnalytics` (or `FirebaseAnalyticsCore`).
    *   *Action (CocoaPods):* Replace
        `pod 'FirebaseAnalyticsWithoutAdIdSupport'` with
        `pod 'FirebaseAnalytics'` or `pod 'FirebaseAnalytics/Core'`.
    *   *IDFA Compliance:* Ensure `AdSupport.framework` is **NOT** linked in the
        target build phases if the app does not collect IDFA.
4.  **On-Device Conversion Measurement (ODM) Event Data Opt-Out:** Firebase 12
    includes On-Device Conversion Measurement in the default analytics module.
    If the app opts out of event-data conversion measurement, add the following
    to `Info.plist`:

    ```xml
    <key>GOOGLE_ADS_ON_DEVICE_CONVERSION_EVENT_DATA_ENABLED</key>
    <false/>
    ```

--------------------------------------------------------------------------------

### Pathway 2 (Intermediate): Upgrading from 10.x to 11.x

When upgrading from Firebase 10.x to 11.x:

1.  **Bump Deployment Target to iOS 13.0+:** Firebase 11 drops support for iOS
    11 and 12. Update the target deployment to **iOS 13.0** or higher.
2.  **Remove `FirebaseAnalyticsSwift` Imports:**

    *   *Change:* The deprecated `FirebaseAnalyticsSwift` module was removed in
        Firebase 11.0. All Swift extensions and SwiftUI view helpers were merged
        directly into `FirebaseAnalytics`.
    *   *Action:* Search the codebase for `import FirebaseAnalyticsSwift` and
        replace with:

        ```swift
        // ❌ Removed in 11.0:
        // import FirebaseAnalyticsSwift

        // ✅ Unified module:
        import FirebaseAnalytics
        ```
    *   Remove `FirebaseAnalyticsSwift` from the `Podfile` or SPM dependencies.
3.  **App Store Privacy Disclosures (Manual Nutrition Labels):**

    *   *No Bundled Data Collection Manifest:* Neither `FirebaseAnalytics` nor
        `GoogleAppMeasurement` bundles a privacy manifest declaring collected
        data types (`NSPrivacyCollectedDataTypes`), because analytics data
        collection depends entirely on the app's specific implementation (custom
        events, user properties, whether `AdSupport` is linked, etc.).
    *   *Underlying Utility Manifests:* Low-level utility dependencies (such as
        `FirebaseCore` and `GoogleUtilities`) bundle minimal manifests strictly
        to declare Apple's Required Reason APIs (e.g. `UserDefaults` access) to
        prevent submission warnings (`ITMS-91053`).
    *   *Developer Action:* The developer must declare the app's analytics data
        collection in **App Store Connect (Privacy Nutrition Labels)**. Refer to
        the official
        [Google Analytics App Store Disclosures Guide](https://support.google.com/analytics/answer/10285841)
        and
        [Firebase Data Disclosure Guide](https://firebase.google.com/docs/ios/app-store-data-collection)
        to complete disclosures for categories such as User ID, Product
        Interaction, Purchase History, and Coarse Location.

--------------------------------------------------------------------------------

### Pathway 3 (Recommended Direct Jump): Upgrading Directly from 10.x to 12.x

When skipping Firebase 11 to move directly from 10.x to 12.x, apply the combined
requirements:

1.  **Bump iOS Deployment Target from iOS 11/12 directly to iOS 15.0+**.
2.  **Use Xcode 16.2+ with Swift 6.0 Toolchain**.
3.  **Remove `import FirebaseAnalyticsSwift`** (use `import FirebaseAnalytics`).
4.  **Replace `FirebaseAnalyticsWithoutAdIdSupport`** with `FirebaseAnalytics`
    or `FirebaseAnalyticsCore`.
5.  **Swift 6 Concurrency Compliance**: Ensure `[String: Any]` event parameter
    dictionaries are constructed locally within function scope or isolated to
    `@MainActor` to satisfy strict concurrency checks.

--------------------------------------------------------------------------------

## General Best Practices & Critical Gotchas

### 1. Disable Method Swizzling for SwiftUI Apps

*   **Background:** Firebase Analytics automatically swizzles
    `UIApplicationDelegate` by default. In SwiftUI applications using
    `@UIApplicationDelegateAdaptor`, automatic swizzling can interfere with app
    lifecycle events and cause duplicate initializations.
*   **Action:** In `Info.plist`, ensure `FirebaseAppDelegateProxyEnabled` is
    explicitly set to `false`:

    ```xml
    <key>FirebaseAppDelegateProxyEnabled</key>
    <false/>
    ```

### 2. Repeated Items Array in Ecommerce Events

*   **Background:** GA4 ecommerce requires item parameters to be passed inside
    the repeated `AnalyticsParameterItems` array of dictionaries
    (`[[String: Any]]`). Flat event-level item parameters are ignored by Google
    Analytics.
*   **Action:** Verify that all ecommerce event logging follows the GA4 format.
    Refer to [knowledge_ios_ecommerce.md](knowledge_ios_ecommerce.md) for
    complete Swift and Objective-C examples.

### 3. StoreKit 2 & In-App Purchases (IAP) Tracking

*   **StoreKit 2 (Digital IAP):** For StoreKit 2 transactions on iOS 15+, use
    `Analytics.logTransaction(transaction)` before calling
    `transaction.finish()`.
*   **Manual IAP Logging (12.5.0+):** Firebase 12.5.0 added support for manually
    logging in-app purchase events using `Analytics.logEvent(...)`.
*   **Physical Online Sales:** For physical goods or external checkout, log
    `AnalyticsEventPurchase` with `AnalyticsParameterTransactionID`.

### 4. Configuration File & App ID Verification

*   **Background:** Upgraded SDK releases validate configuration file integrity
    on initialization.
*   **Action:** Open `GoogleService-Info.plist` and confirm:
    1.  `<key>GOOGLE_APP_ID</key>` is present with format
        `1:<project_number>:ios:<hash>`.
    2.  `<key>BUNDLE_ID</key>` matches the app target's Bundle Identifier.
    3.  `<key>IS_ANALYTICS_ENABLED</key>` is not set to `<false/>`.

--------------------------------------------------------------------------------

## Build & Runtime Verification

1.  **Compile the Updated Project:** Run an incremental iOS Simulator build
    using `{build_container}`, `{main_scheme}`, and `{device_udid}` from
    discovery (aligned with Step 4 of `references/task_conversion_tracking.md`):

    ```bash
    xcodebuild {build_container} -scheme {main_scheme} -destination 'platform=iOS Simulator,id={device_udid}' -quiet build > "{artifact_dir}/build.log" 2>&1; echo "BUILD_EXIT=$?"
    ```

    *(Fall back to `-destination 'generic/platform=iOS Simulator'` if no
    Simulator UDID is available.)*
2.  **Enable DebugView in Xcode Scheme:**

    *   Choose **Product > Scheme > Edit Scheme...**
    *   Select **Run (Debug)** from the left sidebar, then select the
        **Arguments** tab.
    *   Under **Arguments Passed On Launch**, click **+** and add
        `-FIRDebugEnabled`.
3.  **Inspect in Firebase Console:** Run the app on a simulator or test device.
    Open the Firebase Console, go to **Analytics > DebugView**, and confirm that
    events and parameters arrive in real time.
4.  **Verify Required Reason APIs in Xcode Privacy Report:** In Xcode, select
    **Product > Archive**, select the archive in the Organizer, and click
    **Generate Privacy Report** to confirm that Required Reason APIs (such as
    `UserDefaults` access from underlying Firebase utility dependencies) are
    recognized without submission warnings (`ITMS-91053`). Note that Analytics
    data collection must still be completed separately in App Store Connect.
5.  **Production Cleanup:** Remove `-FIRDebugEnabled` or pass
    `-FIRDebugDisabled` before submitting the app build to App Store Connect.

--------------------------------------------------------------------------------

## Documentation URLs

| Resource    | Action             | Doc URL                                                                                              |
| :---------- | :----------------- | :--------------------------------------------------------------------------------------------------- |
| Firebase    | View All Release   | <https://firebase.google.com/support/release-notes/ios>                                              |
: Apple SDK   : Notes & Changelogs :                                                                                                      :
: Release     :                    :                                                                                                      :
: Notes       :                    :                                                                                                      :
| Firebase    | Inspect Releases,  | <https://github.com/firebase/firebase-ios-sdk>                                                       |
: Apple SDK   : Tags & Issues      :                                                                                                      :
: GitHub Repo :                    :                                                                                                      :
| Swift       | Swift Event &      | <https://firebase.google.com/docs/reference/swift/firebaseanalytics/api/reference/Constants>         |
: Analytics   : Parameter          :                                                                                                      :
: Constants   : Reference          :                                                                                                      :
: Reference   :                    :                                                                                                      :
| Objective-C | Objective-C Event  | <https://firebase.google.com/docs/reference/ios/firebaseanalytics/api/reference/Constants>           |
: Analytics   : & Param Reference  :                                                                                                      :
: Constants   :                    :                                                                                                      :
: Reference   :                    :                                                                                                      :
| On-Device   | ODM &              | <https://firebase.google.com/docs/analytics/faq-and-troubleshooting#analytics-odm2-sdk-refactor-ios> |
: Measurement : WithoutAdIdSupport :                                                                                                      :
: & Migration : Migration          :                                                                                                      :
: FAQ         :                    :                                                                                                      :
| App Store   | Privacy Manifests  | <https://firebase.google.com/docs/ios/app-store-data-collection>                                     |
: Data        : & Nutrition Labels :                                                                                                      :
: Collection  :                    :                                                                                                      :
: Guide       :                    :                                                                                                      :
| GA4         | Official Event     | <https://support.google.com/analytics/answer/9267735>                                                |
: Recommended : Specifications     :                                                                                                      :
: Events      :                    :                                                                                                      :
