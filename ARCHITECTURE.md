# Architecture — NGINX + njs authentication gateway

**Status:** Selected architecture for isolated implementation and testing. See [ADR 0001](ADR-0001.md). Exact supported route, policy, credential and client matrices must be based on the pinned upstream implementation and confirmed in tests, not the following design alone.

## Trust boundaries and data flow

```text
Unmodified Jellyfin, Moonfin, Litefin clients
        |   HTTPS, ordinary Jellyfin credentials
Authorized Cloudflare public hostname (subject to service terms)
        |   Tunnel (no edge authentication dependency; cache bypass)
      cloudflared
        |   HTTPS, verify origin name / CA
Existing NGINX origin TLS listener (exact hostname; private access)
        |-- public bootstrap and vetted static assets -> normal proxy
        |-- protected request: official njs JS access handler
        |      |-- validate request interpretation and credentials
        |      |-- bounded private subrequests to Jellyfin metadata APIs
        |      |-- distinguish identity, item, source and action authorization
        |      '-- explicit (verified) allow or fail-closed deny
        '-- allowed request -> normal NGINX reverse proxy -> private Jellyfin
                                     (ranges, streams, WebSocket upgrade)
```

Only NGINX forwards media. JavaScript is a control-plane decision, not a media body copier. Avoid request body reads unless necessary for a specifically authorized metadata operation; preserve original body and method for ordinary upstream APIs. A subrequest has a fixed trusted destination, bounded response, explicit required headers and method. The external request cannot select an upstream address or make a private decision location public.

## Gateway contract / stages

| Stage | Required checks / failure behavior |
|---|---|
| Entry | Exact host and expected public prefix (initially one canonical deployment prefix). No alternative externally reachable listener/bypass. Explicit route and method classification. Compare normalized and forwarded meaning, reject ambiguous inputs. |
| Public | Exact reviewed pre-login routes and genuinely static client asset roots only, explicit method scope. Tokenless login metadata is allowed only on these entrypoints. Proxy to pinned server/client asset tree, do not allow arbitrary plugin/API prefix, method fallthrough or hidden media paths. Other paths fail closed. |
| Explicit credentials | Use pinned server format/legacy-mode audit. Check raw header occurrences, complete query interpretation, duplicates, aliases, precedence and credential conflicts. Preserve validated upstream client metadata when required; do not create an alternate authentication parser permissive where server is strict. Equivalent *supported* copies can be retained or normalized consistently; conflicting/malformed credentials reject. Verify user identity using stock authoritative endpoint; reject non-user API-key principal and disabled/revoked session. Never grant simply because a token exists. |
| Cookie media fallback | Conditional, read-only browser media routes, no explicit credential conflict. Verify opaque identifier previously minted from authoritative user session, same-origin browser request context, exact host and path. Validate expiry and underlying identity before policy. Never use cookies for generic API rights, state-changing methods, cross-origin or unsupported native paths. Explicit invalid credentials must not become a cookie success. |
| Upstream authorization | Distinguish whether the operation's pinned upstream code proves the required access checks. For endpoints needing additional checks, use the matching authoritative item/source/action context for that exact identity. Any mismatch, missing evidence, unsupported alias/selection or error denies. Request-level access is distinct from possession of a playback session identifier; HLS child/auxiliary resources must belong to an authorized media source/session. |
| Native streaming | On verified allow only, forward original supported semantics under canonical identity, not client-supplied privileged metadata. Preserve HEAD, 206, Range, Content-Range, streaming/backpressure, seeks, cancellation, WebSocket upgrades and legitimate API request bodies. Prevent cross-origin redirects involving credentials or reuse of an unvalidated URI. Separate metadata timeouts from media streaming timeouts. |
| Failures | Deny malformed/unsupported/ambiguous requests, authentication and policy failures, unavailable or timed-out decision endpoint, invalid JSON, unexpected status, identity/source mismatch, bounded memory/storage exhaustion. An explicit verified allow is the sole successful private-path outcome. Do not turn upstream errors into permissions. |

### Normalization and credential invariants

* Only one authoritative interpretation of method, path, query and principal for validation and proxy forwarding. Do not authorize the normalized path while forwarding different raw semantics. Check canonical and decoded components, malformed escaping, path/query bounds, duplicate fields and unexpected parameter forms where security-relevant. Use exact audited public route matches, not a loose substring or file-extension exception. If uncertain, deny. Reject inappropriate HTTP methods; public asset sources must not fall through to protected controllers.
* `r.rawHeadersIn` exposes raw duplicates; the read-only `r.headersIn` may combine duplicate values. `r.args` has different case/decoding/duplicate semantics from NGINX `$arg_*` variables. Validate full bounded raw input and construct consistent upstream credentials using fixed proxy directives. No unexamined client-supplied internal/forwarded identity headers. Never validate a user token then forward a different token (including cookie and upstream parser precedence).
* Distinguish an upstream authenticated ordinary API from a private route needing explicit resource-specific checks. A successful current-user query is only identity evidence. A resource must be tied to the exact user-authorized operation, selection and bytes; verify whether the actual returned source and requested resource are connected. An unreviewed route cannot be exempted merely because one tested request is harmless.
* All unknown, legacy or unsupported variants remain unapproved. Compatibility limits are surfaced, not silently turned into a permissive fallback.

### Conditional session mechanism

Why conditional: browser players and image requests can be same-origin but lack a per-request token; native clients may not share browser cookie storage. Source audits and the Moonfin bridge experiment establish that parent request credentials cannot simply be presumed inherited. The first implementation should use existing credentials; introduce cookie fallback only for demonstrated browser GET/HEAD access that needs it, and enforce identical item/source policy. If real upstream HLS propagates all relevant credentials, do not rewrite playlists. If a necessary HLS child remains unidentifiable, reject and report the unsupported mode or obtain a documented new design.

Session contract if enabled:

1. Only a **validated explicit Jellyfin user token** on a normal request may mint a gateway session. Do not issue simply on login URL, metadata-only prelogin headers or arbitrary cookies. Validate against upstream, bind to underlying user/session and same server. Do not expose the original token to client-side code or return it as a cookie value.
2. Generate an opaque cryptographically random session ID (at least 128 bits; probe used 192), store minimal session data in a fixed-size volatile shared dictionary with a short explicit TTL and no persistence; use a random ID digest as lookup key if feasible. If the true bearer must be retained for revalidation, hold it only in private bounded volatile memory, never logs or disk. Multiple clients/users must not share identities. Do not silently overwrite an existing conflicting cookie/user context.
3. Cookie has Secure, HttpOnly, SameSite=Strict, host-only scope (`__Host-`, Path=/, no Domain), explicit expiry. Append safely without replacing unrelated upstream cookies. Issue only to the same-origin browser context on the exact HTTPS hostname, not arbitrary cross-origin/CORS callers. SameSite alone does not establish same-origin; check relevant request context including Origin and Fetch Metadata and fail closed for unverified cookie-only contexts. Native compatibility cannot be assumed from a browser session.
4. Require valid underlying identity/authorization on each cookie-only request in the first version, rather than a reusable positive policy cache. Revoke on successful logout; hard expiry must not extend by cache promotion. No authorization of state changes, generic API calls, server-admin operations, unsupported/ambiguous resource paths, or cross-site retrieval via the cookie. When missing/invalid/expired or underlying session changes, deny. Do not use the client's IP or playback identifiers as authentication substitutes.
5. Test actual secure cookie delivery/expiry, browser same-origin requests, duplicate cookies, identity switching, revocation, capacity, CSRF/cross-origin requests, logout and restart. The njs probe verifies isolated issuance/expiry primitives, not these properties. Document actual browser support; unsupported requests are preferable to uncontrolled access.

### Caching and performance

No reusable positive authorization cache in initial policy. That minimizes revocation uncertainty and correctness risks. Distinguish bounded volatile cookie-to-identity state from cached positive resource decisions. If benchmarks show positive caching necessary, specify an explicit maximum admission-revocation bound, absolute TTL, credential-safe identity/server/item/source/operation keys, and invalidation/eviction/recovery rules; subordinate decision expiry must not exceed the parent identity's expiry. Do not count already-open streams as new admissions. Concurrent validator load must stay bounded; don't implement a distributed lock with stale ownership semantics until tested. Any optional cache must have separate negative/security regression tests and never authorize on miss, outage or expiry.

Validation uses small fixed trusted upstream endpoint responses, explicit timeouts, bounded response buffers, strict status/content/body checks. Use short metadata timeouts but don't apply them to streaming transport. Existing NGINX upstream keepalive, transport controls, zero JavaScript media-body processing, and no new media hop remain design goals. Benchmark actual baseline/gateway paths; don't extrapolate fixture latency to server/media performance.

## Deployment boundary

- Keep origin TLS trusted. Cloudflared should explicitly validate expected `originServerName`/CA (`caPool` for private CA); never `noTLSVerify` for convenience. NGINX should accept only intended hostname/listener/network, reject defaults, restrict direct origin access; Jellyfin private listener is not public or exposed through another tunnel route.
- Explicit full-hostname cache bypass in Cloudflare, private/no-store response policy, no proxy media cache or unauthenticated CDN shortcuts, remove previously cached private media. Check Cloudflare video-delivery service entitlement before use; cache bypass does not alter terms. Reference [vendor guidance](https://developers.cloudflare.com/fundamentals/reference/policies-compliances/delivering-videos-with-cloudflare/).
- Use matching official NGINX+njs package; target tested NGINX 1.30.9+njs 1.0.3. `js_access` available since 0.9.9 but production support means an exact ABI-matched tested version, not all older releases. Existing official 1.30.9-trixie image embeds njs 1.0.2; 1.0.3 requires verified matching package/test. No system install in user infrastructure authorized.
- Disable request/token/cookie-bearing access logs (including raw URI, referrer, redirects); use safe counters/status/timing and reviewed bounded identifiers only. [NGINX error logging source](https://github.com/nginx/nginx/blob/21dca23bb2faa1addffc4ba9b8fa0ff0e41f0a25/src/http/ngx_http_request.c#L4080-L4135) appends raw request line and upstream URL to error context. Configure all effective server/listener/default/internal scopes to suppress raw request-associated error logs or redact before persistence, and audit Jellyfin, cloudflared, Cloudflare and observability systems. Logging severity alone isn't adequate. Prevent token leakage in all errors, config and tests. No production credentials are required for testing.
- Installation and rollback are validation steps; no production migration/change, package install, firewall change or service restart without separate authorization.

## Verification matrix and release readiness

| Gate | Required evidence |
|---|---|
| Version + source | Pin server/client artifacts, NGINX+njs package versions and hashes. Endpoint and credential inventory linked to source code. Explicit public entrypoints and static tree justification. |
| Unit and gateway tests | Real NGINX+njs, disposable loopback upstreams. Verify fail-closed path/credential checks, JSON semantics, internal boundaries, bounded failure/expiry, range/head streaming and no secret-bearing logs. Synthetic fixtures only. |
| Real Jellyfin integration | Real pinned server with synthetic silent visual media, differently authorized users, no user's library or credentials. Verify ordinary login, direct/playback/ranges, per-user library and media-source/action permissions, revoked sessions, HLS including every child when supported, disabled/restricted users, outages/restarts, no cross-resource access. |
| Browser runtime | Unmodified Jellyfin Web, same-origin Moonfin Web and Litefin Web sessions, actual decoded direct/HLS video and seek; test login, artwork/sidecars, credential/cookie behavior. Separate browser-native from library-driven HLS tests. No general claims from source inspection. |
| Native | Source evidence by exact backend/platform and release, plus actual device/emulator tests when available. Clearly identify unsupported, source-only, runtime-verified and untested modes. Never claim an anonymous native flow is supported by a same-origin cookie unless verified. |
| Independent security review and benchmarks | Different reviewer from implementation author; verify route/identity/policy/resource binding, credential leakage, failure and stream integrity, test adequacy. Resolve all high/critical findings. Baseline and gateway controlled workloads, state measurements and limitations. |

The implementation is incomplete for deployment while any critical gate or required mode remains unverified. A blanket denial of all playback, HTTP 200 mock response, or passing compiled client test cannot establish success. Record actual results in the corresponding security, compatibility, benchmarks and handover documents.
