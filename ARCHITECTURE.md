# Identity-only architecture

This branch implements [ADR 0002](ADR-0002.md), for mutually trusted household accounts. See the archival strict branch and [historical ADR 0001](ADR-0001.md) for the stronger item/source-bound profile. It is not in this branch's execution path.

    Trusted household Jellyfin / Moonfin / Litefin clients
        │  existing HTTPS hostname, ordinary Jellyfin login
    Cloudflare Tunnel (service entitlement; bypass private-host cache)
        │  verified origin TLS, exact trusted cloudflared peer
    NGINX + official njs
        ├── exact local static package files and exact public bootstrap → no user check
        └── all other routes
              ├── parse canonical explicit bearer, or narrow same-origin artwork cookie
              ├── GET private Jellyfin /Users/Me (one fresh bounded check)
              └── valid current user → original API/action/media request through native proxy
                         └── invalid / unavailable → deny, no origin data request

## Boundary

- nginx/routes.js: the *exceptions*, not a media allowlist. GET /System/Info/Public, /Users/Public, /GetUtcTime, /QuickConnect/Enabled, /Branding/Configuration, /Branding/Css, /Branding/Css.css, /Branding/Splashscreen; GET or POST /System/Ping; POST /Users/AuthenticateByName, /QuickConnect/Initiate, /Users/AuthenticateWithQuickConnect; GET /QuickConnect/Connect with exactly one 64-hex secret (optional recognized credential parameter). Authenticated POST /QuickConnect/Authorize is **not public**. No legacy query-password login.
- Canonical raw method/path must match NGINX's interpretation for any public exception or artwork cookie; other API routes are opaque to gateway policy and require a bearer. An authenticated request can carry normal resource selectors/benign repeated query fields. Exact generated local static file locations expose only the verified client distribution and exact fixed UI redirects; unknown paths (including non-static plugin endpoints) reach the authenticated proxy, not a public fallback.
- nginx/request.js: current 32-hex user bearer via supported MediaBrowser Authorization and/or literal case-insensitive query ApiKey; both must agree. Reject duplicate security carriers, ambiguity, invalid/unknown/legacy-only credentials. Equivalent redundant legacy token headers are not forwarded. A recognized nullish prelogin placeholder may be stripped only for a public route. For valid query-only credentials construct a canonical Authorization header with the same checked token; retain legitimate client identification fields and raw upstream API request otherwise.
- nginx/gateway.js orchestrates the decision. nginx/identity.js issues a fixed private /Users/Me GET with canonical token and the same trusted client address/host as the forwarded request. Require HTTP 200, bounded identity-encoded JSON, nonzero user UUID and explicit Policy.IsDisabled=false; fail closed on invalid response, disabled/revoked/expired/non-user token or timeout/outage. No policy lookup beyond this, no item or source state and no playback metadata parsing. Native NGINX handles transport, ranges, HLS, WebSockets and bodies.
- Optional browser artwork bridge: 192-bit random opaque cookie, only after successful explicitly validated same-origin read and success response. Volatile bounded per-instance store, host-only __Host-, Secure/HttpOnly/SameSite=Strict, hard TTL (default 900 s). The cookie never forwards to Jellyfin; a token derived from it is permitted only for exact same-origin GET/HEAD item/user artwork and revalidated every time. Explicit bearer remains authoritative (invalid explicit token cannot use cookie fallback). Logout clears associated gateway cookie; disabled/revoked underlying tokens deny new admissions. No reusable positive auth decisions or playlist rewrite. Tokenless native flows fail closed.
- The gateway accepts every other valid user request as an **identity gate only**. Existing Jellyfin and plugins remain responsible for their own permissions. Do not promise this branch rejects another authenticated household member's media URI or unbound job; strengthening that is [the strict profile](ADR-0001.md)'s job.
- nginx/render.py: generates a separate exact-host candidate with reviewed peer/host/headers, origin certificate verification, no direct bypass, no public cache, safe status/timing log only and suppressed request-line error output. It writes exclusive files in a fresh empty private directory; does not install/reload. See [deployment example](nginx/DEPLOYMENT_EXAMPLE.md).

## Runtime limits

The initial profile uses bounded one-user-response checks (512 KiB, 4s fetch timeout), 128 total and 32 per-client concurrent tracked connections, no positive decision cache, no JavaScript body filters and no media copying. Native request forwarding is unbuffered with configurable body cap (default 32 MiB, 1..1024 MiB via --max-body-mib); no JavaScript reads request bodies. Authentication occurs at request admission, not continuously during an already open stream/WebSocket. Existing TLS/Cloudflare service constraints and separate origin logging/account controls remain mandatory. No production deployment was performed.
