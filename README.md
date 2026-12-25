# Jellyfin authentication gateway — identity-only

**Recommended only when every Jellyfin account is trusted**, as in a small household. Require a valid current Jellyfin user session on every non-public request, including direct media URLs that otherwise might work anonymously.

This branch keeps existing NGINX plus its official njs module. No custom Go proxy, no additional daemon, no blocking auth portal, no client/server patches, no per-item policy reimplementation or playlist rewrite. Existing Jellyfin logins remain ordinary. This is the lightweight main profile. The original stronger **strict profile is archived in the strict branch**; use it if authenticated users are not all mutually trusted.

## What this does

- A valid Jellyfin MediaBrowser Authorization token or query ApiKey must be verified via the real server's /Users/Me, *not* merely present. Conflicting carriers, wrong/expired/revoked/disabled credentials and non-user server API keys are denied. Exactly one fresh identity probe per protected request; no positive auth cache.
- Public exceptions are exact published Web/Moonfin/Litefin static package files and the few documented discovery/branding/password/QuickConnect login operations. Approval of a QuickConnect request still needs an authenticated existing user. All other API/media/plugin requests require validation; there is no version-fragile media route inventory.
- Optional same-origin browser convenience: a short-lived HttpOnly/Secure opaque session cookie can identify a current user for tokenless item/user **artwork reads only**. Native anonymous artwork, generic APIs, media requests and state-changing operations cannot use that fallback. Unmodified native media requests must already carry a valid session credential.
- Only NGINX streams media; its normal range, HEAD, transcode/HLS, seeking and WebSocket transport remains. The gateway does not inspect PlaybackInfo, bind transcoding jobs or process body bytes.
- **Scope:** an authenticated household member is trusted, so no additional resource/library/source/job authorization is enforced here. Jellyfin's own access controls apply to requests it protects. A copied URL containing a currently valid bearer is itself an authenticated credential and remains replayable. This is anonymous-denial, not DRM or isolation between users. See [THREAT_MODEL.md](THREAT_MODEL.md).

## Why not just auth_request?

The [real NGINX/Jellyfin probe](research/probes/identity_auth_request.py) confirmed plain status-based proxy validation works for the basic user-token gate. It also accepted conflicting valid header/query principals under origin precedence and left ordinary credentialless browser artwork without an authentication mechanism. Official njs supplies the few needed canonical parsing, current-user JSON checks and optional opaque-cookie operations. No migration needed. See [ADR 0002](ADR-0002.md).

## Read, build and deploy

Start at [the access hook](nginx/gateway.js). It checks the ingress, allows the few public
routes, obtains a current Jellyfin identity and passes the original request to NGINX.
[Request parsing](nginx/request.js), [public route rules](nginx/routes.js),
[identity validation](nginx/identity.js) and [browser artwork sessions](nginx/session.js)
are separate. The [NGINX template](nginx/templates/nginx.conf) shows the actual proxy and
header directives without Python string escaping.

**To deploy:** download the `nginx-jellyfin-auth` artifact from a successful
[Actions run](https://github.com/zalatnaicsongor/nginx-jellyfin-auth/actions/workflows/test.yml).
Unpack the Actions download, verify the enclosed `SHA256SUMS`, then extract
`nginx-jellyfin-auth.zip` and run the renderer below **on the NGINX host**. The ZIP
contains the prebuilt gateway, plain NGINX template and Python renderer, not a
site-specific config, keys or client assets. Only Python 3.9+ is needed for rendering;
neither Node nor Python is involved in serving requests.

**To build or edit:** from the repository root with Node 20.19+ and Python 3.9+:

```sh
npm ci
npm run build
# nginx/generated/gateway.min.js  — bundled QuickJS ES module (build output)
# dist/nginx-jellyfin-auth.zip    — portable deployment package
```

The build pins esbuild and Prettier in the lockfile. Only native `crypto` and the
locally rendered `./settings.js` stay external; the rest is bundled. No source map,
property-name mangling or production npm dependencies. Minification keeps the deploy
artifact small, not the source obscure; it does not replace credential checks or speed
up the upstream identity call. Site configuration stays readable for inspection and
`nginx -t`. CI builds the ZIP twice, compares its checksum, and tests the bundled
module with real NGINX before uploading it.

For source changes, install Ruff 0.14.13 in a development environment
(`python3 -m venv .venv && . .venv/bin/activate && pip install ruff==0.14.13`).
Then use `npm run format` or `npm run format:check` for JavaScript and Python.

For the trade-off versus rewriting this as Caddy or Traefik middleware, see the
[proxy comparison](review/proxy-maintainability.md).

## Candidate configuration

Exact tested packages: Jellyfin 12.4.0, NGINX 1.30.9 + ABI-matched njs 1.0.3 built with QuickJS. The js_access directive requires njs 0.9.9+, but use the current compatible tested patched version (official image variants may differ). Native njs engine alone does not implement all JavaScript syntax used here.

For a **disposable** local listener with verified client assets:

    python3 nginx/render.py \
      --origin http://127.0.0.1:8096 \
      --listen 127.0.0.1:8443 \
      --module /usr/lib/nginx/modules/ngx_http_js_module.so \
      --runtime /absolute/path/to/new-private-candidate-dir \
      --web-root /absolute/path/to/verified/jellyfin-web
    nginx -p /absolute/path/to/new-private-candidate-dir \
      -c /absolute/path/to/new-private-candidate-dir/nginx.conf -e stderr -t

In production, keep existing TLS and tunnel. Supply verified same-origin client trees if desired via --moonfin-root and --litefin-root; host listener origin TLS via --tls-cert, --tls-key, --public-host and exact cloudflared peer IPv4 /32 via --trusted-proxy. Private HTTPS Jellyfin upstream requires --origin-ca. --no-browser-cookies disables artwork fallback; --cookie-ttl-seconds controls hard lifetime; --max-body-mib sets the ordinary native API upload cap (default 32 MiB). Renderer refuses overwrite/nonprivate runtime directories.

Read [nginx/DEPLOYMENT_EXAMPLE.md](nginx/DEPLOYMENT_EXAMPLE.md) and [cloudflared.example.yml](nginx/cloudflared.example.yml), including certificate verification, same trusted client IP for metadata/data, origin reachability, private-host CDN cache bypass and safe config rollback. Verify Cloudflare's public-tunnel video delivery entitlement separately: bypassing cache is **not** a substitute for service eligibility. Existing production was not accessed or changed.

## Verify

Optional same-origin browser packages from pinned releases:

- [Moonfin 3.2.0 web bundle](https://github.com/Moonfin-Client/Moonfin-Core/releases/download/3.2.0/moonfin-web-v3.2.0.tar.gz), SHA-256 f652b9040986968b5180289c60165c26fe5e4fb8883ce228e428236046b65261.
- [Litefin 2.12.0 web-host plugin archive](https://github.com/MoazSalem/litefin/releases/download/v2.12.0/Litefin.Client.Plugin_2.12.0.zip), SHA-256 f94f108f534bd361354986e434d763449465e779401e57a0bbf9445c5ce669b4.

Use the pinned extraction helper described in tests/README.md; no plugin API is public merely because a static client uses its name.


Use disposable synthetic silent-media fixture and both positive/negative requests with the actual programs.
See [tests/README.md](tests/README.md), [compatibility evidence](COMPATIBILITY.md) and [security boundaries](SECURITY.md). In particular, test ordinary user credentials, invalid/missing/other credential types, ordinary login, QuickConnect, tokenless cookie-only artwork, revoked/disabled user, unknown protected paths and streaming. Run the exact client modes you use before enabling the gateway; source review or a successful syntax check alone cannot certify native playback.

Architecture: [ARCHITECTURE.md](ARCHITECTURE.md) · [ADR 0002](ADR-0002.md) · [upstream primary-source work](RESEARCH.md).
