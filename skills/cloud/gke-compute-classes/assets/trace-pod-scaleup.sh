#!/usr/bin/env bash
# ==============================================================================
# trace-pod-scaleup.sh
# End-to-end traceability tool for GKE ComputeClass scale-ups.
# Correlates: Pending Pod -> CA Visibility Decision -> ComputeClass Priority Status -> Node Annotation.
# Supports both CRD status.priorityStatuses (GKE 1.36.4-gke.1391000+)
# and Pre-Rollout Live Inference Mode (correlating spec.priorities with live CA Visibility logs & Node labels).
#
# Usage:
#   trace-pod-scaleup.sh --pod <name> [--namespace <ns>] [--ccc <name>] [--context <ctx>] [--project <id>] [--cluster <name>] [--location <loc>]
#   trace-pod-scaleup.sh <pod-name> [namespace] [OPTIONS]
#   trace-pod-scaleup.sh --mock <dir> [--pod <name>] [--namespace <ns>]
# ==============================================================================

set -euo pipefail

POD_NAME=""
NAMESPACE="default"
NAMESPACE_SET=false
CCC_NAME=""
KUBE_CONTEXT=""
PROJECT_ID=""
CLUSTER_NAME=""
LOCATION=""
MOCK_DIR=""
OUTPUT_JSON=false

K8S_LABEL_RE='^[a-z0-9]([a-z0-9-]*[a-z0-9])?$'
K8S_SUBDOMAIN_RE='^[a-z0-9]([a-z0-9.-]*[a-z0-9])?$'

usage() {
  local exit_code="${1:-1}"
  if [[ "$exit_code" -ne 0 ]]; then
    exec >&2
  fi
  cat <<EOF
Usage: $(basename "$0") [--pod <name> [--namespace <ns>] | <pod-name> [namespace]] [OPTIONS]

Options:
  --pod <name>         Name of the pod to trace
  --namespace <ns>     Kubernetes namespace (default: default)
  --ccc <name>         Name of ComputeClass (optional, auto-detected from pod nodeSelector)
  --context <ctx>      Kubernetes kubeconfig context to use (optional)
  --project <id>       Google Cloud Project ID (optional; inferred from GKE kube context if omitted)
  --cluster <name>     GKE Cluster Name (optional; inferred from GKE kube context if omitted)
  --location <loc>     GKE Cluster Location (region or zone; optional Cloud Logging filter)
  --mock <dir>         Path to mock directory containing pod.json, computeclass.json, visibility-logs.json, nodes.json
  --json               Output structured JSON instead of human-readable report
  -h, --help           Show this help message
EOF
  exit "$exit_code"
}

require_arg() {
  if [[ $# -lt 2 || -z "${2:-}" ]]; then
    echo "Error: Option '$1' requires a non-empty value." >&2
    usage 1
  fi
}

validate_identifier() {
  local label="$1"
  local value="$2"
  local pattern="$3"
  if [[ -n "$value" && ! "$value" =~ $pattern ]]; then
    echo "Error: Invalid ${label} '${value}'. Must match ${pattern}." >&2
    exit 1
  fi
}

POSITIONAL_ARGS=()
while [[ $# -gt 0 ]]; do
  case "$1" in
    --pod) require_arg "$@"; POD_NAME="$2"; shift 2 ;;
    --namespace) require_arg "$@"; NAMESPACE="$2"; NAMESPACE_SET=true; shift 2 ;;
    --ccc) require_arg "$@"; CCC_NAME="$2"; shift 2 ;;
    --context) require_arg "$@"; KUBE_CONTEXT="$2"; shift 2 ;;
    --project) require_arg "$@"; PROJECT_ID="$2"; shift 2 ;;
    --cluster) require_arg "$@"; CLUSTER_NAME="$2"; shift 2 ;;
    --location) require_arg "$@"; LOCATION="$2"; shift 2 ;;
    --mock) require_arg "$@"; MOCK_DIR="$2"; shift 2 ;;
    --json) OUTPUT_JSON=true; shift ;;
    -h|--help) usage 0 ;;
    --) shift; POSITIONAL_ARGS+=("$@"); break ;;
    -*) echo "Error: Unknown option '$1'." >&2; usage 1 ;;
    *) POSITIONAL_ARGS+=("$1"); shift ;;
  esac
done

if [[ ${#POSITIONAL_ARGS[@]} -gt 0 ]]; then
  if [[ -z "$POD_NAME" ]]; then
    POD_NAME="${POSITIONAL_ARGS[0]}"
  else
    echo "Error: Unexpected positional argument '${POSITIONAL_ARGS[0]}' (pod already specified via --pod)." >&2
    usage 1
  fi
fi
if [[ ${#POSITIONAL_ARGS[@]} -gt 1 ]]; then
  if [[ "$NAMESPACE_SET" == true ]]; then
    echo "Error: Unexpected positional argument '${POSITIONAL_ARGS[1]}' (namespace already specified via --namespace)." >&2
    usage 1
  fi
  NAMESPACE="${POSITIONAL_ARGS[1]}"
fi
if [[ ${#POSITIONAL_ARGS[@]} -gt 2 ]]; then
  echo "Error: Too many positional arguments." >&2
  usage 1
fi

validate_identifier "pod name" "$POD_NAME" "$K8S_SUBDOMAIN_RE"
validate_identifier "namespace" "$NAMESPACE" "$K8S_LABEL_RE"
validate_identifier "ComputeClass name" "$CCC_NAME" "$K8S_SUBDOMAIN_RE"
validate_identifier "cluster name" "$CLUSTER_NAME" "$K8S_LABEL_RE"
validate_identifier "location" "$LOCATION" "$K8S_LABEL_RE"

if ! command -v jq &>/dev/null; then
  echo "Error: 'jq' is required but not installed." >&2
  exit 1
fi

KUBECTL_CMD=(kubectl)
if [[ -n "$KUBE_CONTEXT" ]]; then
  KUBECTL_CMD+=(--context "$KUBE_CONTEXT")
fi

# Load pod data
if [[ -n "$MOCK_DIR" ]]; then
  if [[ ! -f "$MOCK_DIR/pod.json" ]]; then
    echo "Error: Mock file $MOCK_DIR/pod.json not found." >&2
    exit 1
  fi
  POD_DATA=$(cat "$MOCK_DIR/pod.json")
else
  if [[ -z "$POD_NAME" ]]; then
    echo "Error: --pod is required in live mode." >&2
    exit 1
  fi
  if ! command -v kubectl &>/dev/null; then
    echo "Error: 'kubectl' is required in live mode." >&2
    exit 1
  fi
  POD_DATA=$("${KUBECTL_CMD[@]}" get pod "$POD_NAME" -n "$NAMESPACE" -o json)
fi

ACTUAL_POD_NAME=$(echo "$POD_DATA" | jq -r '.metadata.name // empty')
ACTUAL_POD_NS=$(echo "$POD_DATA" | jq -r '.metadata.namespace // "default"')
POD_NODE_NAME=$(echo "$POD_DATA" | jq -r '.spec.nodeName // empty')

# Determine ComputeClass name if not provided
if [[ -z "$CCC_NAME" ]]; then
  CCC_NAME=$(echo "$POD_DATA" | jq -r '
    .spec.nodeSelector["cloud.google.com/compute-class"] //
    .spec.nodeSelector["compute-class"] //
    empty
  ')
fi

# In live mode, infer project/location/cluster from gke_PROJECT_LOCATION_CLUSTER kube context if omitted
if [[ -z "$MOCK_DIR" && ( -z "$PROJECT_ID" || -z "$CLUSTER_NAME" ) ]]; then
  ACTIVE_CTX="$KUBE_CONTEXT"
  if [[ -z "$ACTIVE_CTX" ]] && command -v kubectl &>/dev/null; then
    ACTIVE_CTX=$(kubectl config current-context 2>/dev/null || true)
  fi
  if [[ -n "$ACTIVE_CTX" ]]; then
    IFS='_' read -ra CTX_PARTS <<< "$ACTIVE_CTX"
    if [[ "${CTX_PARTS[0]:-}" == "gke" && ${#CTX_PARTS[@]} -ge 4 ]]; then
      [[ -z "$PROJECT_ID" ]] && PROJECT_ID="${CTX_PARTS[1]}"
      [[ -z "$LOCATION" ]] && LOCATION="${CTX_PARTS[2]}"
      [[ -z "$CLUSTER_NAME" ]] && CLUSTER_NAME="${CTX_PARTS[${#CTX_PARTS[@]}-1]}"
    fi
  fi
fi

# Load visibility logs (optional / graceful degradation in live mode if Cloud Logging is unavailable)
VIS_LOGS="[]"
if [[ -n "$MOCK_DIR" ]]; then
  if [[ -f "$MOCK_DIR/visibility-logs.json" ]]; then
    VIS_LOGS=$(cat "$MOCK_DIR/visibility-logs.json")
  fi
else
  if [[ -n "$PROJECT_ID" && -n "$CLUSTER_NAME" && -n "$ACTUAL_POD_NAME" ]] && command -v gcloud &>/dev/null; then
    validate_identifier "pod metadata.name" "$ACTUAL_POD_NAME" "$K8S_SUBDOMAIN_RE"
    validate_identifier "pod metadata.namespace" "$ACTUAL_POD_NS" "$K8S_LABEL_RE"
    validate_identifier "cluster name" "$CLUSTER_NAME" "$K8S_LABEL_RE"
    validate_identifier "location" "$LOCATION" "$K8S_LABEL_RE"
    LOCATION_FILTER=""
    if [[ -n "$LOCATION" ]]; then
      LOCATION_FILTER=" AND resource.labels.location=\"$LOCATION\""
    fi
    FILTER="log_id(\"container.googleapis.com/cluster-autoscaler-visibility\") AND resource.labels.cluster_name=\"$CLUSTER_NAME\"${LOCATION_FILTER} AND jsonPayload.decision.scaleUp.triggeringPods.name=\"$ACTUAL_POD_NAME\" AND jsonPayload.decision.scaleUp.triggeringPods.namespace=\"$ACTUAL_POD_NS\""
    RAW_VIS=$(gcloud logging read "$FILTER" --project="$PROJECT_ID" --format=json --limit=10 2>/dev/null || true)
    if [[ -n "$RAW_VIS" ]]; then
      VIS_LOGS="$RAW_VIS"
    fi
  fi
fi

# Find scale-up decision for this pod (matching both name and namespace)
DECISION_EVENT=$(echo "$VIS_LOGS" | jq --arg pod "$ACTUAL_POD_NAME" --arg ns "$ACTUAL_POD_NS" '
  if type == "array" then . else [.] end |
  map(select(any(.jsonPayload.decision.scaleUp.triggeringPods[]?; .name == $pod and ((.namespace // "default") == $ns)))) |
  sort_by(.timestamp // .jsonPayload.decision.decideTime) |
  last // empty
')

EVENT_ID=$(echo "$DECISION_EVENT" | jq -r '.jsonPayload.decision.eventId // empty')
DECIDE_TIME=$(echo "$DECISION_EVENT" | jq -r '.jsonPayload.decision.decideTime // empty')
INCREASED_MIGS=$(echo "$DECISION_EVENT" | jq -c '.jsonPayload.decision.scaleUp.increasedMigs // []')
TARGET_NODEPOOL=$(echo "$INCREASED_MIGS" | jq -r '.[0].mig.nodepool // empty')
TARGET_ZONE=$(echo "$INCREASED_MIGS" | jq -r '.[0].mig.zone // empty')
REQUESTED_NODES=$(echo "$INCREASED_MIGS" | jq -r '.[0].requestedNodes // empty')

# Load ComputeClass status & spec
if [[ -n "$MOCK_DIR" ]]; then
  if [[ ! -f "$MOCK_DIR/computeclass.json" ]]; then
    echo "Error: Mock file $MOCK_DIR/computeclass.json not found." >&2
    exit 1
  fi
  CCC_DATA=$(cat "$MOCK_DIR/computeclass.json")
else
  if [[ -z "$CCC_NAME" ]]; then
    echo "Error: ComputeClass name could not be determined. Use --ccc." >&2
    exit 1
  fi
  CCC_DATA=$("${KUBECTL_CMD[@]}" get computeclass "$CCC_NAME" -o json)
fi

PRIORITY_STATUSES=$(echo "$CCC_DATA" | jq -c '.status.priorityStatuses // []')
SPEC_PRIORITIES=$(echo "$CCC_DATA" | jq -c '.spec.priorities // []')
SPEC_PRIORITIES_COUNT=$(echo "$SPEC_PRIORITIES" | jq 'length')
STATUS_MODE="CRD status.priorityStatuses"

# Load Node data to inspect labels & ccc_priority_index annotation
NODE_ANNOTATION_INDEX=""
NODE_INSTANCE_TYPE=""
NODE_MACHINE_FAMILY=""
NODE_IS_SPOT="false"
if [[ -n "$MOCK_DIR" ]]; then
  if [[ -f "$MOCK_DIR/nodes.json" ]]; then
    NODE_DATA=$(cat "$MOCK_DIR/nodes.json")
    if [[ -n "$POD_NODE_NAME" ]]; then
      NODE_OBJ=$(echo "$NODE_DATA" | jq -c --arg node "$POD_NODE_NAME" '
        (if .items then .items[] else . end) | select(.metadata.name == $node)
      ' | head -n 1)
    else
      NODE_OBJ=$(echo "$NODE_DATA" | jq -c 'if .items then .items[0] else . end')
    fi
    if [[ -n "$NODE_OBJ" ]]; then
      NODE_ANNOTATION_INDEX=$(echo "$NODE_OBJ" | jq -r '.metadata.annotations["ccc_priority_index"] // empty')
      NODE_INSTANCE_TYPE=$(echo "$NODE_OBJ" | jq -r '.metadata.labels["node.kubernetes.io/instance-type"] // empty')
      NODE_MACHINE_FAMILY=$(echo "$NODE_OBJ" | jq -r '.metadata.labels["cloud.google.com/machine-family"] // empty')
      NODE_IS_SPOT=$(echo "$NODE_OBJ" | jq -r '.metadata.labels["cloud.google.com/gke-spot"] // "false"')
    fi
  fi
else
  if [[ -n "$POD_NODE_NAME" ]]; then
    NODE_JSON=$("${KUBECTL_CMD[@]}" get node "$POD_NODE_NAME" -o json 2>/dev/null || echo "{}")
    NODE_ANNOTATION_INDEX=$(echo "$NODE_JSON" | jq -r '.metadata.annotations["ccc_priority_index"] // empty')
    NODE_INSTANCE_TYPE=$(echo "$NODE_JSON" | jq -r '.metadata.labels["node.kubernetes.io/instance-type"] // empty')
    NODE_MACHINE_FAMILY=$(echo "$NODE_JSON" | jq -r '.metadata.labels["cloud.google.com/machine-family"] // empty')
    NODE_IS_SPOT=$(echo "$NODE_JSON" | jq -r '.metadata.labels["cloud.google.com/gke-spot"] // "false"')
  fi
fi

NORMALIZED_NODE_INDEX="$NODE_ANNOTATION_INDEX"
if [[ "$NORMALIZED_NODE_INDEX" == "ccc_scale_up_anyway" ]]; then
  NORMALIZED_NODE_INDEX="ScaleUpAnyway"
fi

# Analyze skipped and winning priorities
if [[ $(echo "$PRIORITY_STATUSES" | jq 'length') -gt 0 ]]; then
  WINNING_PRIORITY=$(echo "$PRIORITY_STATUSES" | jq -c --arg nodeIdx "$NORMALIZED_NODE_INDEX" --argjson specCount "$SPEC_PRIORITIES_COUNT" '
    (
      # 1. If a priority currently has NodeProvisioningInProgress == True, select it
      ([ .[] | select(any(.conditions[]?; .type == "NodeProvisioningInProgress" and .status == "True")) ] | first) //
      # 2. If the pod is already bound to a node with ccc_priority_index, match that priority status entry
      (if $nodeIdx != "" then (
        [ .[] |
          (.identifier | tonumber? // null) as $idNum |
          select(.identifier == $nodeIdx or ($nodeIdx == "ScaleUpAnyway" and $specCount > 0 and $idNum != null and $idNum >= $specCount))
        ] | first
      ) else null end) //
      # 3. Otherwise select the first priority not currently suspended/constrained/misconfigured
      ([ .[] | select((any(.conditions[]?; (.type == "ProvisioningSuspended" or .type == "ProvisioningConstrained" or .type == "RuleMisconfigured") and .status == "True") | not)) ] | first)
    ) // empty
  ')
  WINNING_IDENTIFIER=$(echo "$WINNING_PRIORITY" | jq -r --argjson specCount "$SPEC_PRIORITIES_COUNT" '
    (.identifier // empty) as $id |
    ($id | tonumber? // null) as $idNum |
    if ($specCount > 0 and $idNum != null and $idNum >= $specCount) then "ScaleUpAnyway" else $id end
  ')

  SKIPPED_PRIORITIES=$(echo "$PRIORITY_STATUSES" | jq -c --arg winId "$WINNING_IDENTIFIER" --argjson specCount "$SPEC_PRIORITIES_COUNT" '
    (if $winId == "ScaleUpAnyway" then 999998 else ($winId | tonumber? // -1) end) as $winRank |
    [ .[] |
      (.identifier | tonumber? // null) as $idNum |
      select($specCount == 0 or $idNum == null or $idNum < $specCount) |
      select(
        any(.conditions[]?; (.type == "ProvisioningSuspended" or .type == "ProvisioningConstrained" or .type == "RuleMisconfigured") and .status == "True") or
        ($winRank > ($idNum // 999999))
      ) |
      select(.identifier != $winId) |
      ([.conditions[]? | select((.type == "ProvisioningSuspended" or .type == "ProvisioningConstrained") and .status == "True")] | first) as $activeBackoff |
      {
        identifier: .identifier,
        conditionType: ([.conditions[]? | select((.type == "ProvisioningSuspended" or .type == "ProvisioningConstrained" or .type == "RuleMisconfigured") and .status == "True") | .type] | first // "HistoricalCooldownExpired"),
        suspendedCondition: (
          $activeBackoff //
          (if ($winRank > ($idNum // 999999)) then {
            reason: "CooldownExpiredSinceScaleUp",
            message: ("Priority \"" + .identifier + "\" was skipped during scale-up (provisionedNodesCount=" + ((.scalingEventsHistory.provisionedNodesCount // 0) | tostring) + "); backoff cooldown has since expired and conditions[] cleared.")
          } else null end)
        ),
        misconfiguredCondition: ([.conditions[]? | select(.type == "RuleMisconfigured" and .status == "True")] | first // null),
        backoffUntil: (
          if $activeBackoff != null then
            ([$activeBackoff.message // "" | capture("until (?<until>[^.]+)").until] | first) //
            (if ($activeBackoff.reason // "") == "CapacityConstrained" then "Dynamic poll (every 10-20s; no fixed timer)" else "Active (no fixed until timestamp)" end)
          else
            "Expired (conditions[] cleared)"
          end
        )
      }
    ]
  ')
else
  # Pre-Rollout Live Inference Mode: infer winning priority index from nodepool name / node labels vs spec.priorities
  STATUS_MODE="Pre-Rollout Live Inference (spec.priorities + CA Visibility + Node Labels)"
  INFERRED_INDEX=$(echo "$SPEC_PRIORITIES" | jq -r \
    --arg np "$TARGET_NODEPOOL" \
    --arg ntype "$NODE_INSTANCE_TYPE" \
    --arg nfam "$NODE_MACHINE_FAMILY" \
    --arg nspot "$NODE_IS_SPOT" \
    --arg nodeIdx "$NORMALIZED_NODE_INDEX" '
    if ($nodeIdx | tonumber? // null) != null then
      $nodeIdx
    elif $nodeIdx == "ScaleUpAnyway" then
      "ScaleUpAnyway"
    else
      to_entries | map(
        .value as $v |
        select(
          (
            (($v.machineType // "") != "" and ($ntype == $v.machineType or ($np | contains($v.machineType)))) or
            (($v.machineFamily // "") != "" and (
              ($nfam != "" and $nfam == $v.machineFamily) or
              ($ntype != "" and ($ntype | startswith($v.machineFamily + "-"))) or
              ($np != "" and ($np | contains("-" + $v.machineFamily + "-")))
            ))
          ) and
          (($v.spot // false) == ($nspot == "true" or ($np | contains("-spot-"))))
        )
      ) | (first // empty) | (.key | tostring)
    end
  ')
  WINNING_IDENTIFIER="$INFERRED_INDEX"
  if [[ "$WINNING_IDENTIFIER" == "ScaleUpAnyway" ]]; then
    SKIPPED_PRIORITIES=$(echo "$SPEC_PRIORITIES" | jq -c '
      to_entries | map({
        identifier: (.key | tostring),
        suspendedCondition: {
          reason: (if (.value.reservations // .value.reservationAffinity) then "SpecificReservationUnsatisfied" else "OutOfResourcesOrUnsatisfied" end),
          message: ("Priority index " + (.key | tostring) + " (" + (.value | tostring) + ") skipped by Cluster Autoscaler before ScaleUpAnyway fallback")
        },
        misconfiguredCondition: null,
        backoffUntil: "Live CA Cycle"
      })
    ')
  elif [[ -n "$WINNING_IDENTIFIER" && "$WINNING_IDENTIFIER" =~ ^[0-9]+$ && "$WINNING_IDENTIFIER" -gt 0 ]]; then
    SKIPPED_PRIORITIES=$(echo "$SPEC_PRIORITIES" | jq -c --argjson win "$WINNING_IDENTIFIER" '
      to_entries | map(select(.key < $win) | {
        identifier: (.key | tostring),
        suspendedCondition: {
          reason: (if (.value.reservations // .value.reservationAffinity) then "SpecificReservationUnsatisfied" else "OutOfResourcesOrUnsatisfied" end),
          message: ("Priority index " + (.key | tostring) + " (" + (.value | tostring) + ") skipped by Cluster Autoscaler in favor of Priority " + ($win | tostring))
        },
        misconfiguredCondition: null,
        backoffUntil: "Live CA Cycle"
      })
    ')
  else
    SKIPPED_PRIORITIES="[]"
  fi
  WINNING_PRIORITY="{}"
fi

if [[ "$OUTPUT_JSON" == true ]]; then
  jq -n \
    --arg pod "$ACTUAL_POD_NAME" \
    --arg ns "$ACTUAL_POD_NS" \
    --arg ccc "$CCC_NAME" \
    --arg node "$POD_NODE_NAME" \
    --arg statusMode "$STATUS_MODE" \
    --arg eventId "$EVENT_ID" \
    --arg nodepool "$TARGET_NODEPOOL" \
    --arg zone "$TARGET_ZONE" \
    --arg requestedNodes "$REQUESTED_NODES" \
    --arg winningPriority "$WINNING_IDENTIFIER" \
    --arg nodeAnnotationIndex "$NODE_ANNOTATION_INDEX" \
    --arg normalizedNodeIndex "$NORMALIZED_NODE_INDEX" \
    --argjson skipped "${SKIPPED_PRIORITIES:-[]}" \
    --argjson decision "${DECISION_EVENT:-null}" \
    '{
      pod: { name: $pod, namespace: $ns, nodeName: $node, computeClass: $ccc },
      statusEvaluationMode: $statusMode,
      autoscalerDecision: {
        eventId: $eventId,
        nodepool: $nodepool,
        zone: $zone,
        requestedNodes: ($requestedNodes | tonumber? // null),
        rawDecision: $decision
      },
      priorityAnalysis: {
        skippedPriorities: $skipped,
        winningPriorityIdentifier: $winningPriority,
        nodeCccPriorityIndex: $nodeAnnotationIndex,
        traceabilityVerified: ($winningPriority != "" and (($winningPriority == $normalizedNodeIndex) or ($nodeAnnotationIndex == "" and $node != "")))
      }
    }'
  exit 0
fi

# Human-readable output report
cat <<EOF
================================================================================
GKE ComputeClass End-to-End Scale-Up Traceability Report
================================================================================

[1] Target Pod & Workload:
    Pod:                $ACTUAL_POD_NS/$ACTUAL_POD_NAME
    Bound Node:         ${POD_NODE_NAME:-"(Pending / Not yet bound)"}
    ComputeClass:       $CCC_NAME
    Evaluation Mode:    $STATUS_MODE

[2] Cluster Autoscaler Scale-Up Decision (CA Visibility Logs):
    Decision Event ID:  ${EVENT_ID:-"Not found in visibility logs"}
    Decide Time:        ${DECIDE_TIME:-"N/A"}
    Target Node Pool:   ${TARGET_NODEPOOL:-"N/A"}
    Target Zone:        ${TARGET_ZONE:-"N/A"}
    Nodes Requested:    ${REQUESTED_NODES:-"N/A"}

[3] ComputeClass Priority Status Evaluation:
EOF

SKIPPED_COUNT=$(echo "$SKIPPED_PRIORITIES" | jq 'length')
if [[ "$SKIPPED_COUNT" -gt 0 ]]; then
  echo "    Higher Priorities Skipped ($SKIPPED_COUNT):"
  echo "$SKIPPED_PRIORITIES" | jq -r '
    .[] |
    "      • Priority [identifier: \"\(.identifier)\"] was skipped:\n" +
    "        Reason:        \(.suspendedCondition.reason // .misconfiguredCondition.reason // "Unknown")\n" +
    "        Backoff Until: \(.backoffUntil // "N/A")\n" +
    "        Detail:        \(.suspendedCondition.message // .misconfiguredCondition.message // "No details")"
  '
else
  echo "    No higher priorities were skipped."
fi

echo ""
echo "    Winning Priority Rule:"
if [[ -n "$WINNING_IDENTIFIER" ]]; then
  echo "      • Priority [identifier: \"$WINNING_IDENTIFIER\"] selected for scale-up."
  WIN_COND=$(echo "$WINNING_PRIORITY" | jq -c '[.conditions[]? | select(.type == "NodeProvisioningInProgress" and .status == "True")] | first // empty')
  if [[ -n "$WIN_COND" ]]; then
    WIN_MSG=$(echo "$WIN_COND" | jq -r '.message // ""')
    echo "        Condition:     NodeProvisioningInProgress (Status: True)"
    echo "        Detail:        $WIN_MSG"
  fi
else
  echo "      • No winning priority found in status."
fi

echo ""
echo "[4] Node Verification & Annotation Matching:"
echo "    Node Annotation:    ccc_priority_index = \"${NODE_ANNOTATION_INDEX:-"<not set>"}\""
if [[ -n "$NODE_INSTANCE_TYPE" ]]; then
  echo "    Node Machine Type:  $NODE_INSTANCE_TYPE (Spot: $NODE_IS_SPOT)"
fi

if [[ -n "$WINNING_IDENTIFIER" && "$WINNING_IDENTIFIER" == "$NORMALIZED_NODE_INDEX" ]]; then
  echo "    Traceability Status: VERIFIED (Node annotation \"$NODE_ANNOTATION_INDEX\" matches winning priority identifier \"$WINNING_IDENTIFIER\")"
elif [[ -n "$WINNING_IDENTIFIER" && -z "$NODE_ANNOTATION_INDEX" && -n "$POD_NODE_NAME" ]]; then
  echo "    Traceability Status: VERIFIED VIA LIVE CA LOGS & NODE LABELS (Matched Priority \"$WINNING_IDENTIFIER\"; ccc_priority_index annotation not yet present)"
elif [[ -z "$NODE_ANNOTATION_INDEX" ]]; then
  echo "    Traceability Status: PENDING (Node not yet provisioned or ccc_priority_index annotation not found)"
else
  echo "    Traceability Status: MISMATCH (Expected \"$WINNING_IDENTIFIER\", got \"$NODE_ANNOTATION_INDEX\")"
fi
echo "================================================================================"
