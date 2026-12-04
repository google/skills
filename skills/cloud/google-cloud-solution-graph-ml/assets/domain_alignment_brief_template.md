# Gate 1: Business & Domain Alignment Brief

**Project Name**: {project_name} \
**Date**: {YYYY-MM-DD} \
**Status**: DRAFT | CONFIRMED

--------------------------------------------------------------------------------

## 1. Business Objective & Unit of Operational Action

-   **Primary Business Goal**: [e.g., Reduce card fraud losses by 15% without
    increasing manual review headcount]
-   **Unit of Operational Action**: [e.g., Real-time transaction authorization
    decline, or flagging account for Tier 2 investigation]
-   **Operational SLA**: [e.g., 50ms synchronous decision, or 4-hour batch
    triage queue]

## 2. Domain Actors & Interaction Hypothesis

-   **Core Domain Entities (Nodes)**:
    -   Actor 1: [e.g., Customer Account]
    -   Actor 2: [e.g., Credit Card]
    -   Actor 3: [e.g., Merchant Terminal / Device]
-   **Real-World Interaction Hypothesis**: [e.g., Fraudulent actors share
    devices, cards, or IP addresses across seemingly unrelated customer
    accounts. Multi-hop connectivity through shared identifiers reveals
    coordinated fraud rings that single-row features cannot detect.]

## 3. Multi-Source Context Summary

-   **Knowledge Catalog & Semantic Grounding Source**: [Google Cloud Knowledge
    Catalog (Dataplex) | 3rd-Party KC (Collibra / Atlan / Alation / DataHub /
    Unity /
    dbt) | None (Direct Schema Inspection)]
-   **Connected Systems / MCP Sources**: [e.g., Salesforce CRM, ServiceNow
    incident logs, BigQuery transaction warehouse]
-   **Unstructured Documentation Analyzed**: [e.g., Risk Policy PRD v2.4,
    investigator SOP doc]
-   **Key Domain Constraints Identified**: [e.g., High-velocity burst patterns
    during promotional sales; strict PII hashing requirement]

## 4. Decision-Time Causality & Label Maturity Horizon

-   **Decision Timestamp**: [e.g., Time of transaction authorization]
-   **Ground Truth Label Maturity Lag**: [e.g., Chargeback dispute window is 45
    days. Training data must enforce a 60-day lag to avoid evaluating un-matured
    negative labels as clean transactions.]
-   **Feedback Loop Considerations**: [e.g., Auto-declined transactions are
    never submitted to merchants and do not produce chargebacks.]

## 5. Business KPI & Error Asymmetry

-   **Optimization Metric**: [e.g., Precision@500 daily alerts (investigator
    queue capacity) or Recall at 0.5% FPR]
-   **Error Cost Ratio**: [e.g., False Negative cost = $450 average fraud loss;
    False Positive cost = $12 customer service contact + friction]
-   **Baseline Performance**: [e.g., Current rule engine achieves 34% precision
    at 500 alerts/day]

## 6. Honest Graph-Fit Verdict

-   **Recommendation**: [🟢 Confirmed Graph ML Candidate | 🔴 Tabular ML Exit
    (BigQuery ML / Vertex AI Tabular)]
-   **Justification**: [e.g., Confirmed strong multi-hop topological signal
    across shared device/IP graphs with >= 2 hops of propagation.]

--------------------------------------------------------------------------------

## 7. Gate 1 Alignment Confirmation

-   [ ] User confirms operational action and target entity.
-   [ ] User confirms decision-time causality and label maturation delay.
-   [ ] User approves proceeding to Step 2 (Data Exploration & Google Cloud Staging).
