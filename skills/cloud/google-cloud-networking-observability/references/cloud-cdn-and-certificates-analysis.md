# Cloud CDN and Certificates Analysis Reference

Use Compute Engine, Certificate Manager, and Cloud Storage control-plane
inspection, Load Balancing request logs (`http_load_balancer`), BigQuery
(`_AllLogs`), Cloud Monitoring metrics (`https_lb_rule`), and read-only external
HTTP/TLS checks to troubleshoot Certificate Manager and Google-managed SSL
certificates, Cloud CDN cache misses or bypasses, negative caching, Signed URLs
and cookies, Cloud Storage backend buckets, and URL map rewrites, header
actions, or CORS issues.

## Table of Contents

- [1. Control-Plane Discovery and External HTTP/TLS
  Checks](#1-control-plane-discovery-and-external-httptls-checks): Lines 28-116
- [2. Certificate Manager and Managed SSL
  Certificates](#2-certificate-manager-and-managed-ssl-certificates): Lines
  118-252
- [3. Cloud CDN Logs, Metrics, Cache Modes, and Bypass
  Causes](#3-cloud-cdn-logs-metrics-cache-modes-and-bypass-causes): Lines
  254-420
- [4. Negative Caching, Private Buckets, Signed URLs, and URL Map
  Rules](#4-negative-caching-private-buckets-signed-urls-and-url-map-rules):
  Lines 422-518
- [5. Common Symptoms and Remediations](#5-common-symptoms-and-remediations):
  Lines 520-530
- [6. Reference Documentation](#6-reference-documentation): Lines 532-545

## 1. Control-Plane Discovery and External HTTP/TLS Checks

Trace the frontend-to-origin chain (`Forwarding Rule -> Target HTTPS/HTTP Proxy
-> Certificate Map / SSL Certificate -> URL Map -> Backend Service or Backend
Bucket -> Cloud Storage Bucket or Origin`). Always pass `--quiet` on optional
APIs (`gcloud certificate-manager`) so disabled APIs fail fast instead of
waiting on an interactive enablement prompt, and use compact `--limit`
projections so large projects do not truncate output:

```bash
# 1. Forwarding rules, target HTTPS and HTTP proxies, URL maps, backend buckets, and backend services
gcloud compute forwarding-rules list --project={project_id} --limit=50 \
  --format="table(name,region.basename(),IPAddress,portRange,loadBalancingScheme,target.basename())" --quiet

gcloud compute target-https-proxies list --project={project_id} --limit=50 \
  --format="table(name,region.basename(),urlMap.basename(),certificateMap.basename(),sslCertificates.map().basename().list():label=SSL_CERTS,sslPolicy.basename())" --quiet

gcloud compute target-http-proxies list --project={project_id} --limit=50 \
  --format="table(name,region.basename(),urlMap.basename())" --quiet

gcloud compute url-maps describe {url_map} --global --project={project_id} \
  --format="yaml(name,defaultService,defaultRouteAction,defaultUrlRedirect,hostRules,pathMatchers,headerAction)" --quiet

gcloud compute backend-buckets list --project={project_id} --limit=50 \
  --format="table(name,bucketName,enableCdn,cdnPolicy.cacheMode,cdnPolicy.defaultTtl,cdnPolicy.negativeCaching,cdnPolicy.signedUrlKeyNames.list())" --quiet

gcloud compute backend-services list --project={project_id} --limit=50 \
  --format="table(name,region.basename(),loadBalancingScheme,enableCDN,cdnPolicy.cacheMode,cdnPolicy.signedUrlKeyNames.list(),logConfig.enable)" --quiet

# 2. Certificate Manager (check both --location=global and --location={region} when regional proxies exist) and classic SSL certificates
gcloud certificate-manager certificates list --location=global --project={project_id} --limit=50 \
  --format="table(name.basename(),scope,managed.state,managed.domains.list(),managed.dnsAuthorizations.map().basename().list():label=DNS_AUTHS,sanDnsnames.list(),expireTime)" --quiet

# gclbTargets lists only target proxies that a forwarding rule references; the proxy's certificateMap field is authoritative.
gcloud certificate-manager maps list --location=global --project={project_id} --limit=50 \
  --format="table(name.basename(),gclbTargets[].targetHttpsProxy.notnull().basename().list():label=HTTPS_PROXIES,gclbTargets[].targetSslProxy.notnull().basename().list():label=SSL_PROXIES)" --quiet

gcloud certificate-manager maps entries list --map={map_name} --location=global --project={project_id} --limit=50 \
  --format="table(name.basename(),hostname,matcher,state,certificates.map().basename().list():label=CERTS)" --quiet

gcloud certificate-manager dns-authorizations list --location=global --project={project_id} --limit=50 \
  --format="table(name.basename(),domain,type,dnsResourceRecord.name,dnsResourceRecord.type,dnsResourceRecord.data)" --quiet

gcloud compute ssl-certificates list --project={project_id} --limit=50 \
  --format="table(name,region.basename(),type,managed.status,managed.domains.list(),subjectAlternativeNames.list():label=SANS,expireTime)" --quiet

# 3. Inspect full CDN / custom-header policy or Cloud Storage bucket config & IAM when implicated
gcloud compute backend-services describe {backend_service} --global --project={project_id} \
  --format="yaml(name,enableCDN,cdnPolicy,compressionMode,customRequestHeaders,customResponseHeaders,backends,logConfig)" --quiet

gcloud compute backend-buckets describe {backend_bucket} --project={project_id} \
  --format="yaml(name,bucketName,enableCdn,cdnPolicy,compressionMode,customResponseHeaders)" --quiet

gcloud storage buckets describe "gs://{bucket_name}" \
  --format="yaml(name,location,uniform_bucket_level_access,public_access_prevention,website_config,cors_config)" --quiet

gcloud storage buckets get-iam-policy "gs://{bucket_name}" --format="yaml(bindings)" --quiet
```

*(For regional URL maps, target proxies, or Certificate Manager resources, pass
`--region={region}` or `--location={region}`.)*

### External Edge HTTP Header and TLS Inspection

Cloud CDN caching, URL map header actions, and TLS termination execute at the
external load balancer edge, so probing origin VMs directly misses edge behavior
and is unnecessary when external probes, backend/URL-map configuration, and load
balancer logs expose the response. Inspect live edge caching headers
(`Cache-Control`, `CDN-Cache-Control`, `Expires`, `Age`, `Vary`, `Set-Cookie`,
`Content-Type`, `ETag`, `Access-Control-Allow-Origin`) and presented TLS
certificates externally using bounded read-only `curl` or `openssl` probes
against the load balancer VIP (validate `{hostname}` against
`^[A-Za-z0-9][A-Za-z0-9.-]*$`, confirm `{vip}` matches the `IPAddress` of an
external forwarding rule (`loadBalancingScheme` `EXTERNAL` or
`EXTERNAL_MANAGED`) discovered in Step 1 as a public IP literal (never loopback,
link-local, RFC 1918/private, CGNAT, ULA, unspecified, or reserved addresses),
and validate `{path}` against `^/[A-Za-z0-9._~:/?#\[\]@!()*+,;=%&-]*$` with no
`$`, backticks, `\`, quotes, or whitespace; enclose IPv6 literals in brackets as
`[{vip}]:443` for `openssl s_client`; for HTTP-only port-`80` rules, probe
`http://{hostname}{path}` with `--resolve '{hostname}:80:{vip}'` and skip
`openssl`):

```bash
curl -g -sS -D - -o /dev/null --max-time 10 \
  --resolve '{hostname}:443:{vip}' -- 'https://{hostname}{path}'

timeout 10 openssl s_client -connect "{vip}:443" -servername "{hostname}" </dev/null 2>/dev/null | \
  openssl x509 -noout -subject -ext subjectAltName -dates -issuer
```

## 2. Certificate Manager and Managed SSL Certificates

### Certificate Attachment, Precedence, and Scope Rules

1. **Verify Active Attachment on the Serving Target Proxy**: An `ACTIVE`
   Certificate Manager certificate or Certificate Map entry serves traffic
   **only** when attached to the serving `target-https-proxy` (or
   `target-ssl-proxy`):
   - Check `target-https-proxies describe {proxy_name}` for `certificateMap` and
     `sslCertificates` (note `--certificate-manager-certificates` stores
     `//certificatemanager.googleapis.com/...` URLs inside `sslCertificates[]`).
     If the proxy still references an expired or bootstrap entry in
     `sslCertificates` instead of `--certificate-map={map_name}` (or the new
     Certificate Manager certificate), clients receive the old certificate even
     though the Certificate Manager certificate and map entry are `ACTIVE`.
   - Check `certificate-manager maps entries list --map={map_name}` to verify an
     `ACTIVE` entry matches the requested `hostname` (exact match beats wildcard
     `*.example.com`, which beats `matcher: PRIMARY`).
2. **Global, Cross-Region Internal, and Regional Scope Parity**:
   - **Global External Application Load Balancers** (`--global`) require
     `--location=global` Certificate Manager certificates and Certificate Maps.
   - **Cross-Region Internal Application Load Balancers** (`--global`,
     `INTERNAL_MANAGED`) use `--global` target HTTPS proxies and require
     `--location=global` Certificate Manager certificates created with
     **`--scope=all-regions`** (`ALL_REGIONS`) and global DNS authorizations,
     attached directly via `gcloud compute target-https-proxies update {proxy}
     --global --certificate-manager-certificates={cert}` (`certificateMap` is
     unsupported on Cross-Region Internal ALBs). This flag replaces the proxy's
     whole `sslCertificates` list, here and in the regional command below, so
     list every certificate that must keep serving, comma-separated.
   - **Regional External ALBs and Regional Internal ALBs** (`--region={region}`)
     **cannot** attach global Certificate Maps or global certificates; they
     require **regional** Certificate Manager certificates
     (`--location={region}`, attached via `gcloud compute target-https-proxies
     update {proxy} --region={region}` with
     `--certificate-manager-certificates={cert}`) paired with regional DNS
     authorizations (`--location={region}`).
3. **Classic Compute Engine Managed SSL Certificate (`compute ssl-certificates`)
   Limits**:
   - Classic `compute ssl-certificates` (`type: MANAGED`) use load-balancer
     authorization only and support **only** Global External ALB, Classic ALB,
     and External Proxy NLB:
     - **No Wildcard Domains**: `*.example.com` is unsupported on classic
       `compute ssl-certificates` -> migrate to Certificate Manager with DNS
       authorization (`gcloud certificate-manager dns-authorizations create` +
       `certificates create --domains="example.com,*.example.com"
       --dns-authorizations={auth_name}`).
     - **No Regional or Internal ALBs (`INTERNAL_MANAGED`)**: Load-balancer
       authorization requires public internet reachability on port `443` and
       stays stuck in `PROVISIONING` / `FAILED_NOT_VISIBLE` when pointed at
       private RFC 1918 Internal ALB VIPs -> use Certificate Manager with DNS
       authorization (`--location={region}` on Regional Internal ALBs;
       `--location=global --scope=all-regions` on Cross-Region Internal ALBs) or
       self-managed certificates.

### Provisioning Failure Diagnostics (`PROVISIONING` / `FAILED`)

Inspect full certificate provisioning and DNS authorization details:

```bash
gcloud certificate-manager certificates describe {cert_name} --location={location} --project={project_id} \
  --format="yaml(name,scope,managed.state,managed.domains,managed.dnsAuthorizations,managed.provisioningIssue,managed.authorizationAttemptInfo)" --quiet

gcloud certificate-manager dns-authorizations describe {auth_name} --location={location} --project={project_id} \
  --format="yaml(name,domain,type,dnsResourceRecord)" --quiet

gcloud compute ssl-certificates describe {ssl_cert_name} --global --project={project_id} \
  --format="yaml(name,type,managed.status,managed.domains,managed.domainStatus,subjectAlternativeNames,expireTime)" --quiet
```

- **`CNAME_MISMATCH` (`failureReason: CONFIG` on DNS Authorization)**: Compare
  `dnsResourceRecord.name` (`_acme-challenge.{domain}.` for `FIXED_RECORD`; a
  project-specific `_acme-challenge_{suffix}.{domain}` for `PER_PROJECT_RECORD`,
  the only type regional authorizations use) and `dnsResourceRecord.data` from
  `certificate-manager dns-authorizations describe` (or
  `managed.authorizationAttemptInfo[].troubleshooting.cname` from `certificates
  describe`) against public DNS. Validate the record name against
  `^[A-Za-z0-9_][A-Za-z0-9._-]*$` and `{resolver}` (a public recursive resolver
  or the zone's authoritative name server) as an IP literal, then query that
  exact name
  (`dig +time=2 +tries=1 @{resolver} -t CNAME -q {dns_resource_record_name}`).
  Fix the authoritative public `CNAME` record at that exact name to match
  `dnsResourceRecord.data` exactly.
- **`CAA` (`failureReason: CAA` or `FAILED_CAA_CHECKING` /
  `FAILED_CAA_FORBIDDEN`)**:
  Strip any leading `*.` wildcard prefix, validate domain names against
  `^[A-Za-z0-9_][A-Za-z0-9._-]*$` and `{resolver}` as an IP literal, and query
  `CAA` records on the domain and parent zone
  (`dig +time=2 +tries=1 @{resolver} -t CAA -q {domain}` and
  `dig +time=2 +tries=1 @{resolver} -t CAA -q {parent_domain}`).
  `status: NOERROR` with no `CAA` answer at the domain and each parent domain
  means no `CAA` record restricts issuance; `SERVFAIL` or a timeout means the
  `CAA` check itself fails (classic `FAILED_CAA_CHECKING`), so fix that DNS
  error first. When a `CAA` record is returned, check the authorization type:
  - **Per-project DNS authorizations (`type: PER_PROJECT_RECORD`) and all
    regional managed certificates** issue exclusively through Google Trust
    Services (**`pki.goog`**)—a `CAA` record allowing only `letsencrypt.org`
    still fails with `CAA`.
  - **Global `FIXED_RECORD` DNS authorizations and load-balancer
    authorizations**
    can use either **`pki.goog`** or **`letsencrypt.org`**, so `CAA` records
    restricting issuance exclusively to a third-party CA (such as
    `0 issue "other-ca.example"`, or `issuewild` excluding Google CAs on
    wildcard certs) block issuance.
  - Authorize `0 issue "pki.goog"` (and `0 issuewild "pki.goog"` when
    `issuewild` records exist on wildcard domains). For `FIXED_RECORD`,
    load-balancer-authorized, and classic certificates, also authorize
    `letsencrypt.org`: Google recommends allowing both CAs for reliability, and
    `pki.goog` does not issue internationalized domain names. Note that once a
    Certificate Manager certificate enters terminal `managed.state: FAILED`, it
    does **not** retry automatically—create a replacement certificate and switch
    the map entry or proxy after fixing DNS/`CAA`. A classic certificate is
    terminal at `managed.status: PROVISIONING_FAILED_PERMANENTLY`
    (`PROVISIONING_FAILED` still retries; `RENEWAL_FAILED` keeps serving the
    current certificate until it expires): create a replacement and add it to
    the target proxy next to the existing certificates. (A classic managed
    certificate kept alongside an attached certificate map reports
    `FAILED_NOT_VISIBLE` because the map takes precedence.)
- **Load-Balancer Authorization Issues
  (`managed.authorizationAttemptInfo[].troubleshooting.issues`)**: Compare
  `troubleshooting.ips.resolved` (addresses from the domain's public `A` and
  `AAAA` records) with `ips.serving` (addresses where the certificate is
  attached and port `443` is open):
  - `NO_RESOLVED_IPS`: the domain has no `A` or `AAAA` record; add records
    pointing to the load balancer address.
  - `RESOLVED_TO_NOT_SERVING`: a record points to an address where the
    certificate is not attached. Every `A` **and** `AAAA` record must point only
    to the serving addresses (a stray `AAAA` record pointing to an old IP is
    enough to fail).
  - `RESOLVED_TO_SERVING_ON_ALT_PORTS`: DNS is right, but port `443` is not open
    on those addresses (`ips.servingOnAltPorts`); add a port-`443` forwarding
    rule.
  - `CERTIFICATE_NOT_ATTACHED`: the certificate is not attached to a load
    balancer, or its certificate map is on a target proxy that no forwarding
    rule references; fix the attachment, not DNS.

## 3. Cloud CDN Logs, Metrics, Cache Modes, and Bypass Causes

### Cloud Logging (`http_load_balancer`) and BigQuery (`_AllLogs`)

Logging is **always enabled** on Cloud Storage backend buckets and enabled via
`logConfig.enable: true` (`--enable-logging`) on backend services. Note that
Cloud Logging omits boolean fields when `false` (`cacheHit` is absent on cache
misses):

- **Cache Hit**: `httpRequest.cacheHit=true` and
  `jsonPayload.statusDetails=("response_from_cache" OR "byte_range_caching")`.
- **Revalidated Hit**: `httpRequest.cacheHit=true`,
  `httpRequest.cacheValidatedWithOriginServer=true`, and
  `jsonPayload.statusDetails="response_from_cache_validated"`.
- **Cache Miss / Origin Fill**: `httpRequest.cacheLookup=true` (`cacheHit`
  absent), `jsonPayload.statusDetails="response_sent_by_backend"` (with
  `httpRequest.cacheFillBytes` populated when the response was stored in cache).
- **Signed Request Rejections (`403`)**: Edge-rejected signed requests return
  HTTP `403` before reaching the origin (distinct from
  `statusDetails="response_sent_by_backend"` from a backend or Cloud Storage
  origin). Inspect `jsonPayload.statusDetails` and `httpRequest.requestUrl` on a
  sample `403` entry to distinguish key lookup, expiration, URL prefix,
  encoding, or signature validation failures.

```bash
gcloud logging read 'resource.type="http_load_balancer" AND resource.labels.url_map_name="{url_map}"' \
  --project={project_id} --freshness=1h --limit=40 --order=desc \
  --format="table(timestamp,httpRequest.status,httpRequest.cacheLookup,httpRequest.cacheHit,httpRequest.cacheFillBytes,jsonPayload.statusDetails,jsonPayload.cacheId,httpRequest.requestUrl)" --quiet
```

For cache hit ratio or status breakdowns across large traffic volumes, run a
`--dry_run` check and query BigQuery `_AllLogs` when linked (include
`url_map_name`; `backend_service_name` is empty on backend buckets):

```bash
bq query --use_legacy_sql=false --maximum_bytes_billed=10737418240 --format=json --project_id={project_id} '
SELECT
  JSON_VALUE(resource.labels.url_map_name) AS url_map_name,
  JSON_VALUE(resource.labels.backend_service_name) AS backend_name,
  http_request.status AS status,
  IFNULL(http_request.cache_lookup, FALSE) AS cache_lookup,
  IFNULL(http_request.cache_hit, FALSE) AS cache_hit,
  JSON_VALUE(json_payload.statusDetails) AS status_details,
  COUNT(*) AS requests
FROM `{project_id}.{dataset_id}._AllLogs`
WHERE
  resource.type = "http_load_balancer"
  AND timestamp >= TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 1 HOUR)
GROUP BY 1, 2, 3, 4, 5, 6
ORDER BY requests DESC
LIMIT 25
'
```

### Cloud Monitoring Metrics (`https_lb_rule`)

Query `loadbalancing.googleapis.com/https/request_count` or
`loadbalancing.googleapis.com/https/response_bytes_count` (`DELTA`, `INT64` on
`resource.type="https_lb_rule"`, resource label `backend_target_name` for both
backend services and backend buckets, metric label `cache_result` with values
`HIT`, `MISS`, `PARTIAL_HIT`, `DISABLED`, `UNKNOWN`):

```bash
# Include the User-Agent suffix from references/attribution.md when executing directly.
(
  RESP=$(mktemp) || exit 1
  trap 'unset TOKEN; rm -f "$RESP"' EXIT
  fetch_ts() {
    : >"$RESP"
    printf 'header = "Authorization: Bearer %s"\n' "$1" | \
      curl -sS --max-time 30 -K - -o "$RESP" -w '%{http_code}' -G \
        --data-urlencode 'filter=metric.type="loadbalancing.googleapis.com/https/request_count" AND resource.type="https_lb_rule" AND resource.labels.backend_target_name="{backend_target_name}"' \
        --data-urlencode "interval.startTime={start_time}" \
        --data-urlencode "interval.endTime={end_time}" \
        --data-urlencode "aggregation.alignmentPeriod=300s" \
        --data-urlencode "aggregation.perSeriesAligner=ALIGN_SUM" \
        --data-urlencode "aggregation.crossSeriesReducer=REDUCE_SUM" \
        --data-urlencode "aggregation.groupByFields=metric.labels.cache_result" \
        --data-urlencode "aggregation.groupByFields=metric.labels.response_code" \
        -- "https://monitoring.googleapis.com/v3/projects/{project_id}/timeSeries"
  }
  TOKEN=$(gcloud auth print-access-token --quiet || true)
  STATUS=""
  if [ -n "$TOKEN" ]; then
    STATUS=$(fetch_ts "$TOKEN") || true
  fi
  if [ -z "$TOKEN" ] || [ "$STATUS" = "401" ]; then
    TOKEN=$(gcloud auth application-default print-access-token --quiet 2>/dev/null || true)
    if [ -n "$TOKEN" ]; then
      STATUS=$(fetch_ts "$TOKEN") || true
    fi
  fi
  if [ "$STATUS" = "200" ]; then
    cat "$RESP"
  else
    echo "HTTP status: ${STATUS:-none}" >&2
    cat "$RESP" >&2
    exit 1
  fi
)
```

### Cache Modes and Non-Cacheable Origin Header Rules

When requests repeatedly log `statusDetails="response_sent_by_backend"` with no
`cacheHit` or `Age` header, check these four rules in order:

1. **CDN Enablement & URL Map Route Target**: Confirm which backend service or
   backend bucket matched the URL map `hostRules` / `pathMatchers`, and verify
   `enableCDN: true` (`enableCdn: true` on backend buckets). On Global External
   ALBs (`EXTERNAL_MANAGED`), a `cachePolicy` under the matched route's
   `routeAction` or `defaultRouteAction` takes precedence over the backend's
   `cdnPolicy` (`jsonPayload.cachePolicySource: CACHE_POLICY_SOURCE_ROUTE` when
   optional log fields are enabled), so evaluate rules 2–4 against that route
   policy when present.
2. **Cache Mode vs. Content-Type & Freshness Directives**:
   - `USE_ORIGIN_HEADERS`: Requires explicit valid freshness headers
     (`Cache-Control: public, max-age=...` or `s-maxage=...`,
     `CDN-Cache-Control`, or future `Expires`) on **every** response—even static
     assets (`text/css`, `image/*`, `application/javascript`) bypass cache when
     the origin omits caching directives. (`CDN-Cache-Control` overrides
     `Cache-Control` and does **not** fall back to `Cache-Control` if
     malformed.)
   - `CACHE_ALL_STATIC` (default): Automatically caches static MIME types
     (`text/css`, `text/javascript`, `application/javascript`, `font/*`,
     `image/*`, `video/*`, `audio/*`, `application/pdf`) when no header forbids
     caching, **but does not auto-cache `text/html` or `application/json`**
     unless the origin sends explicit freshness headers (`Cache-Control:
     max-age=...` or `s-maxage=...`, or a future `Expires`; `public` is
     optional).
   - `FORCE_CACHE_ALL`: Overrides origin `Cache-Control` (`private`, `no-store`,
     `no-cache`) and `Expires`, **but still obeys non-cacheable `Set-Cookie` and
     unsupported `Vary` headers** (avoid `FORCE_CACHE_ALL` on personalized
     endpoints).
3. **Origin Headers That Block Caching Even in `CACHE_ALL_STATIC` and
   `FORCE_CACHE_ALL`**:
   - **`Set-Cookie` Response Header**: Cloud CDN **never** caches a response
     containing a `Set-Cookie` header. Remove `Set-Cookie` on cacheable public
     routes at the origin, or on Global External ALBs (`EXTERNAL_MANAGED`) via
     URL map response header action
     (`headerAction.responseHeadersToRemove: ["Set-Cookie"]`; `headerAction` is
     not supported on Classic ALBs, `EXTERNAL`).
   - **Unsupported `Vary` Response Header**: Any `Vary` header listing a field
     **outside** Cloud CDN's supported set (`Accept`, `Accept-Encoding`,
     `Access-Control-Request-Headers`, `Access-Control-Request-Method`,
     `Available-Dictionary`, `Origin`, `Sec-Fetch-Dest`, `Sec-Fetch-Mode`,
     `Sec-Fetch-Site`, `X-Goog-Allowed-Resources`, `X-Origin`, or headers
     configured in `cdnPolicy.cacheKeyPolicy.includeHttpHeaders`) prevents
     caching **even under `FORCE_CACHE_ALL`** (for example, `Vary: User-Agent`,
     `Vary: Cookie`, or `Vary: Accept-Language` without a matching cache-key
     header). High-cardinality headers (`User-Agent`, `Cookie`, `Referer`,
     `Authorization`) are disallowed in `includeHttpHeaders`; remove the
     unsupported `Vary` header on static responses (or map low-cardinality
     device/region variants via literal Cloud CDN custom request header
     variables such as `X-Device-Type:{device_request_type}` or
     `X-Client-Region:{client_region}` added to `includeHttpHeaders`, or
     `includeNamedCookies` on backend services). Responses keyed on such headers
     or cookies are cached from the third request per cache location, so initial
     requests after the change still miss.
   - **`Authorization` Request Header**: Blocks caching in `CACHE_ALL_STATIC`
     and `USE_ORIGIN_HEADERS` unless the origin response explicitly includes
     `public`, `must-revalidate`, or `s-maxage`.
4. **Cache Key Fragmentation (`cacheKeyPolicy`)**: Backend services include
   `host`, `protocol`, and the full `queryString` in cache keys by default, so
   per-request query parameters (such as cache-busters or tracking parameters)
   miss cache unless excluded via a `cacheKeyPolicy` query-string exclude list
   or `--no-cache-key-include-query-string`.

## 4. Negative Caching, Private Buckets, Signed URLs, and URL Map Rules

### Stale Cached `404` Errors (`negativeCaching`)

When `cdnPolicy.negativeCaching: true` is enabled, Cloud CDN caches error and
redirect responses: by default `404`, `410`, and `451` for `120s`, `405` and
`501` for `60s`, and `300`, `301`, and `308` for `10m`; an explicit
`negativeCachingPolicy` replaces all defaults, can also list `302`, `307`, and
`421`, and allows at most `1800s` per code. In `CACHE_ALL_STATIC` and
`USE_ORIGIN_HEADERS` modes, an origin error response that carries
`Cache-Control` or `Expires` is cached per those headers instead of the policy
(`FORCE_CACHE_ALL` overrides origin caching headers). Uploading a missing object
to Cloud Storage or fixing the origin still returns `404` from edge cache
(`httpRequest.cacheHit=true`, `statusDetails="response_from_cache"`, `Age`
header increasing) until the entry expires (the TTLs above; a `404` cached
longer than `1800s` comes from origin caching headers, not the negative caching
policy) or is purged via
`gcloud compute url-maps invalidate-cdn-cache {url_map} --path="{path}"
--host="{host}"` (omit any `?` query string or `#` fragment from `--path`). To
change or turn off negative caching on the backend, update the backend service
or backend bucket separately with either `--negative-caching-policy` (mutually
exclusive with `--negative-caching` on `update`) or `--no-negative-caching`.

### Private Cloud Storage Backend Buckets (`403 Forbidden`)

When a backend bucket returns `403`
(`statusDetails="response_sent_by_backend"`), inspect
`gcloud storage buckets describe "gs://{bucket_name}"` and `get-iam-policy`. If
the backend bucket lists `cdnPolicy.signedUrlKeyNames`, first check that the
failing request was signed (for Signed URLs, `Signature=` in
`httpRequest.requestUrl`): Cloud CDN forwards unsigned requests to the bucket,
which rejects them once public access is removed:

- **Public static buckets (`allUsers`)**: Only after explicit user approval and
  confirmation that the bucket holds exclusively public assets (as `allUsers`
  exposes all objects publicly), grant `roles/storage.objectViewer` to
  `allUsers` (ensuring `public_access_prevention` is not `enforced`).
- **Private bucket access (load-balancer-only delivery, no per-caller
  authorization)**: When `allUsers` and direct Cloud Storage API access are
  blocked (for example, by org policy) but objects should be delivered through
  the load balancer, granting `roles/storage.objectViewer` to
  `service-{project_number}@https-lb.iam.gserviceaccount.com` (which exists once
  the project has at least one backend bucket; pair with
  `cacheMode: FORCE_CACHE_ALL` to cache responses) still lets any
  unauthenticated client hitting the load balancer fetch and edge-cache every
  readable object in the bucket. Use this only after the same explicit user
  approval and confirmation that the bucket holds only content intended for
  unauthenticated delivery through that load balancer (or is gated by another
  edge access control).
- **Caller-authorized private buckets (Cloud CDN Signed URLs or Signed
  Cookies)**: Whenever caller authorization is required, do not grant `allUsers`
  or `service-{project_number}@https-lb.iam.gserviceaccount.com`; instead,
  configure Cloud CDN Signed URLs or Signed Cookies by adding signing keys to
  the backend bucket (with Cloud CDN enabled) and granting
  `roles/storage.objectViewer` to
  `service-{project_number}@cloud-cdn-fill.iam.gserviceaccount.com` (which
  exists once a signing key has been added to a backend bucket in the project; a
  domain restricted sharing org policy rejects this binding until the policy
  allows it).

### Cloud CDN Signed URLs (`403` Rejections)

When Signed URL requests fail with HTTP `403` at the edge (distinct from
`statusDetails="response_sent_by_backend"` returned by an origin), inspect a
sample `403` log entry's `jsonPayload.statusDetails` and
`httpRequest.requestUrl`, then check:

- **`KeyName` Mismatch**: Compare the URL's `KeyName=` parameter against
  `cdnPolicy.signedUrlKeyNames` on the serving backend service or backend bucket
  (a missing key name indicates the key was rotated or deleted off that backend,
  or the URL map routed to a different backend).
- **Expiration, Prefix, and Signature Formatting**: Verify `Expires=` is in the
  future, any base64-decoded `URLPrefix` matches the requested URL, and URLs
  were signed without an explicit `:443` / `:80` port using URL-safe base64
  HMAC-SHA1.

### URL Map SPA Deep-Link Rewrites and CORS on `EXTERNAL_MANAGED` ALBs

- **SPA Client-Side Routes Returning `404` on Backend Buckets**: Cloud Storage
  `website_config` (`mainPageSuffix: index.html`, `notFoundPage: 404.html`)
  serves `index.html` on `/` (`200`) and `404.html` with HTTP **`404`** on
  client-side deep links (such as `/app/items/42`). Using
  `pathPrefixRewrite: "/index.html"` on `prefixMatch: "/app/"` appends the
  unmatched suffix (`/index.htmlitems/42`, still `404`). On Global External ALBs
  (`EXTERNAL_MANAGED`), rewrite wildcard SPA subpaths cleanly to `/index.html`
  in the URL map using `routeRules` with
  **`matchRules[].pathTemplateMatch: "/app/{path=**}"`** (replace `app` with the
  SPA path prefix; keep `{path=**}` as literal path-template syntax) and
  **`routeAction.urlRewrite.pathTemplateRewrite: "/index.html"`**.
- **Missing CORS Headers (`Access-Control-Allow-Origin`)**: Inspect both URL map
  `routeAction.corsPolicy` (`allowOrigins`, `allowMethods`, `allowHeaders`,
  `exposeHeaders`, `maxAge`, `disabled: false`) and Cloud Storage `cors_config`.
  On Global External ALBs (`EXTERNAL_MANAGED`), Cloud CDN cache lookup runs
  before `corsPolicy`, so `corsPolicy` handles `OPTIONS` preflights and
  cache-miss responses; for consistent CORS headers on cached `GET` responses,
  configure origin CORS (or Cloud Storage `cors_config`) to emit `Vary: Origin`
  (supported by Cloud CDN) and invalidate pre-CORS cached entries.

## 5. Common Symptoms and Remediations

| Symptom | Key Diagnostic Evidence | Remediation Command Pattern |
| :--- | :--- | :--- |
| **Certificate Stuck in `PROVISIONING` or `FAILED` (`CNAME_MISMATCH` / `CAA`)** | `certificate-manager certificates describe` shows `CNAME_MISMATCH` vs `dns-authorizations describe`, or `failureReason: CAA` (`PER_PROJECT_RECORD` and regional certs require `pki.goog`; external-only `CAA` blocks both `pki.goog` and `letsencrypt.org`). | Update the exact DNS `dnsResourceRecord.name` `CNAME` or `CAA` (`0 issue "pki.goog"`, plus `letsencrypt.org` for `FIXED_RECORD`, LB-authorized, and classic certs); if `managed.state` is `FAILED`, create a new certificate (`gcloud certificate-manager certificates create`) and update the map entry or proxy. |
| **Wildcard or Internal ALB Managed Cert Never Provisions** | Classic `compute ssl-certificates` (`MANAGED`) used for `*.example.com`, or created for a domain pointing at a regional or `INTERNAL_MANAGED` load balancer, which does not support classic Google-managed certificates (`managed.domainStatus`: `FAILED_NOT_VISIBLE`). | Use Certificate Manager with DNS authorization (`--location=global` for Global External ALB; `--location=global --scope=all-regions` for Cross-Region Internal ALB; `--location={region}` for Regional External or Regional Internal ALB). |
| **Active Certificate Not Served by HTTPS Proxy** | Certificate and map entry are `ACTIVE`, but `target-https-proxies describe` still has old `sslCertificates` instead of `certificateMap` (or map entry misses hostname). | Confirm the map entries cover every hostname served by existing `sslCertificates` and include a `PRIMARY` entry for clients that send no SNI or an unmatched hostname (an attached map causes the proxy to ignore all `sslCertificates`, and classic managed certs kept alongside it report `FAILED_NOT_VISIBLE`), then attach it (`gcloud compute target-https-proxies update {proxy_name} --global --certificate-map={map_name}`); keep legacy `sslCertificates` as the rollback path (`--clear-certificate-map`) until serving is confirmed (up to 30 minutes). |
| **`0%` Cache Hit Ratio (`response_sent_by_backend` on Every `GET`)** | `USE_ORIGIN_HEADERS` without origin `Cache-Control`, `CACHE_ALL_STATIC` on `text/html`/`application/json` without `Cache-Control`, or origin returning `Set-Cookie` or disallowed `Vary` (blocks even `FORCE_CACHE_ALL`). | Switch `--cache-mode=CACHE_ALL_STATIC` (or emit `Cache-Control: public, max-age=3600`), and remove `Set-Cookie` and unsupported `Vary` headers (such as `Vary: User-Agent`) on cacheable responses at the origin (or via `EXTERNAL_MANAGED` URL map `headerAction`). |
| **Stale Cached `404` After Uploading Missing Object (`cacheHit: true`)** | `cdnPolicy.negativeCaching: true` cached the earlier `404` response (`statusDetails="response_from_cache"`; a `404` cached longer than `1800s` comes from origin caching headers). | Wait for the negative-cache TTL to expire or purge cached error entries (`gcloud compute url-maps invalidate-cdn-cache {url_map} --host="{host}" --path="{path}"`, omitting `?`/`#`), and if error caching is unwanted, disable it on the backend (`gcloud compute backend-buckets update {backend_bucket} --no-negative-caching` or `backend-services update {backend_service} --global --no-negative-caching`). |
| **Signed URL Fails with Edge `403`** | Edge `403` log entry (`statusDetails` indicates a signed-request rejection rather than `response_sent_by_backend`), with `KeyName` missing from `cdnPolicy.signedUrlKeyNames` or an expired/mismatched `Expires`/`URLPrefix`/signature. | Update the signer to use an active key name, valid future `Expires`, and URL-safe base64 HMAC-SHA1 signature, or re-add the expected key during rotation (`gcloud compute backend-buckets add-signed-url-key` or `backend-services add-signed-url-key`). |
| **SPA Deep Links Return `404` on Backend Bucket** | Cloud Storage `website_config` returns `404` on virtual subpaths (or `pathPrefixRewrite: "/index.html"` produces `/index.html...`). | Configure an `EXTERNAL_MANAGED` URL map `routeRules` entry with `pathTemplateMatch: "/app/{path=**}"` (replace `app` with the SPA path prefix; keep `{path=**}` literal) and `urlRewrite.pathTemplateRewrite: "/index.html"`. |

## 6. Reference Documentation

- [Cloud CDN caching overview (modes, cacheability, Vary)](https://docs.cloud.google.com/cdn/docs/caching.md) & [Custom cache keys](https://docs.cloud.google.com/cdn/docs/using-cache-keys.md)
- [Cloud CDN logs and metrics](https://docs.cloud.google.com/cdn/docs/logging.md)
- [External ALB and Cloud CDN logging reference](https://docs.cloud.google.com/cdn/docs/cdn-logging-monitoring.md)
- [Cloud CDN troubleshooting steps](https://docs.cloud.google.com/cdn/docs/troubleshooting-steps.md)
- [Cloud CDN negative caching](https://docs.cloud.google.com/cdn/docs/using-negative-caching.md)
- [Cloud CDN private bucket access](https://docs.cloud.google.com/cdn/docs/configure-private-bucket-access.md)
- [Cloud CDN Signed URLs](https://docs.cloud.google.com/cdn/docs/using-signed-urls.md) & [Signed cookies](https://docs.cloud.google.com/cdn/docs/using-signed-cookies.md)
- [Certificate Manager troubleshooting](https://docs.cloud.google.com/certificate-manager/docs/troubleshooting.md)
- [Certificate Manager domain authorization types](https://docs.cloud.google.com/certificate-manager/docs/domain-authorization.md)
- [Deploy Google-managed certificates with DNS authorization](https://docs.cloud.google.com/certificate-manager/docs/deploy-google-managed-dns-auth.md)
- [Compute Engine Google-managed SSL certificates](https://docs.cloud.google.com/load-balancing/docs/ssl-certificates/google-managed-certs.md)
- [URL map path templates and rewrites](https://docs.cloud.google.com/load-balancing/docs/url-map-concepts.md) & [Global External ALB traffic management (rewrites, header actions, CORS, cache policy)](https://docs.cloud.google.com/load-balancing/docs/https/setting-up-global-traffic-mgmt.md)
