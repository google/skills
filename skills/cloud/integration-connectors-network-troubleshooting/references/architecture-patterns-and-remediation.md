# Architecture Patterns, Verification, and Remediation Playbook

Use this reference to verify and remediate Public Outbound Static IPs
(`STATIC_IP`), Private Service Connect Service Attachments, VPC Firewalls, and
all 6 Private Backend Topologies (Patterns 1, 2, 3A, 3B, 3C, and 4). Always
display the exact command and obtain explicit user confirmation before executing
any state-changing `PATCH` or `gcloud` mutation.

-   [Public Outbound Static IP Configuration (`STATIC_IP`)](#public-outbound-static-ip-configuration-static_ip)
-   [Private Service Connect Service Attachment Consumer Allowlisting and Reconciliation](#private-service-connect-service-attachment-consumer-allowlisting-and-reconciliation)
-   [Pattern 1: VPC Compute Engine VMs and Google Kubernetes Engine (GKE) (L4 Pass-Through ILB)](#pattern-1-vpc-compute-engine-vms-and-google-kubernetes-engine-gke-l4-pass-through-ilb)
-   [Pattern 2: On-Premises or Hybrid via Cloud VPN or Interconnect (Proxy NLB and Hybrid NEG)](#pattern-2-on-premises-or-hybrid-via-cloud-vpn-or-interconnect-proxy-nlb-and-hybrid-neg)
-   [Pattern 3A: Cloud SQL (PSA) or TLS-Enforced DB via SOCKS5 Proxy VM](#pattern-3a-cloud-sql-psa-or-tls-enforced-db-via-socks5-proxy-vm)
-   [Pattern 3B: Cloud SQL Direct Private Service Connect (`allowedConsumerProjects` and `sslMode`)](#pattern-3b-cloud-sql-direct-private-service-connect-allowedconsumerprojects-and-sslmode)
-   [Pattern 3C: Third-Party SaaS Private Service Connect via Customer VPC Private Service Connect NEG Proxy Chain](#pattern-3c-third-party-saas-private-service-connect-via-customer-vpc-private-service-connect-neg-proxy-chain)
-   [Pattern 4: Serverless Cloud Run or Cloud Run functions (Regional Internal ALB and Serverless NEG)](#pattern-4-serverless-cloud-run-or-cloud-run-functions-regional-internal-alb-and-serverless-neg)

## Public Outbound Static IP Configuration (`STATIC_IP`)

When a connection targets a public IP or SaaS endpoint behind an IP allowlist:

```bash
# 1. Read-only: inspect current regional egressMode and egressIps
curl -sS -H "Authorization: Bearer $(gcloud auth print-access-token)" \
  "https://connectors.googleapis.com/v1/projects/PROJECT_ID/locations/LOCATION/regionalSettings"

# 2. Remediation (requires user confirmation): enable STATIC_IP in LOCATION
curl -X PATCH \
  -H "Authorization: Bearer $(gcloud auth print-access-token)" \
  -H "Content-Type: application/json" \
  -d '{"networkConfig": {"egressMode": "STATIC_IP"}}' \
  "https://connectors.googleapis.com/v1/projects/PROJECT_ID/locations/LOCATION/regionalSettings?updateMask=networkConfig.egressMode"
```

After the long-running operation completes, re-run the
`GET .../regionalSettings` call, extract all **4** IP addresses in
`networkConfig.egressIps`, and allowlist all 4 IPs on the external firewall.

> **WARNING:** Once `STATIC_IP` is enabled, **never** switch `egressMode` back
> to `AUTO_IP` as a troubleshooting step. Switching to `AUTO_IP` permanently
> releases your 4 allocated static IP addresses, and re-enabling `STATIC_IP`
> allocates 4 brand-new IPs.

### Disambiguating Application Integration Static IP Bypasses

Integration Connectors' 4 `regionalSettings` static IPs apply **only** to
**Integration Connectors tasks (`GenericConnectorTask`)**. If `egressMode` is
already `STATIC_IP` (and Cloud Audit Logs confirm it was never toggled to
`AUTO_IP`) yet the external SaaS/firewall still sees rotating, non-allowlisted
source IPs, inspect active Application Integration workflows in the same region
(GET
`https://integrations.googleapis.com/v1/projects/PROJECT_ID/locations/LOCATION/integrations`
and their active versions) for:

1.  **Call REST Endpoint (`GenericRestV2Task`):** Bypasses Integration
    Connectors and egresses from dynamic Google-managed IP pools. Remediate by
    routing those REST calls through an Integration Connectors **HTTP**
    (`providers/default/connectors/http/versions/1`) or SaaS connection in the
    same region. If the new connection references Secret Manager credentials,
    grant both `roles/secretmanager.viewer` and
    `roles/secretmanager.secretAccessor` to the connection's `serviceAccount`
    (see `integration-connectors-troubleshooting` for full Secret Manager IAM
    verification).
2.  **Native Salesforce Trigger (`SFDC_CHANNEL`):** Also runs on Application
    Integration's dynamic egress pools; relax IP restrictions on the trigger's
    Connected App (protected by OAuth/TLS) or migrate to event push /
    Integration Connectors Eventing.

## Private Service Connect Service Attachment Consumer Allowlisting and Reconciliation

Every private Integration Connectors connection originates from its
Google-managed Tenant Project ID (`CONNECTOR_TENANT_PROJECT`, typically ending
in `-tp`; always copy the exact value from the connection's `serviceDirectory`
field from `GET .../connections/CONNECTION_NAME?view=FULL`).

1.  **Why allowlisting only `PROJECT_ID` fails:** Even if your Endpoint
    Attachment is created in `PROJECT_ID`, the underlying Private Service
    Connect consumer traffic originates from `CONNECTOR_TENANT_PROJECT` (the
    service-directory tenant project). Include `CONNECTOR_TENANT_PROJECT` in the
    Producer Service Attachment's `consumerAcceptLists` with a sufficient
    connection limit (for example `10` or `20`).
2.  **Updating `consumerAcceptLists` and reconciling existing endpoints
    (requires user confirmation):** `--consumer-accept-list` replaces the list
    on the Service Attachment, so include all existing entries from
    `gcloud compute service-attachments describe` plus
    `CONNECTOR_TENANT_PROJECT=20`. Pass `--reconcile-connections` to re-apply
    accept-list changes to existing endpoints in `ACCEPTED` or `REJECTED` state
    (a `PENDING` endpoint resolves automatically once the accept list and
    connection limit permit it):

    ```bash
    # State-changing: requires user confirmation before running
    gcloud compute service-attachments update "SERVICE_ATTACHMENT_NAME" \
      --region="LOCATION" \
      --project="PRODUCER_PROJECT_ID" \
      --consumer-accept-list="EXISTING_PROJECT_1=10,CONNECTOR_TENANT_PROJECT=20" \
      --reconcile-connections
    ```
3.  **Critical Warning on Deleting Connections:** Deleting a connection breaks
    referencing Application Integration tasks and drops its provisioned runtime
    endpoint, OAuth authorizations, and event subscriptions. Prefer updating or
    suspending/resuming existing connections rather than deleting them.

## Pattern 1: VPC Compute Engine VMs and Google Kubernetes Engine (GKE) (L4 Pass-Through ILB)

**Topology:** Endpoint Attachment → Producer Private Service Connect Service
Attachment → Internal Passthrough Network Load Balancer
(`loadBalancingScheme: INTERNAL`) → Instance Group / Zonal NEG (`GCE_VM_IP` /
`GCE_VM_IP_PORT`).

```bash
# 1. Inspect the Producer Forwarding Rule and Backend Service
gcloud compute forwarding-rules describe "FORWARDING_RULE_NAME" \
  --region="LOCATION" --project="PRODUCER_PROJECT_ID"

gcloud compute backend-services describe "BACKEND_SERVICE_NAME" \
  --region="LOCATION" --project="PRODUCER_PROJECT_ID"

# 2. Check live backend health
gcloud compute backend-services get-health "BACKEND_SERVICE_NAME" \
  --region="LOCATION" --project="PRODUCER_PROJECT_ID"

# 3. Inspect every Private Service Connect NAT subnet CIDR assigned to the Service Attachment
gcloud compute networks subnets describe "PSC_NAT_SUBNET_NAME" \
  --region="LOCATION" --project="PRODUCER_PROJECT_ID" \
  --format="yaml(name,ipCidrRange,purpose,privateIpGoogleAccess)"
```

### Pattern 1 Remediation (Requires User Confirmation)

Create or update the Producer VPC ingress firewall rule to allow **every**
subnet in `serviceAttachment.natSubnets[]` plus Google Cloud health check ranges
(`35.191.0.0/16,130.211.0.0/22`) to reach the backend port, scoped strictly to
backend VMs via `--target-tags` (or `--target-service-accounts`):

```bash
# State-changing: requires user confirmation before running
gcloud compute firewall-rules create "allow-psc-nat-and-hc-to-backend" \
  --project="PRODUCER_PROJECT_ID" \
  --network="VPC_NAME" \
  --direction=INGRESS \
  --action=ALLOW \
  --rules="tcp:BACKEND_PORT" \
  --target-tags="BACKEND_TAG" \
  --source-ranges="PSC_NAT_SUBNET_1_CIDR,PSC_NAT_SUBNET_2_CIDR,35.191.0.0/16,130.211.0.0/22"
```

## Pattern 2: On-Premises or Hybrid via Cloud VPN or Interconnect (Proxy NLB and Hybrid NEG)

**Topology:** Endpoint Attachment → Producer Private Service Connect Service
Attachment → Regional Internal Proxy Network Load Balancer
(`loadBalancingScheme: INTERNAL_MANAGED`) + `REGIONAL_MANAGED_PROXY` Subnet →
Hybrid NEG (`NON_GCP_PRIVATE_IP_PORT`) → Cloud Router / Cloud VPN or
Interconnect → On-Premises Host.

### Why L4 Pass-Through ILB (`INTERNAL`) Fails for Hybrid or On-Premises

An Internal Passthrough Network Load Balancer (`loadBalancingScheme: INTERNAL`)
cannot terminate TCP connections or use a Hybrid NEG
(`NON_GCP_PRIVATE_IP_PORT`). Routing from a Private Service Connect Service
Attachment across Cloud VPN or Cloud Interconnect to an on-premises IP
**requires** a **Regional Internal Proxy Network Load Balancer
(`loadBalancingScheme: INTERNAL_MANAGED`, `protocol: TCP`)** backed by an active
**`REGIONAL_MANAGED_PROXY`** subnet in the same region. The Envoy proxy
terminates the Private Service Connect connection and initiates a new TCP
connection sourced from the **`REGIONAL_MANAGED_PROXY` subnet CIDR**.

```bash
# 1. Verify a REGIONAL_MANAGED_PROXY subnet exists in (VPC_NAME, LOCATION)
gcloud compute networks subnets list --project="PRODUCER_PROJECT_ID" \
  --filter="network:VPC_NAME AND region:LOCATION AND purpose=REGIONAL_MANAGED_PROXY" \
  --format="table(name,ipCidrRange,purpose,role)"

# 2. Verify Hybrid NEG endpoints (NON_GCP_PRIVATE_IP_PORT)
gcloud compute network-endpoint-groups list --project="PRODUCER_PROJECT_ID" \
  --filter="networkEndpointType:NON_GCP_PRIVATE_IP_PORT"
gcloud compute network-endpoint-groups list-network-endpoints "HYBRID_NEG_NAME" \
  --zone="ZONE" --project="PRODUCER_PROJECT_ID"

# 3. Verify Cloud Router BGP session and learned routes to the on-premises subnet
gcloud compute routers get-status "ROUTER_NAME" \
  --region="LOCATION" --project="PRODUCER_PROJECT_ID"
```

### Pattern 2 Checklist

1.  Ensure the Regional Internal Proxy NLB uses
    `--load-balancing-scheme=INTERNAL_MANAGED` and `--protocol=TCP`.
2.  Ensure an active `--purpose=REGIONAL_MANAGED_PROXY --role=ACTIVE` subnet (at
    least `/26`, recommended `/23`) exists in `LOCATION`.
3.  Ensure Cloud Router advertises the **`REGIONAL_MANAGED_PROXY` subnet CIDR**
    over BGP to the on-premises network, and the on-premises firewall permits
    inbound traffic from the `REGIONAL_MANAGED_PROXY` CIDR (and health check
    ranges `35.191.0.0/16,130.211.0.0/22`).

## Pattern 3A: Cloud SQL (PSA) or TLS-Enforced DB via SOCKS5 Proxy VM

**Topology:** Endpoint Attachment (with Proxy Host/Port configured on
Connection) → Producer Private Service Connect Service Attachment → L4 ILB →
SOCKS5 Proxy VM (`danted` on `0.0.0.0:1080`) → Cloud SQL Private IP (PSA) or
TLS-Enforced Database.

### Common SOCKS5 Proxy Failure Modes

1.  **`[10001] Connection refused` on port `1080`:**
    -   The SOCKS5 daemon (`danted` or `3proxy`) on the proxy VM is bound to
        `127.0.0.1:1080` instead of `0.0.0.0:1080`
        (`internal: 0.0.0.0 port = 1080`), or the VPC firewall blocks
        `natSubnets[]` / health check ranges (`35.191.0.0/16,130.211.0.0/22`) on
        `tcp:1080`.
2.  **`[10003] Authentication failed` (under `[Proxy Error]`):**
    -   `socksmethod` in `/etc/danted.conf` (`username` vs. `none`) does not
        match the proxy authentication settings on the Integration Connectors
        connection, or the proxy user password in Secret Manager does not match
        the OS/proxy user on the VM.
3.  **`[10004] Connection timed out` from Proxy VM to Cloud SQL PSA:**
    -   The proxy VM runs in a VPC that lacks Private Services Access
        (`servicenetworking-googleapis-com`) VPC peering to the Cloud SQL
        instance, or Cloud SQL Authorized Networks / egress firewall blocks the
        proxy VM's internal IP.

```text
# Reference least-privilege /etc/danted.conf on the SOCKS5 Proxy VM:
logoutput: syslog
user.privileged: root
user.unprivileged: nobody
internal: 0.0.0.0 port = 1080
external: ens4
socksmethod: username
clientmethod: none
client pass {
    from: PSC_NAT_SUBNET_CIDR to: 0.0.0.0/0
    log: error connect disconnect
}
socks pass {
    from: PSC_NAT_SUBNET_CIDR to: DB_HOST_IP/32
    log: error connect disconnect
}
```

## Pattern 3B: Cloud SQL Direct Private Service Connect (`allowedConsumerProjects` and `sslMode`)

**Topology:** Endpoint Attachment → Cloud SQL Built-in Private Service Connect
Service Attachment (no customer ILB or proxy VM required).

```bash
# Inspect Cloud SQL Private Service Connect settings, allowedConsumerProjects, serviceAttachmentLink, and sslMode
gcloud sql instances describe "CLOUDSQL_INSTANCE_NAME" \
  --project="PRODUCER_PROJECT_ID" \
  --format="yaml(settings.ipConfiguration.pscConfig,settings.ipConfiguration.sslMode,pscServiceAttachmentLink)"
```

### Three Critical Cloud SQL Direct Private Service Connect Rules

1.  **Use a generic DB connector (`mysql`, `postgresql`, `sqlserver`) or
    `cloudsql-mysql` (with Private Service Connect Host Type / Use Host
    enabled):**
    -   Dedicated `cloudsql-postgresql` and `cloudsql-sqlserver` connectors
        require the Cloud SQL Auth Proxy over a Pattern 3A SOCKS5 proxy VM. For
        Direct Private Service Connect without a proxy VM, use a generic
        **MySQL**, **PostgreSQL**, or **SQL Server** connector on port `3306`,
        `5432`, or `1433` (or **Cloud SQL for MySQL** with **Host Type** set to
        **Private Service Connect** / **Use Host** enabled).
2.  **Allowlist `CONNECTOR_TENANT_PROJECT` in `allowedConsumerProjects`:**
    -   `settings.ipConfiguration.pscConfig.allowedConsumerProjects` must
        include `CONNECTOR_TENANT_PROJECT` (the tenant project ID from
        `serviceDirectory`) in addition to `PROJECT_ID`.
3.  **Cloud SQL for MySQL SSL limitation (`sslMode`):**

    -   Per the Cloud SQL for MySQL connector documentation, the **Cloud SQL for
        MySQL** connector supports only unencrypted traffic; instances
        configured to "Allow only SSL connections" (`ENCRYPTED_ONLY` or
        `TRUSTED_CLIENT_CERTIFICATE_REQUIRED`) are not supported. (By contrast,
        the generic PostgreSQL connector supports SSL `require` / `verify-full`,
        and dedicated Cloud SQL Auth Proxy over a Pattern 3A SOCKS5 proxy
        forwards encrypted traffic.) Note that `SQLSTATE [28000]` is an
        authorization error (invalid credentials or grants), not a TLS handshake
        signature.
    -   If using the Cloud SQL for MySQL connector over Direct Private Service
        Connect and the user explicitly accepts the security trade-off (database
        connections will not have end-to-end TLS server identity verification,
        relying only on Google Cloud's underlying
        [encryption in transit](https://docs.cloud.google.com/docs/security/encryption-in-transit.md.txt)),
        set `--ssl-mode=ALLOW_UNENCRYPTED_AND_ENCRYPTED`. **Important:**
        `--allowed-psc-projects` **overwrites** the entire
        `allowedConsumerProjects` list on the Cloud SQL instance, which can drop
        existing Private Service Connect consumers on a shared instance. Inspect
        the current list first via `gcloud sql instances describe`, include
        **all** pre-existing `allowedConsumerProjects` alongside
        `CONNECTOR_TENANT_PROJECT`, or omit `--allowed-psc-projects` when
        `CONNECTOR_TENANT_PROJECT` is already allowlisted:

        ```bash
        # State-changing: requires user confirmation before running.
        # Warning: --allowed-psc-projects replaces the entire allowlist.
        # Include all existing allowedConsumerProjects from `gcloud sql instances describe`,
        # or omit --allowed-psc-projects if CONNECTOR_TENANT_PROJECT is already listed.
        gcloud sql instances patch "CLOUDSQL_INSTANCE_NAME" \
          --project="PRODUCER_PROJECT_ID" \
          --allowed-psc-projects="EXISTING_PROJECT_1,PROJECT_ID,CONNECTOR_TENANT_PROJECT" \
          --ssl-mode=ALLOW_UNENCRYPTED_AND_ENCRYPTED
        ```

## Pattern 3C: Third-Party SaaS Private Service Connect via Customer VPC Private Service Connect NEG Proxy Chain

**Topology:** Integration Connectors Endpoint Attachment → Customer VPC Service
Attachment → Regional Internal Proxy LB (`INTERNAL_MANAGED`) → Private Service
Connect NEG (`PRIVATE_SERVICE_CONNECT`) → Third-Party SaaS Service Attachment
(such as MongoDB Atlas or Snowflake).

When a third-party SaaS provider only allowlists your customer `PROJECT_ID` on
its Private Service Connect Service Attachment and refuses to allowlist the
Google-managed `CONNECTOR_TENANT_PROJECT` (from `serviceDirectory`), chain
Private Service Connect through your customer VPC:

1.  Create a Private Service Connect NEG
    (`--network-endpoint-type=PRIVATE_SERVICE_CONNECT` with
    `--psc-target-service=THIRD_PARTY_SERVICE_ATTACHMENT_URI`) in `PROJECT_ID`
    (which the SaaS provider already allowlisted).
2.  Attach the Private Service Connect NEG to a Regional Internal Proxy Load
    Balancer (`INTERNAL_MANAGED` with a `REGIONAL_MANAGED_PROXY` subnet) in
    `PROJECT_ID`.
3.  Publish that Regional Internal Proxy LB via your own Producer Service
    Attachment in `PROJECT_ID` that allowlists `CONNECTOR_TENANT_PROJECT`.

```bash
# Inspect Private Service Connect NEGs in the customer VPC
gcloud compute network-endpoint-groups list --project="PRODUCER_PROJECT_ID" \
  --filter="networkEndpointType:PRIVATE_SERVICE_CONNECT" \
  --format="yaml(name,networkEndpointType,pscTargetService,pscData,region)"
```

## Pattern 4: Serverless Cloud Run or Cloud Run functions (Regional Internal ALB and Serverless NEG)

**Topology:** Endpoint Attachment → Producer Private Service Connect Service
Attachment → Regional Internal Application Load Balancer (`INTERNAL_MANAGED`) +
`REGIONAL_MANAGED_PROXY` Subnet → Serverless NEG (`SERVERLESS`) → Cloud Run /
Cloud Run functions.

```bash
# 1. Inspect Serverless NEGs in LOCATION
gcloud compute network-endpoint-groups list --project="PRODUCER_PROJECT_ID" \
  --filter="region:LOCATION AND networkEndpointType:SERVERLESS"

# 2. Inspect Cloud Run ingress settings
gcloud run services describe "CLOUD_RUN_SERVICE_NAME" \
  --region="LOCATION" --project="PRODUCER_PROJECT_ID" \
  --format="yaml(metadata.name,metadata.annotations,status.url)"
```

-   Verify the load balancer is a **Regional Internal Application Load Balancer
    (`INTERNAL_MANAGED`)** backed by a `REGIONAL_MANAGED_PROXY` subnet (not an
    L4 passthrough `INTERNAL` ILB).
-   Verify `run.googleapis.com/ingress` on the Cloud Run service: **`internal`**
    (least privilege) already allows Regional Internal ALBs in the same project
    or Shared VPC; `internal-and-cloud-load-balancing` additionally permits
    External ALBs. Check that the Internal ALB and Serverless NEG reside in the
    same project or Shared VPC allowed by `internal`.
-   If the connection sends HTTPS requests to the Internal ALB using a custom
    private hostname, ensure the Internal ALB forwarding rule's TLS certificate
    Subject Alternative Name (SAN) matches the hostname configured in Two-Zone
    Cloud DNS.
