# Reverse-proxy maintainability, after the identity-only simplification

Native Astra 6.2 Ultra source review, 2026-12-25 UTC. Baseline: identity-only main
[`98ebbee5`](https://github.com/zalatnaicsongor/nginx-jellyfin-auth/tree/98ebbee5bdb5e050c463f97864463f38491b7aa8).
This is a new comparison of **the lightweight household trust model** in
[ADR 0002](../ADR-0002.md), not the archived strict branch. No candidate migration
was implemented or benchmarked against Jellyfin; no production changes.

## Recommendation

Keep the existing NGINX + official njs (QuickJS) solution. Make readable,
formatted source and a deterministic single-JavaScript-file deployment
artifact, with an ordinary NGINX include for the instance-specific wiring.
There is no reason to replace the entire reverse proxy just to make this
gateway easier to reason about. Minification is a distribution choice, not
a way to simplify review; maintain the readable source and verify the
generated artifact with the same tests.

If starting from scratch and explicitly choosing a **typed Go middleware
implementation**, I would choose Caddy rather than Traefik. Caddyfile plus a
small native HTTP handler can be a pleasant maintenance model and easily
unit tested with Go's HTTP test facilities. But a custom binary/build
pipeline, operational migration and fresh parity validation are extra
costs. Traefik's local interpreted plugin approach adds runtime limitations
without eliminating the substantive policy.

What tips the recommendation is how small the reviewed identity-only
code already is: prior to formatting there were 164 physical lines in
`gateway.js`, 128 in `request.js`, 32 in `routes.js` (324 total), plus a
285-line renderer. No item authorization table, transcode job ownership,
media rewriting or media body processing remains. It performs one fresh
`/Users/Me` verification per protected admission. Counting the generated
static locations as hand-written complexity would miss their purpose.
The remaining difficult code expresses real security requirements;
changing proxy syntax does not remove them.

## Which requirements survive a change of proxy?

| Responsibility | Plain reverse-proxy configuration or native forward-auth alone? |
| --- | --- |
| Deny requests when Jellyfin's current-user endpoint rejects the token | Often possible, status-only (see NGINX probe below). |
| Pass the same checked identity to the API even with mixed credential carriers | Requires canonical interpretation; do not rely on arbitrary precedence, header copying or string matching. |
| Reject duplicates/conflicts and unsupported legacy carriers | Requires parsing the actual raw header and query, before normalizing them away. |
| Verify bounded, successful, enabled-user JSON from a fixed endpoint | Custom logic, even though the pinned origin often makes status adequate for a simpler policy. |
| Exact method/path/query bootstrap, nullish placeholder stripping | Explicit audited policy plus canonical parsing, not a public prefix. |
| Optional secure opaque browser cookie, artwork-only, same-origin, fresh identity verification | Custom bounded state and response handling; an upstream response cookie copier does not implement this. |
| Ordinary media streaming, HTTP Range/HEAD, WebSockets | Native proxy facilities; preserve them rather than proxying media bodies through the policy. |
| Correct trusted peer/client IP, TLS verification, cache bypass, safe logs | Native configuration plus exact trust-boundary checks; migration does not remove these. |

The current identity gate does not supply independent item, source or
job authorization and does not prevent replay of a still-valid bearer.
Those limitations are intentional under the household threat model.
The strict alternative remains separately archived.

## Plain NGINX

Stock `auth_request` really can use Jellyfin's current-user endpoint.
The [real NGINX/Jellyfin probe](../research/probes/identity_auth_request.py)
confirmed header-only and query-only valid user tokens and denial of a
missing token. It also admitted conflicting valid principals according to
Jellyfin's own precedence. That is not itself proof of a server exploit,
but it is contrary to this gateway's deliberately stricter carrier
contract. Plain delegation lacked the artwork-cookie path as well.

The pinned Jellyfin 12.4.0 implementation (`83d0d0e7f76e23e2e085c8ff67d28b772d35967d`)
is the authority here:
[AuthorizationContext.cs 73–112](https://github.com/jellyfin/jellyfin/blob/83d0d0e7f76e23e2e085c8ff67d28b772d35967d/Jellyfin.Server.Implementations/Security/AuthorizationContext.cs#L73-L112)
resolves MediaBrowser authorization, conditional legacy header and then
query ApiKey.
[UserController.cs 575–599](https://github.com/jellyfin/jellyfin/blob/83d0d0e7f76e23e2e085c8ff67d28b772d35967d/Jellyfin.Api/Controllers/UserController.cs#L575-L599)
resolves a current user; a server API key does not represent that user.
The existing gateway deliberately applies a stronger bounded JSON check,
including a valid user ID and explicitly false disabled flag.

If the owner explicitly drops canonical carrier requirements and the
browser artwork fallback and accepts the status-only semantics of this
pinned endpoint, a basic pure-config gate is a distinct possible
architecture. Do not silently substitute that for the current guarantees.
Official [auth_request documentation](https://nginx.org/en/docs/http/ngx_http_auth_request_module.html)
and [njs HTTP API](https://nginx.org/en/docs/njs/reference.html#http)
describe the mechanisms. ABI-matched tested version remains NGINX 1.30.9
and njs 1.0.3 built with QuickJS.

## Caddy

Source audited: Caddy v2.11.9, commit
`0d98caea58f794f88e709b1bef2880996a471bca`.

### Built-in forward_auth

The [Caddyfile directive](https://caddyserver.com/docs/caddyfile/directives/forward_auth)
is an adapter to the reverse-proxy handler in the native JSON
configuration, not a Jellyfin-specific authorizer. It clones the request,
uses a GET decision probe without consuming the original body, rewrites
the path and on success continues:
[adapter lines 84–104](https://github.com/caddyserver/caddy/blob/0d98caea58f794f88e709b1bef2880996a471bca/modules/caddyhttp/reverseproxy/forwardauth/caddyfile.go#L84-L104),
[178–198](https://github.com/caddyserver/caddy/blob/0d98caea58f794f88e709b1bef2880996a471bca/modules/caddyhttp/reverseproxy/forwardauth/caddyfile.go#L178-L198).
With a path-only rewrite, the original query is retained:
[rewrite.go 264–276](https://github.com/caddyserver/caddy/blob/0d98caea58f794f88e709b1bef2880996a471bca/modules/caddyhttp/rewrite/rewrite.go#L264-L276).
This is promising for a basic direct `/Users/Me` probe that receives
both header and query credentials. But a 2xx continuation alone does
not enforce the current policy of canonical uniqueness, bounded JSON
validation and opaque artwork-cookie state. A short Caddyfile may merely
move those responsibilities into an unseen service.

### Native Go handler

The [native middleware interface](https://github.com/caddyserver/caddy/blob/0d98caea58f794f88e709b1bef2880996a471bca/modules/caddyhttp/caddyhttp.go#L81-L92)
supports `ServeHTTP(w, r, next)`. A purpose-built module could validate
explicit credentials and fetch the fixed Jellyfin endpoint, then pass
the canonical request to the built-in reverse proxy. Go types and normal
HTTP unit tests would help if that is the preferred development style.
It still needs exact bootstrap parsing, duplicate-key-aware JSON (default
unmarshal is not sufficient for identical duplicate semantics),
bounded state shared safely across requests and secure cookie
issuance only on the appropriate successful response. A response
wrapper must preserve streaming/flush/upgrade behavior, not buffer
media. Caddy would then do actual proxy I/O.

Per [official extension guide](https://caddyserver.com/docs/extending-caddy),
and [build guide](https://caddyserver.com/docs/build), an in-process native
custom module means a custom build, typically via xcaddy, pinned Go
dependencies, binary packaging and a patch/upgrade process. This can
be worthwhile for a greenfield Go service; not obviously simpler for
this existing deployment.

## Traefik

Source audited: Traefik v3.8.3, commit
`c2f95b0c01003af5c1807f2fe7d1ab75948b8de0`.

### Built-in ForwardAuth

The [ForwardAuth middleware](https://doc.traefik.io/traefik/reference/routing-configuration/http/middlewares/forwardauth/)
creates a separate auth request at its configured fixed address:
[forward.go 177–194](https://github.com/traefik/traefik/blob/c2f95b0c01003af5c1807f2fe7d1ab75948b8de0/pkg/middlewares/auth/forward.go#L177-L194).
It sends original request URI as forwarded metadata
([494–496](https://github.com/traefik/traefik/blob/c2f95b0c01003af5c1807f2fe7d1ab75948b8de0/pkg/middlewares/auth/forward.go#L494-L496)).
Consequently a static decision address of `/Users/Me` does not
automatically carry the original query-only Jellyfin user token as
a query parameter to that endpoint. A translating layer is needed,
even before implementing the full carrier policy. Response status
and selected returned headers/cookies determine admission and transfer
([303–374](https://github.com/traefik/traefik/blob/c2f95b0c01003af5c1807f2fe7d1ab75948b8de0/pkg/middlewares/auth/forward.go#L303-L374));
`addAuthCookiesToResponse` copies cookies issued by the auth service,
but Jellyfin's current-user endpoint does not issue this gateway's
opaque artwork cookie.

### Plugin

A [middleware extension](https://doc.traefik.io/traefik/extend/extend-traefik/)
can operate in-process; a local Go/Yaegi plugin avoids building
an entirely custom proxy binary but is not the same as a normal
compiled Go runtime. Static plugin loading/restart, interpreter
compatibility, pinned dependencies and explicit failure behavior still
matter. Check [v3.8 experimental plugin settings](https://doc.traefik.io/traefik/v3.8/reference/install-configuration/experimental/plugins/),
including `abortOnPluginFailure`. Do not assume a failed plugin always
opens a route or always fails closed; verify actual startup and router
behavior. WASM is a further guest/runtime integration surface rather
than an obvious simplification of scoped auth logic. For this single
installed Jellyfin service Caddy's compiled typed handler is the
clearer alternative if Go is a hard requirement.

## Empirical evidence and limits

Earlier [transport-only probes](../research/alternatives.md#transport-feasibility--executed)
for these Caddy/Traefik releases confirmed auth denial without reaching
the synthetic data origin, successful Range and HEAD handling, and
original method/URI metadata transfer. They are **not** tests of
Jellyfin authentication or the present gate's policy parity.

The present [measured identity-only benchmark](../BENCHMARKS.md) on
the disposable real Jellyfin fixture had single-connection median
full-file time to first byte 11.34 ms plain, 51.65 ms strict,
25.29 ms identity-only. Four-concurrent full-file aggregate throughput
was 814.1, 441.5 and 780.4 MiB/s respectively. These are brief loopback
measurements, not production throughput or evidence Caddy or Traefik
would be faster. The sampled sum RSS of NGINX processes for identity-only
was higher (~80.36 MiB), with many exact static asset locations a
plausible explanation but not established causality or private/PSS
memory measurement. A future optimization could separately evaluate
a local immutable-file-only handler which cannot fall back to
anonymous upstream API paths. Preserve exact public-file eligibility,
path normalization and ingress checks.

## Practical next step

Keep pure credential/path/route logic clearly separate from the
NGINX adapter in reviewed source, optionally typed source if desired.
Generate a deterministic readable single JS module for deployment;
make minification optional and test exactly what is shipped. Keep
instance-specific NGINX config, TLS, static-file manifest and constants
alongside it. The generated artifact may be concise without making
the source unreviewable. Do not discard current route/JSON checks
for prettier configuration. Verify the browser and API matrix on
the exact runtime before deployment, and keep the strict branch.

Regardless of chosen proxy, Cloudflare [official video delivery guidance](https://developers.cloudflare.com/fundamentals/reference/policies-compliances/delivering-videos-with-cloudflare/)
applies to public Tunnel hostnames: cache bypass is not service
entitlement. Retain private ingress, exact host/trusted peer checks,
consistent forwarded client IP for metadata and media, verified TLS,
no shared cache and safe logs. Those requirements do not vanish
when switching configuration language.
