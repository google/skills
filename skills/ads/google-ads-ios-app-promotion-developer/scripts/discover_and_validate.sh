#!/bin/bash
# Performs upfront iOS project discovery, build-setting resolution, Simulator
# pre-boot, AASA fetching with local HTTP header checks, and optional
# Firebase/GA4F project & latest SDK version inspection.
#
# Usage:
#   bash discover_and_validate.sh [--conversion_tracking] [--sdk_management] \
#     "<artifact_dir>" ["<domain1>" "<domain2>" ...]

set -u

usage() {
  cat <<'EOF'
Usage:
  bash discover_and_validate.sh [--conversion_tracking] [--sdk_management] <artifact_dir> [domain1 domain2 ...]

Performs upfront iOS project discovery, build-setting resolution, Simulator
pre-boot, local AASA domain fetching and HTTP checks, and optional
Firebase/GA4F inspection.

Arguments:
  artifact_dir           Directory outside the iOS repo where fetched AASA files
                         and pre-edit .orig baselines are saved (defaults to /tmp).
  domain...              Zero or more Universal Link domains (e.g., shop.example.com)
                         to fetch and inspect locally against Apple AASA requirements.

Options:
  --conversion_tracking  Inspect Firebase/GA4F configuration and screen files.
  --sdk_management       Inspect Firebase/GA4F dependencies and latest release.
  -h, --help             Show this help message and exit without side effects.
EOF
}

conversion_tracking=0
sdk_management=0
positional=()

while (( $# > 0 )); do
  case "$1" in
    -h|--help)
      usage
      exit 0
      ;;
    --conversion_tracking|--conversion-tracking)
      conversion_tracking=1
      shift
      ;;
    --sdk_management|--sdk-management)
      sdk_management=1
      shift
      ;;
    --)
      shift
      while (( $# > 0 )); do
        positional+=("$1")
        shift
      done
      ;;
    *)
      positional+=("$1")
      shift
      ;;
  esac
done

readonly ARTIFACT_DIR="${positional[0]:-/tmp}"
if (( ${#positional[@]} > 1 )); then
  domains=("${positional[@]:1}")
else
  domains=()
fi
readonly EXCLUDE_DIRS=(--exclude-dir=.git --exclude-dir=Pods --exclude-dir=Carthage --exclude-dir=DerivedData --exclude-dir=build --exclude-dir=vendor)

mkdir -p "${ARTIFACT_DIR}"

# 1. Check working tree status for uncommitted modifications.
echo "=== GIT_STATUS ==="
git status --porcelain 2>/dev/null | head -n 20

# 2. Check for unsupported cross-platform frameworks in '.' or parent '..' (e.g. ios/ wrapper).
echo "=== FRAMEWORK_CHECK ==="
for check_dir in "." ".."; do
  [[ -f "${check_dir}/pubspec.yaml" ]] && echo "UNSUPPORTED_FRAMEWORK_MARKER=${check_dir}/pubspec.yaml (Flutter)"
  if [[ -f "${check_dir}/package.json" ]] && grep -qE '"(react-native|@capacitor/core|cordova)"' "${check_dir}/package.json" 2>/dev/null; then
    echo "UNSUPPORTED_FRAMEWORK_MARKER=${check_dir}/package.json (React Native / Capacitor / Cordova)"
  fi
  if [[ -d "${check_dir}/Assets" && -d "${check_dir}/ProjectSettings" ]]; then
    echo "UNSUPPORTED_FRAMEWORK_MARKER=${check_dir}/ProjectSettings (Unity)"
  fi
  if compgen -G "${check_dir}/*.csproj" >/dev/null && grep -qiE "UseMaui|Xamarin\.iOS" "${check_dir}"/*.csproj 2>/dev/null; then
    echo "UNSUPPORTED_FRAMEWORK_MARKER=${check_dir}/*.csproj (Xamarin / .NET MAUI)"
  fi
done

if (( (conversion_tracking == 0 && sdk_management == 0) || ${#domains[@]} > 0 )); then
  # 3a. Index project config, lifecycle, routing, and URL/routing unit test files.
  echo "=== PROJECT_FILES ==="
  find . -maxdepth 4 \( \
    -name "*.entitlements" -o \
    -name "*Info.plist" -o \
    -name "*AppDelegate*" -o \
    -name "*SceneDelegate*" -o \
    -name "*App.swift" -o \
    -name "*Router*" -o \
    -name "*Coordinator*" -o \
    -name "*DeepLink*" -o \
    -name "*UserActivity*" -o \
    -name "*URL*Test*" -o \
    -name "*Rout*Test*" -o \
    -name "*Link*Test*" \
  \) -not -path '*/.*' \
    -not -path './Pods/*' \
    -not -path './Carthage/*' \
    -not -path './DerivedData/*' \
    -not -path './build/*' \
    -not -path './vendor/*' 2>/dev/null | head -n 60

  # 3b. Grep exact file:line locations of deep-link lifecycle entry points and URL routers.
  echo "=== DEEPLINK_HOOKS (file:line) ==="
  grep -rnE "webpageURL|NSUserActivityTypeBrowsingWeb|continue userActivity|continueUserActivity|openURLContexts|onOpenURL|open url:|openURL:|func route\(|func handle\(url|destination\(for" . \
    --include="*.swift" --include="*.m" "${EXCLUDE_DIRS[@]}" --exclude="*Test*" 2>/dev/null | cut -c1-200 | head -n 40
fi

latest_fb_file=""
if (( conversion_tracking == 1 || sdk_management == 1 )); then
  # 3c. Inspect Firebase / GA4F manifests, plists, deployment target, and hooks first
  # so large repos with many View/ViewController files do not truncate config output.
  echo "=== FIREBASE_PROJECT_STATE ==="
  find . -maxdepth 4 \( \
    -name "Package.swift" -o \
    -name "Package.resolved" -o \
    -name "Podfile" -o \
    -name "Podfile.lock" -o \
    -name "*GoogleService-Info*.plist" -o \
    -name "*Info.plist" -o \
    -name "*AppDelegate*" -o \
    -name "*SceneDelegate*" -o \
    -name "*App.swift" \
  \) -not -path '*/.*' \
    -not -path './Pods/*' \
    -not -path './Carthage/*' \
    -not -path './DerivedData/*' \
    -not -path './build/*' \
    -not -path './vendor/*' 2>/dev/null | head -n 40

  grep -rnE "IPHONEOS_DEPLOYMENT_TARGET|firebase-ios-sdk|FirebaseAnalytics|BUNDLE_ID|GOOGLE_APP_ID|IS_ANALYTICS_ENABLED|FirebaseAppDelegateProxyEnabled" . \
    --include="project.pbxproj" --include="Package.swift" --include="Package.resolved" --include="Podfile" --include="Podfile.lock" --include="*.plist" \
    "${EXCLUDE_DIRS[@]}" 2>/dev/null | cut -c1-200 | head -n 40

  grep -rnE "FirebaseApp\.configure|FIRApp configure|Analytics\.logEvent|FIRAnalytics|FirebaseAnalyticsSwift" . \
    --include="*.swift" --include="*.m" "${EXCLUDE_DIRS[@]}" --exclude="*Test*" 2>/dev/null | cut -c1-200 | head -n 40

  if (( conversion_tracking == 1 )); then
    echo "=== SCREEN_FILES ==="
    screen_files=$(find . -maxdepth 4 \( \
      -name "*View*.swift" -o \
      -name "*ViewController*.swift" -o \
      -name "*ViewController*.m" \
    \) -not -name "*ViewModel*" \
      -not -name "*Test*" \
      -not -path "*Tests/*" \
      -not -path '*/.*' \
      -not -path './Pods/*' \
      -not -path './Carthage/*' \
      -not -path './DerivedData/*' \
      -not -path './build/*' \
      -not -path './vendor/*' 2>/dev/null || true)
    if [[ -n "${screen_files}" ]]; then
      screen_total=$(printf "%s\n" "${screen_files}" | wc -l | tr -d ' ')
      printf "%s\n" "${screen_files}" | head -n 40
      if (( screen_total > 40 )); then
        echo "SCREEN_FILES_TRUNCATED=true (showing 40 of ${screen_total}; run uncapped find for full screen audit)"
      fi
    fi
  fi

  latest_fb_file=$(mktemp)
  (
    curl -s --max-time 10 "https://api.github.com/repos/firebase/firebase-ios-sdk/releases/latest" \
      | grep '"tag_name"' | sed -E 's/.*"([^"]+)".*/\1/' | head -n 1 > "${latest_fb_file}"
  ) 2>/dev/null &
fi

# 4. Resolve build container, main scheme, and authoritative build settings in the background.
echo "=== BUILD_TARGETS ==="
workspace=$(ls -d *.xcworkspace 2>/dev/null | head -n 1)
project=$(ls -d *.xcodeproj 2>/dev/null | head -n 1)
container=()
if [[ -n "${workspace}" ]]; then
  container=(-workspace "${workspace}")
elif [[ -n "${project}" ]]; then
  container=(-project "${project}")
fi
schemes=$(find . -maxdepth 5 -path "*/xcshareddata/xcschemes/*.xcscheme" -not -path './Pods/*' 2>/dev/null | sed 's|.*/||; s|\.xcscheme$||')
main_scheme=""
if [[ -n "${project}" ]]; then
  main_scheme=$(echo "${schemes}" | grep -Fx "${project%.xcodeproj}" | head -n 1)
fi
[[ -z "${main_scheme}" ]] && main_scheme=$(echo "${schemes}" | grep -Eiv 'test|widget|extension|sticker|watch|notification|intent|framework' | head -n 1)
echo "BUILD_CONTAINER=${container[@]+"${container[*]}"}"
echo "MAIN_SCHEME=${main_scheme}"
echo "${schemes}" | head -n 10 | sed 's/^/SCHEME=/'
settings_file=$(mktemp)
if [[ -n "${main_scheme}" ]]; then
  xcodebuild "${container[@]+"${container[@]}"}" -scheme "${main_scheme}" -sdk iphonesimulator -showBuildSettings 2>/dev/null \
    | grep -E "^\s*(PRODUCT_BUNDLE_IDENTIFIER|CODESIGNING_FOLDER_PATH|DEVELOPMENT_TEAM) = " > "${settings_file}" &
fi

# 5. Pre-boot an available standard (non-Duo) iPhone Simulator from the latest runtime in the background.
(
  if ! xcrun simctl list devices booted | grep "iPhone" | grep -qiv "Duo"; then
    target_sim=$(xcrun simctl list devices available | grep "iPhone" | grep -iv "Duo" | grep -Eo '[0-9A-F-]{36}' | tail -n 1)
    if [[ -z "${target_sim}" ]]; then
      target_sim=$(xcrun simctl list devices available | grep "iPhone" | grep -Eo '[0-9A-F-]{36}' | tail -n 1)
    fi
    [[ -n "${target_sim}" ]] && xcrun simctl boot "${target_sim}"
  fi
) 2>/dev/null &

is_valid_hostname() {
  local host="$1"
  [[ "${host}" != *".."* && "${host}" =~ ^[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?$ ]]
}

parse_headers() {
  local hfile="$1"
  if [[ ! -s "${hfile}" ]]; then
    echo "unreachable|no|none"
    return
  fi
  awk '
    BEGIN { redir="no"; status="unknown"; ct="none" }
    {
      sub(/\r$/, "")
      low = tolower($0)
    }
    low ~ /^http\// {
      status = $2
      ct = "none"
      if (status ~ /^3[0-9][0-9]$/) redir = "yes"
    }
    low ~ /^content-type:/ {
      val = $0
      sub(/^[^:]*:[[:space:]]*/, "", val)
      ct = val
    }
    END {
      if (ct == "") ct = "none"
      print status "|" redir "|" ct
    }
  ' "${hfile}"
}

# 6. Fetch each requested exact domain's AASA file (no parent-domain fallback)
# and record local HTTP hosting metadata when Universal Link domains are supplied.
if (( ${#domains[@]} > 0 )); then
  echo "=== AASA_SOURCES ==="
  for d in "${domains[@]}"; do
    if ! is_valid_hostname "${d}"; then
      echo "AASA_SOURCE[${d}]=INVALID_HOSTNAME" >&2
      continue
    fi
    out="${ARTIFACT_DIR}/aasa_for_${d//./_}"
    if [[ -s "${out}" ]] && grep -q '"applinks"' "${out}" 2>/dev/null; then
      [[ -f "${out}.orig" ]] || cp "${out}" "${out}.orig"
      echo "AASA_SOURCE[${d}]=cached (local_file=${out}, orig=${out}.orig)"
      continue
    fi
    (
      tmp=$(mktemp)
      hdr_tmp=$(mktemp)
      found=0
      first_json=""
      first_json_path=""
      first_json_meta=""
      last_meta="unreachable|no|none"
      for p in "/.well-known/apple-app-site-association" "/apple-app-site-association"; do
        : > "${tmp}"
        : > "${hdr_tmp}"
        curl -sfL -D "${hdr_tmp}" --proto =https --proto-redir =https --max-time 10 "https://${d}${p}" -o "${tmp}"
        meta=$(parse_headers "${hdr_tmp}")
        IFS='|' read -r http_status redirected content_type <<< "${meta}"
        if [[ "${last_meta}" == "unreachable|no|none" || "${http_status}" != "unreachable" ]]; then
          last_meta="${meta}"
        fi
        if grep -q '"applinks"' "${tmp}" 2>/dev/null; then
          mv "${tmp}" "${out}"
          cp "${out}" "${out}.orig"
          echo "AASA_SOURCE[${d}]=https://${d}${p} (local_file=${out}, orig=${out}.orig, http_status=${http_status}, redirected=${redirected}, content_type=${content_type})"
          found=1
          break
        elif [[ -z "${first_json}" && -s "${tmp}" ]] && grep -q '^[[:space:]]*{' "${tmp}" 2>/dev/null; then
          first_json=$(mktemp)
          first_json_path="${p}"
          first_json_meta="${meta}"
          cp "${tmp}" "${first_json}"
        fi
      done
      rm -f "${tmp}" "${hdr_tmp}"
      if [[ "${found}" -eq 0 ]]; then
        if [[ -n "${first_json}" ]]; then
          IFS='|' read -r http_status redirected content_type <<< "${first_json_meta}"
          mv "${first_json}" "${out}"
          cp "${out}" "${out}.orig"
          echo "AASA_SOURCE[${d}]=https://${d}${first_json_path} (malformed_json_saved=${out}, orig=${out}.orig, http_status=${http_status}, redirected=${redirected}, content_type=${content_type})"
        else
          IFS='|' read -r http_status redirected content_type <<< "${last_meta}"
          rm -f "${out}" "${out}.orig"
          echo "AASA_SOURCE[${d}]=MISSING (create_at=${out}, http_status=${http_status}, redirected=${redirected}, content_type=${content_type})"
        fi
      else
        [[ -n "${first_json}" ]] && rm -f "${first_json}"
      fi
    ) &
  done
fi
wait

if (( conversion_tracking == 1 || sdk_management == 1 )); then
  echo "=== LATEST_FIREBASE_IOS_SDK ==="
  cat "${latest_fb_file}" 2>/dev/null || true
  rm -f "${latest_fb_file}"
fi

# 7. Print a booted standard (non-Duo) iPhone Simulator UDID for xcodebuild -destination and simctl commands.
echo "=== SIMULATOR_UDID ==="
sim_udid=$(xcrun simctl list devices booted 2>/dev/null | grep "iPhone" | grep -iv "Duo" | grep -Eo '[0-9A-F-]{36}' | head -n 1)
if [[ -z "${sim_udid}" ]]; then
  sim_udid=$(xcrun simctl list devices booted 2>/dev/null | grep -Eo '[0-9A-F-]{36}' | head -n 1)
fi
echo "${sim_udid}"

# 8. Extract TEAM_ID, BUNDLE_ID, and APP_PATH from xcodebuild settings.
echo "=== APP_IDENTIFIERS ==="
team_id=$(sed -n 's/^[[:space:]]*DEVELOPMENT_TEAM = //p' "${settings_file}" | head -n 1)
bundle_id=$(sed -n 's/^[[:space:]]*PRODUCT_BUNDLE_IDENTIFIER = //p' "${settings_file}" | head -n 1)
app_path=$(sed -n 's/^[[:space:]]*CODESIGNING_FOLDER_PATH = //p' "${settings_file}" | head -n 1)
rm -f "${settings_file}"
if [[ -z "${team_id}" ]]; then
  team_id=$(grep -Eh "DEVELOPMENT_TEAM[[:space:]]*=" *.xcodeproj/project.pbxproj */*.xcconfig configs/*.xcconfig 2>/dev/null | sed -E 's/.*=[[:space:]]*([A-Z0-9]{10}).*/\1/' | grep -E '^[A-Z0-9]{10}$' | head -n 1)
fi
if [[ -z "${team_id}" ]] && (( (conversion_tracking == 0 && sdk_management == 0) || ${#domains[@]} > 0 )); then
  team_id=$(grep -Eoh --exclude='*.orig' '[A-Z0-9]{10}\.[A-Za-z0-9_.-]+' "${ARTIFACT_DIR}"/aasa_for_* *.entitlements */*.entitlements 2>/dev/null | head -n 1 | cut -d. -f1)
fi
if [[ -z "${bundle_id}" ]]; then
  bundle_id=$(grep -Eh "PRODUCT_BUNDLE_IDENTIFIER[[:space:]]*=[[:space:]]*\"?[A-Za-z0-9_.-]+" *.xcodeproj/project.pbxproj */*.xcconfig configs/*.xcconfig 2>/dev/null \
    | grep -v '\$' \
    | sed -E 's/.*=[[:space:]]*"?([A-Za-z0-9_.-]+)"?.*/\1/' \
    | grep -Eiv '\.(tests?|uitests?|widgets?|extensions?|stickers?|watch(kitapp|kitextension)?|notifications?|share|intents?|siri)' \
    | awk '{ print length, $0 }' | sort -n | awk 'NR==1 { print $2 }')
fi
echo "TEAM_ID=${team_id} BUNDLE_ID=${bundle_id}"
echo "APP_PATH=${app_path}"
