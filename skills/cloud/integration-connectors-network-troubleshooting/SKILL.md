---
name: integration-connectors-network-troubleshooting
metadata:
  publisher: google
  version: "1.0.0"
  category: ApplicationDevelopment
description: >-
  Diagnoses network connectivity, Private Service Connect, load balancer, firewall,
  and Cloud DNS failures for Google Cloud Integration Connectors across public and private
  backends. Use when a connection fails with CData socket error codes 10001-10005
  (Connection refused, No route to host, Proxy authentication failed, Connection timed out,
  or Connection reset), URL scheme errors, UnknownHostException,
  UnresolvedAddressException, PENDING Private Service Connect Endpoint Attachments, or
  static IP allowlist drops. Do not use for OAuth, Secret Manager, caller IAM, schema
  refresh, or HTTP 429 node throttling (use integration-connectors-troubleshooting).
---

# Integration Connectors Network Troubleshooting

Diagnose and resolve network connectivity, Private Service Connect, load
balancer, firewall, and Cloud DNS failures for Google Cloud Integration
Connectors across public internet endpoints and private backends (Compute Engine
VMs, Google Kubernetes Engine (GKE), On-Premises via Cloud VPN/Interconnect,
Cloud SQL, third-party SaaS Private Service Connect services, and Cloud
Run/Cloud Run functions).

## Usage Attribution

**MUST READ**: Before executing any `gcloud`, REST API, or MCP command, you MUST
read and follow the instructions in
[Usage Attribution](references/attribution.md).

## Progressive Disclosure (Context Efficiency)

-   After reading `references/attribution.md`, execute **Step 0**
    (`connections.get?view=FULL`) and either the **Public Branch**
    (`regionalSettings`) or **Step 1** (`endpointAttachments`) **before**
    reading other files in `references/`.
-   Only read `references/architecture-patterns-and-remediation.md` or
    `references/connectivity-tests-and-dns.md` when the confirmed path requires
    those specific remediation commands or DNS/Connectivity Test steps. Do not
    pre-read sibling skills unless handing off.

## Tooling and Scope Boundaries

-   **REST for Integration Connectors; `gcloud` for VPC, DNS, and Cloud SQL.**
    There is no `gcloud connectors` command group. Query Integration Connectors
    resources (`connections`, `endpointAttachments`, `managedZones`,
    `regionalSettings`) via `https://connectors.googleapis.com/v1/...` using
    `curl`, and inspect VPC Service Attachments, Forwarding Rules, Backend
    Services, NEGs, Firewalls, Cloud DNS, Cloud SQL, and Network Management
    Connectivity Tests using `gcloud`.
-   **Tenant Project Architecture (`CONNECTOR_TENANT_PROJECT`):** Integration
    Connectors runs each connection's runtime nodes inside a Google-managed
    tenant project whose ID (typically ending in `-tp`; always copy the exact
    value from `serviceDirectory`) is exposed in the connection's
    `serviceDirectory` field (`connections.get?view=FULL`) and in the Cloud
    console Connection details page. You do **not** have direct IAM access to
    run `gcloud` commands inside that tenant project; its ID is used
    specifically to allowlist consumer projects on your Producer Private Service
    Connect Service Attachment (`consumerAcceptLists`) or Cloud SQL instance
    (`allowedConsumerProjects`).
-   **Sibling skills:**
    -   Use `integration-connectors-troubleshooting` for Secret Manager
        permissions (`roles/secretmanager.viewer` +
        `roles/secretmanager.secretAccessor`), OAuth 2.0
        `AUTHORIZATION_REQUIRED`, caller IAM (`roles/connectors.invoker`),
        schema refresh (`connectionSchemaMetadata`), Eventing
        (`:repairEventing`), HTTP 429 node throttling, and idle node billing.
    -   Use `application-integration-troubleshooting` for workflow execution
        states, suspensions, and task retry policies.

## Safety and Confirmation Rules

-   **Read-only checks run freely:** `connections.get`,
    `endpointAttachments.get`, `managedZones.list`, `regionalSettings.get`,
    `gcloud compute service-attachments describe`, `forwarding-rules list`,
    `backend-services describe`, `network-endpoint-groups list`,
    `firewall-rules list`, `gcloud dns`, `gcloud sql instances describe`, and
    `gcloud logging read`.
-   **State-changing actions require explicit user confirmation.** Before
    modifying host CLI state (`gcloud auth login`, `gcloud config set project` —
    prefer passing `--project="PROJECT_ID"` explicitly), enabling APIs
    (`gcloud services enable`), modifying Private Service Connect Service
    Attachments (`--consumer-accept-list`, `--reconcile-connections`), creating
    or updating VPC firewall rules, patching Cloud SQL SSL modes (`--ssl-mode`)
    or `--allowed-psc-projects`, enabling Static Outbound IPs
    (`regionalSettings`), creating Cloud DNS zones/records, updating/re-applying
    a connection to pick up DNS changes (restarts the connection runtime), or
    creating/deleting Network Management Connectivity Tests (`connectivity-tests
    create` / `connectivity-tests delete`), show the exact command and wait for
    user approval.

## Prerequisites and Setup Check

-   **CLI and evidence-mode fallback:** Requires `curl` and the Google Cloud CLI
    ([install gcloud](https://docs.cloud.google.com/sdk/docs/install-sdk.md.txt)).
    If `gcloud` or live project access is unavailable, proceed in evidence mode
    by asking the user for the `connections.get?view=FULL` JSON, Endpoint
    Attachment / Service Attachment YAML, and Connectivity Test trace outputs.
-   **Billing, pricing, and locations:** Ensure the Google Cloud project has an
    active billing account attached (see
    [Google Cloud Pricing](https://cloud.google.com/pricing) and
    [Integration Connectors regional availability](https://docs.cloud.google.com/integration-connectors/docs/locations.md.txt)).
-   **Operator IAM roles (read-only diagnostics):** Ensure the troubleshooting
    identity holds `roles/connectors.viewer`, `roles/compute.networkViewer`,
    `roles/networkmanagement.admin` (or `roles/networkmanagement.viewer` for
    existing tests), `roles/dns.reader`, `roles/cloudsql.viewer`,
    `roles/logging.viewer`, `roles/serviceusage.serviceUsageViewer`, plus
    branch-specific roles: `roles/iam.securityReviewer` (Two-Zone Cloud DNS
    `get-iam-policy`), `roles/run.viewer` (Pattern 4 Cloud Run), and
    `roles/integrations.integrationViewer` (`STATIC_IP` Application Integration
    bypass disambiguation).

```bash
# Confirm active project context and project number (prefer --project over mutating gcloud config;
# ask user before running `gcloud auth login` or `gcloud config set project "PROJECT_ID"`)
gcloud config get-value project
gcloud projects describe "PROJECT_ID" --format="value(projectNumber)"

# Verify required APIs are enabled (enable missing APIs after user confirmation via:
# gcloud services enable connectors.googleapis.com compute.googleapis.com \
#   dns.googleapis.com networkmanagement.googleapis.com sqladmin.googleapis.com \
#   --project="PROJECT_ID")
gcloud services list --enabled --project="PROJECT_ID" \
  --filter="config.name:(connectors.googleapis.com OR compute.googleapis.com OR dns.googleapis.com OR networkmanagement.googleapis.com OR sqladmin.googleapis.com)"
```

## Symptom Correlation and Error Code Matrix

Integration Connectors uses embedded **CData drivers** for database, ERP, and
SaaS connectors, which emit bracketed transport codes (`[10001]`–`[10005]`):

Error Code / String                                                                                       | Layer                             | Definitive Meaning and Primary Root Cause                                                                                                                                                                                                                                                                                                          | Go To
--------------------------------------------------------------------------------------------------------- | --------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | -----
**`The url must begin with http:// or https://`** (or `Invalid URI`)                                      | Config Validation                 | HTTP/REST connector (ServiceNow, Jira, Salesforce, Workday, REST) was given a bare hostname/IP without `https://`, **OR** a database connector was given `http://` instead of a bare hostname/IP.                                                                                                                                                  | [Fast-Triage Matrix](#fast-triage-and-early-exit-matrix)
**`UnknownHostException`** or **`UnresolvedAddressException`**                                            | DNS (L7)                          | Connection was configured with a private FQDN (for example `db.internal.corp`), and Two-Zone Cloud DNS resolution failed before any TCP packet was sent.                                                                                                                                                                                           | [Step 4 (Cloud DNS)](#step-4-verify-two-zone-cloud-dns-resolution-private-fqdns) and [Connectivity Tests and DNS](references/connectivity-tests-and-dns.md)
**`endpointIp` empty** on Endpoint Attachment or Private Service Connect status **`PENDING`**             | Private Service Connect Handshake                     | Producer Service Attachment (`connectionPreference: ACCEPT_MANUAL`) does not include the connection's Tenant Project ID (from `serviceDirectory`) in `consumerAcceptLists`, or consumer quota is `0`.                                                                                                                                                              | [Step 1 (Private Service Connect Handshake)](#step-1-verify-private-service-connect-endpoint-attachment-and-service-attachment-handshake)
**`[10004] Connection timed out`** (`ETIMEDOUT` / `SocketTimeoutException` / `i/o timeout`)               | L3/L4 Firewall, Private Service Connect, or Routing   | SYN packet was silently dropped: (1) Private Service Connect status is `PENDING` (SYNs dropped at the Private Service Connect boundary before reaching the backend), (2) Public `STATIC_IP` not enabled or all 4 regional `egressIps` not allowlisted, (3) Producer VPC firewall blocks `natSubnets[]` (often secondary subnet `natSubnets[1..N]`), or (4) L4 ILB attached directly to Hybrid NEG. | [Public Branch](#public-ip-and-external-endpoint-branch-static_ip-vs-auto_ip) or [Steps 1, 2, 3, 5](#step-1-verify-private-service-connect-endpoint-attachment-and-service-attachment-handshake)
**`[10001] Connection refused`** (`ECONNREFUSED`)                                                         | L4 Target Port / LB Backend       | TCP `RST` returned immediately after packets reached the Producer VPC/backend: (1) all ILB backends are `UNHEALTHY` because health check ranges `35.191.0.0/16`, `130.211.0.0/22` are blocked, or (2) target DB/proxy binds `127.0.0.1` instead of `0.0.0.0`.                                                                                      | [Steps 2 and 5](#step-2-verify-load-balancer-and-backend-architecture-pattern)
**`[10002] Host unreachable`** (`EHOSTUNREACH` / `No route to host`)                                      | L3 Routing / Hybrid               | Producer VPC has no valid route to the backend IP, Cloud VPN/Interconnect BGP session is down, or Proxy-Only subnet cannot route to on-prem CIDR.                                                                                                                                                                                                  | [Step 2 (Pattern 2)](#step-2-verify-load-balancer-and-backend-architecture-pattern) and [Step 3](#step-3-run-producer-vpc-network-intelligence-connectivity-tests)
**`[10003] Authentication failed`** (under `[Proxy Error]` or SOCKS5)                                     | L5 SOCKS5 Proxy                   | SOCKS5 proxy server (`danted`) rejected credentials or `socksmethod` mismatches connection auth config.                                                                                                                                                                                                                                            | [Architecture Patterns](references/architecture-patterns-and-remediation.md#pattern-3a-cloud-sql-psa-or-tls-enforced-db-via-socks5-proxy-vm)
**`[10005] Connection was forcibly closed`** (`ECONNRESET` / `Connection reset by peer` / `EOFException`) | L4–L7 TLS, Cloud SQL, or Idle NAT | TCP handshake succeeded, then reset mid-stream: (1) Cloud SQL for MySQL Direct Private Service Connect fails against an SSL-only Cloud SQL instance (that connector supports only unencrypted traffic), (2) TLS/SNI mismatch, or (3) 20-minute (1,200s) Private Service Connect NAT TCP idle timeout exceeded. | [Step 2 (Pattern 3B)](#step-2-verify-load-balancer-and-backend-architecture-pattern) and [Step 6](#step-6-diagnose-application-layer-resets-10005-tls-and-idle-timeouts)

## Fast-Triage and Early Exit Matrix

Before running deep infrastructure checks, apply these fast-exit rules:

-   **Rule 1 (URL Scheme Validation):** HTTP/REST-based connectors require
    `http://` or `https://` in the Endpoint/Host URL field; database connectors
    (MySQL, PostgreSQL, SQL Server, Oracle) require a bare hostname or IP
    without a scheme.
-   **Rule 2 (DNS vs. IP Isolation):** Only run Step 4 (Two-Zone Cloud DNS) if
    the connection host uses a **hostname/FQDN** or throws
    `UnknownHostException` / `UnresolvedAddressException`. If configured with a
    raw IP (such as `endpointIp`), skip Step 4 completely.
-   **Rule 3 (Why `ACCEPTED` Does Not Guarantee a Valid Backend):** A Producer
    Private Service Connect Service Attachment bridges into the Producer VPC via
    an L4 or L7 Internal Load Balancer. Even when `connectedEndpoints[].status`
    is `ACCEPTED`, traffic still fails if:
    1.  An L4 Pass-Through ILB (`INTERNAL`) is attached directly to a Hybrid NEG
        (`NON_GCP_PRIVATE_IP_PORT`) — invalid on Google Cloud; requires a
        Regional Internal Proxy NLB (`INTERNAL_MANAGED`) +
        `REGIONAL_MANAGED_PROXY` subnet.
    2.  The Producer VPC lacks an ingress firewall rule allowing **every**
        subnet in `serviceAttachment.natSubnets[]` (plus `35.191.0.0/16` and
        `130.211.0.0/22` for health checks).

## Step-by-Step Diagnostic Protocol

### Step 0: Extract Connection Config and Tenant Project ID

Fetch the connection with `view=FULL` to inspect `configVariables`,
`destinationConfigs`, `status`, and `serviceDirectory` (which contains
`CONNECTOR_TENANT_PROJECT`, formatted as
`projects/CONNECTOR_TENANT_PROJECT/locations/...`):

```bash
curl -sS -H "Authorization: Bearer $(gcloud auth print-access-token)" \
  "https://connectors.googleapis.com/v1/projects/PROJECT_ID/locations/LOCATION/connections/CONNECTION_NAME?view=FULL"
```

Determine whether the target host is a **Public IP / Public Hostname** (go to
Public Branch) or a **Private Endpoint Attachment IP / Private Hostname** (go to
Step 1).

--------------------------------------------------------------------------------

### Public IP and External Endpoint Branch (`STATIC_IP` vs `AUTO_IP`)

Integration Connectors executes inside a Google-managed tenant project,
so outbound internet traffic **never** traverses your customer VPC or your
customer VPC's Cloud NAT gateway.

```bash
# Inspect regional egress mode (AUTO_IP vs STATIC_IP) and assigned regional egressIps
curl -sS -H "Authorization: Bearer $(gcloud auth print-access-token)" \
  "https://connectors.googleapis.com/v1/projects/PROJECT_ID/locations/LOCATION/regionalSettings"
```

-   **`networkConfig.egressMode: "AUTO_IP"` (default):** Outbound traffic uses
    dynamic, rotating Google Cloud ephemeral IPs. If the external firewall
    enforces IP allowlisting, connections fail with `[10004]` timeout or `403`.
-   **`networkConfig.egressMode: "STATIC_IP"`:** Assigns **4 regional static NAT
    IPs** in `networkConfig.egressIps`. All connections in
    `(PROJECT_ID, LOCATION)` share these 4 IPs, and the external firewall must
    allowlist **all 4 IPs**.
    -   **Never toggle `STATIC_IP` back to `AUTO_IP` to troubleshoot:**
        Switching to `AUTO_IP` permanently releases the 4 allocated IP
        addresses and allocates 4 brand-new IPs if `STATIC_IP` is re-enabled
        later.
    -   **Static Egress IP Disambiguation (Application Integration Bypass):**
        Integration Connectors' 4 `regionalSettings` static IPs apply **only**
        to Integration Connectors tasks (`GenericConnectorTask`), not to
        Application Integration native `GenericRestV2Task` (Call REST Endpoint)
        or `SFDC_CHANNEL` triggers. See
        [Public Outbound Static IP Configuration](references/architecture-patterns-and-remediation.md#public-outbound-static-ip-configuration-static_ip)
        for the `PATCH` command to enable `STATIC_IP` and the step-by-step
        Application Integration bypass remediation.

--------------------------------------------------------------------------------

### Step 1: Verify Private Service Connect Endpoint Attachment and Service Attachment Handshake

1.  **Inspect the Integration Connectors Endpoint Attachment:**

    ```bash
    # Get Endpoint Attachment in LOCATION (pass view=ENDPOINT_ATTACHMENT_VIEW_FULL to include state)
    curl -sS -H "Authorization: Bearer $(gcloud auth print-access-token)" \
      "https://connectors.googleapis.com/v1/projects/PROJECT_ID/locations/LOCATION/endpointAttachments/ENDPOINT_ATTACHMENT_NAME?view=ENDPOINT_ATTACHMENT_VIEW_FULL"
    ```

    Record `serviceAttachment` (the Producer Service Attachment URI),
    `endpointIp` (for example `10.240.0.2`), and `state` (`ACCEPTED` vs.
    `ACCEPTED_NOT_PROGRAMMED` / `PENDING` / `REJECTED`).
    -   `ACCEPTED_NOT_PROGRAMMED`: the service producer accepted the attachment,
        but endpoint forwarding programming has not completed yet.
    -   `PENDING` / `REJECTED` (or `endpointIp` is empty): the Producer Service
        Attachment rejected or has not accepted the tenant project.

2.  **Inspect the Producer VPC Service Attachment:**

    ```bash
    gcloud compute service-attachments describe "SERVICE_ATTACHMENT_NAME" \
      --region="LOCATION" \
      --project="PRODUCER_PROJECT_ID" \
      --format="yaml(name,connectionPreference,consumerAcceptLists,consumerRejectLists,connectedEndpoints,natSubnets,targetService,reconcileConnections)"
    ```

    -   Verify `CONNECTOR_TENANT_PROJECT` (the tenant project ID from Step 0
        `serviceDirectory`, **not** just your customer `PROJECT_ID`) is listed
        in `consumerAcceptLists` with sufficient `connectionLimit`, and its
        entry in `connectedEndpoints[]` has `status: ACCEPTED`.
    -   Record **all** subnets in `natSubnets[]` and the `targetService`
        (Forwarding Rule). See
        [Private Service Connect Service Attachment Consumer Allowlisting and Reconciliation](references/architecture-patterns-and-remediation.md#private-service-connect-service-attachment-consumer-allowlisting-and-reconciliation)
        to allowlist `CONNECTOR_TENANT_PROJECT` with `--reconcile-connections`.

### Step 2: Verify Load Balancer and Backend Architecture Pattern

Identify which of the 6 supported private architectures the backend uses, and
run the read-only verification commands in
[Architecture Patterns and Remediation](references/architecture-patterns-and-remediation.md):

Pattern        | Backend Target                                                   | Required Producer Topology                                                                                                                                         | Classic Failure Mode
-------------- | ---------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------ | --------------------
**Pattern 1**  | Compute Engine VM / GKE in VPC                                   | Private Service Connect SA → L4 Pass-Through ILB (`INTERNAL`) → Instance Group / Zonal NEG (`GCE_VM_IP` / `GCE_VM_IP_PORT`)                                        | Firewall blocks `natSubnets[]` or health check probes (`35.191.0.0/16`, `130.211.0.0/22`).
**Pattern 2**  | On-Premises / Multi-Cloud via VPN or Interconnect                | Private Service Connect SA → **Regional Internal Proxy NLB (`INTERNAL_MANAGED`)** + `REGIONAL_MANAGED_PROXY` subnet → Hybrid NEG (`NON_GCP_PRIVATE_IP_PORT`)       | Using L4 Pass-Through ILB (`INTERNAL`) with Hybrid NEG, missing Proxy-Only subnet, or on-prem firewall blocking Proxy-Only subnet CIDR.
**Pattern 3A** | Cloud SQL (PSA) or TLS-Enforced DB via Proxy                     | Private Service Connect SA → L4 ILB → SOCKS5 Proxy VM (`danted` listening on `0.0.0.0:1080`) → Target DB                                                           | `danted` bound to `127.0.0.1` instead of `0.0.0.0`, or proxy auth mismatch (`[10003]`).
**Pattern 3B** | Cloud SQL Direct Private Service Connect                         | Private Service Connect Endpoint Attachment → Cloud SQL Built-in Private Service Connect Service Attachment (`allowedConsumerProjects` includes `CONNECTOR_TENANT_PROJECT`) | Using proxy-only `cloudsql-postgresql`/`cloudsql-sqlserver` connector instead of generic `mysql`/`postgresql`/`sqlserver` (or `cloudsql-mysql` with **Use Host** / Private Service Connect host type enabled), or using `cloudsql-mysql` against an SSL-only Cloud SQL instance (that connector supports only unencrypted traffic).
**Pattern 3C** | 3rd-Party SaaS Private Service Connect (MongoDB Atlas, Snowflake) | Private Service Connect SA → Regional Internal Proxy LB (`INTERNAL_MANAGED`) → Private Service Connect NEG (`PRIVATE_SERVICE_CONNECT`) → 3rd-Party SA              | Producer SaaS only allowlists customer `PROJECT_ID` and rejects `CONNECTOR_TENANT_PROJECT`; solved by chaining through customer VPC Private Service Connect NEG.
**Pattern 4**  | Cloud Run / Cloud Run functions (Private)                        | Private Service Connect SA → Regional Internal ALB (`INTERNAL_MANAGED`) + `REGIONAL_MANAGED_PROXY` subnet → Serverless NEG (`SERVERLESS`)                          | Using an L4 passthrough `INTERNAL` ILB instead of an L7 `INTERNAL_MANAGED` ALB + `REGIONAL_MANAGED_PROXY` subnet, or placing the ALB/Serverless NEG outside the Cloud Run service's project/Shared VPC under `ingress=internal`.

### Step 3: Run Producer VPC Network Intelligence Connectivity Tests

Because `CONNECTOR_TENANT_PROJECT` (from `serviceDirectory`) is Google-managed,
running a Connectivity Test with a source inside `CONNECTOR_TENANT_PROJECT`
returns `UNDETERMINED` (`PERMISSION_DENIED`) for customer identities. Instead,
test the exact Producer VPC data path by sourcing the test from an IP inside the
Producer Service Attachment's **`natSubnets[]`** (or the
**`REGIONAL_MANAGED_PROXY`** subnet for Pattern 2/4) to the ILB VIP or backend
IP. See [Connectivity Tests and DNS](references/connectivity-tests-and-dns.md)
for the exact commands and YAML trace interpretation (`DELIVER`,
`DROP: FIREWALL_RULE`, `DROP: PRIVATE_TRAFFIC_TO_INTERNET`).

### Step 4: Verify Two-Zone Cloud DNS Resolution (Private FQDNs)

If the connection uses a private hostname and fails with `UnknownHostException`
or `UnresolvedAddressException`, verify all 4 links of the Two-Zone Cloud DNS
chain (full commands in
[Connectivity Tests and DNS](references/connectivity-tests-and-dns.md#two-zone-cloud-dns-architecture-and-diagnostic-protocol)):

1.  **Customer VPC Private Cloud DNS Zone:** Authoritative private zone in your
    VPC containing an `A` record mapping the hostname to the **Integration
    Connectors Endpoint Attachment `endpointIp`** (not the backend's direct IP
    if routing across Private Service Connect).
2.  **Integration Connectors Managed Zone:** Peering zone configured in
    Integration Connectors
    (`GET .../v1/projects/PROJECT_ID/locations/global/managedZones`) pointing
    `dns` and `targetProject`/`targetVpc` to your VPC.
3.  **IAM `roles/dns.peer`:**
    `service-CONNECTION_PROJECT_NUMBER@gcp-sa-connectors.iam.gserviceaccount.com`
    **must** hold `roles/dns.peer` in the project hosting the target VPC
    (`targetProject`).
4.  **Cloud DNS Peering Transitivity and Hybrid Forwarding:** Cloud DNS peering
    supports at most **one** transitive peering hop (3 VPC networks total). A
    peering zone *can* resolve via a forwarding zone or outbound server policy
    in `targetVpc` (such as to on-premises DNS), provided `targetVpc` uses
    `GLOBAL` dynamic routing or has a VM, VLAN attachment, or Cloud VPN tunnel
    in the same region as the consumer.

### Step 5: Audit Multi-NAT Subnets, Firewall Logs, and Guest OS Binding

1.  **Multi-NAT Secondary Subnet Trap (`natSubnets[1..N]`):** When a Service
    Attachment has multiple NAT subnets (`natSubnets: [subnet-a, subnet-b]`),
    Private Service Connect allocates IPs across all of them. If your Producer
    VPC ingress firewall only allows `subnet-a`, connections assigned an IP from
    `subnet-b` fail with `[10004] Connection timed out`. Verify every CIDR in
    `natSubnets[]` (plus `35.191.0.0/16` and `130.211.0.0/22`) is allowed:

    ```bash
    gcloud compute firewall-rules list --project="PRODUCER_PROJECT_ID" \
      --filter="network:VPC_NAME AND direction:INGRESS" \
      --format="table(name,allowed,sourceRanges,targetTags,disabled)"
    ```
2.  **Guest OS Loopback Binding (`127.0.0.1` vs. `0.0.0.0`):** On backend VMs or
    SOCKS5 proxies, verify the daemon listens on `0.0.0.0:PORT` or the VM's
    primary internal IP (`ss -tlpn | grep :PORT`), never `127.0.0.1:PORT`.

### Step 6: Diagnose Application-Layer Resets (`[10005]`), TLS, and Idle Timeouts

If packets reach the backend but fail with
`[10005] Connection was forcibly closed` / `ECONNRESET`:

-   **Cloud SQL for MySQL Direct Private Service Connect (`sslMode`):** Per the
    Cloud SQL for MySQL connector documentation, the **Cloud SQL for MySQL**
    connector supports only unencrypted traffic and does not support instances
    configured to "Allow only SSL connections" (`ENCRYPTED_ONLY` or
    `TRUSTED_CLIENT_CERTIFICATE_REQUIRED`). If you use that connector over
    Direct Private Service Connect, set
    `--ssl-mode=ALLOW_UNENCRYPTED_AND_ENCRYPTED` (requires user confirmation;
    note that while Google Cloud encrypts VPC network traffic in transit—see
    [Encryption in transit](https://docs.cloud.google.com/docs/security/encryption-in-transit.md.txt)—allowing
    unencrypted database traffic provides no end-to-end TLS server identity
    verification), or switch to a connector/proxy setup that supports SSL (such
    as generic PostgreSQL with `sslmode: require`/`verify-full`, or Cloud SQL
    Auth Proxy over SOCKS5). Do not treat `SQLSTATE [28000]` (invalid
    authorization specification) as a TLS handshake signature.
-   **20-Minute Private Service Connect NAT Idle Timeout (1,200s):** Per the
    [Private Service Connect producer documentation](https://docs.cloud.google.com/vpc/docs/configure-private-service-connect-producer.md.txt),
    the TCP Established Connection Idle Timeout for Private Service Connect NAT
    is **20 minutes (1,200 seconds)**, and Integration Connectors does not
    expose user-configurable CData JDBC pool timeout overrides under
    `CLOUD_RUN_MST`.
    Mitigate idle resets by configuring TCP keepalives well below 20 minutes
    (for example Linux `net.ipv4.tcp_keepalive_time = 60` or PostgreSQL
    `tcp_keepalives_idle = 60`) on the backend database, VM, or SOCKS5 proxy,
    and configuring `EXPONENTIAL_BACKOFF` task retry policies in Application
    Integration.

## Escalate to Cloud Customer Care

If all Private Service Connect, firewall, load balancer, DNS, and SSL checks
pass, collect the network diagnostic bundle in
[Escalate to Cloud Customer Care](references/connectivity-tests-and-dns.md#escalate-to-cloud-customer-care)
and file a case at [Cloud Customer Care](https://cloud.google.com/support).

## Reference Files

-   [Usage Attribution](references/attribution.md): Mandatory
    `CLOUDSDK_METRICS_REQUEST_ATTRIBUTION` and `User-Agent` rules for terminal
    commands.
-   [Architecture Patterns and Remediation](references/architecture-patterns-and-remediation.md):
    Verification and remediation commands across Public `STATIC_IP` (including
    Application Integration bypass disambiguation), Private Service Connect
    Service Attachments, and Private Patterns 1, 2, 3A, 3B, 3C, and 4.
-   [Connectivity Tests and DNS](references/connectivity-tests-and-dns.md):
    Producer VPC Connectivity Test commands, trace outcome analysis, Two-Zone
    Cloud DNS troubleshooting, and Cloud Customer Care escalation template.
