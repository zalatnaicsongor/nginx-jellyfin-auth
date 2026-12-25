# Caddy gateway for Jellyfin 12.4

**One custom Caddy binary. No other daemon, separate login, or Jellyfin/client patches.** For a household where all Jellyfin users are trusted. A media URL without credentials is denied; a copied URL containing a **live bearer token** still works. This is not DRM or isolation between accounts.

| Request | What happens |
|---|---|
| Login, exact discovery/branding and Quick Connect bootstrap | Pass through. Approving a Quick Connect request still requires a real user. |
| Known, local client file | Serve that file from the verified distribution. No anonymous API or SPA prefix fallback. |
| All other requests, including unknown paths, HLS segments, ranges and WebSocket upgrade | Parse a single unambiguous user credential. Ask Jellyfin's fixed private `GET /Users/Me` **every time**. Only a current non-disabled user passes. Caddy then proxies the request. |
| Browser artwork with no explicit token | Optional opaque, same-origin, read-only artwork cookie; its underlying Jellyfin user token is revalidated. No cookie-only streams, API requests, writes, cross-origin requests or native fallback. |

There is **no positive decision cache**, playlist rewriting, playback/session binding, or per-item policy. Jellyfin retains its own authorization. A closed/revoked session is refused on the next request, not in the middle of an already accepted stream.

## Build the binary

From this directory, with Go **1.26.12** and make:

```sh
go mod verify
make test check build
./bin/caddy list-modules | grep -Fx http.handlers.jellyfin_gate
./bin/caddy version
```

This builds the standard Caddy **v2.11.9** command with one extra Go module. Stock Caddy has a plugin system, but its binary must include the plugin at build time. No runtime extension loader is needed. The Caddyfile directive binds the admission and origin transport to the **same fixed upstream**: the operator cannot accidentally check one origin and proxy to another. Caddy's native `reverse_proxy` handles response streaming, upgrades and connection cleanup; the Go transport wrapper sets trusted headers, suppresses unsafe redirects and never reads the media body. Only the small identity response is decoded.

The build is CGO-free, uses `go.sum`, read-only module mode, trimmed paths, no VCS stamp and no build ID. A pinned multi-arch builder image and a nonroot scratch final image are provided:

```sh
docker build -t jellyfin-gate:caddy-2.11.9 .
```

The example is for the binary and a same-host tunnel. In a container **127.0.0.1 means the container**, not the host. Use a matching private network layout; mount certificates/config/client files read-only, with data/config storage writable by UID 65532, and use a port above 1024. Do not invent a public origin path to make the container work.

## Configure without exposing Jellyfin directly

Copy [Caddyfile.example](Caddyfile.example). Use the existing public name and a valid certificate for the tunnel-to-Caddy hop, a private bind address, and the connector's **exact source IP**. Do not run simultaneously on the production listener during testing. The entire public host should enter this one directive, with no alternate proxy, public handler or unprotected route to Jellyfin. Test with your devices before redirecting the tunnel.

* `public_origin`: exact external scheme and authority, **not** Caddy's internal listen port. The production mode requires HTTPS and an exact IPv4 `trusted_peer` (or /32). Socket peer, Host (and applicable port), TLS and a single valid `CF-Connecting-IP` must match; a client cannot specify its own forwarding chain. Restrict connectivity to the connector with your firewall. Omit trusted_peer **only for direct loopback tests**, using an explicit loopback public origin.
* `jellyfin_gate` upstream must be a fixed private or loopback IPv4:port. Use cleartext only on a trusted isolated link. For HTTPS use `origin_ca /path/to/CA.pem` and an origin certificate with that **IP SAN**; there is no skip-verification mode. Configure Jellyfin to trust only the actual gateway source address, and prevent alternate public access.
* Retain tunnel certificate verification (private CA if needed); preserve the expected Host and TLS server name. Bypass all shared/CDN caching for the whole private hostname. Neither no-store nor a cache bypass alone establishes video service entitlement.
* Mount only immutable, operator-verified release trees. Web = `/web/`; Litefin = `/litefin/`; Moonfin = `/Moonfin/Web/`. Exact local files and their own index redirects only. Hidden entries are not public; symlinks are rejected. Use the repository's [pinned extraction helper](../tests/tools/extract-browser-assets.py) and the [baseline](../NGINX_BASELINE.md#verify) release digests. No credentials or dynamic files in these roots. Reload after replacing releases.
* `cookie_ttl` = hard lifetime in seconds (default 900, max 3600, **0 disables**). Cookie creation requires an explicitly validated same-origin GET/HEAD with successful origin response. Cookie IDs are 192-bit random, Secure, HttpOnly, SameSite=Strict, host-only. A process-local bounded store holds at most 4,096 mappings; no persistence. New sessions are withheld if full. The cookie is never forwarded to Jellyfin.
* `max_body_mib` = 1..1024, default 32. Limits: 128 admitted concurrent requests total, 32 per client; 4-second identity timeout and 512 KiB identity body limit. Data *response* streams have no fixed total-time limit. Invalid credentials give denial; an unavailable or malformed identity service fails closed. Native streaming uses unbuffered delivery, not a second application-level proxy loop.
* Keep per-site access logging, debug request dumps and Caddy's request-bearing error logs off (as in the example). Normal query URLs can contain access tokens and Quick Connect secrets. Audit cloudflared, CDN, client and Jellyfin logs too. To monitor, use aggregate status counters without URLs or credential headers.
* To roll back, restore the previous tunnel origin/private listener. No database or Jellyfin configuration migrations are performed by this project.

```sh
./bin/caddy adapt --config Caddyfile.example --adapter caddyfile --pretty
# After replacing the example paths and installing your private cert and client trees:
./bin/caddy validate --config Caddyfile --adapter caddyfile
```

## Verification and code map

Run the contract against **this binary**, not the NGINX listener. From repository root:

```sh
tests/tools/fetch-caddy-runtime.sh /tmp/jfg-caddy-tools-new
export PATH="/tmp/jfg-caddy-tools-new/go/bin:$PATH"
export JF_DISTRIBUTION=/tmp/jfg-caddy-tools-new/jellyfin
(cd caddy && make test check build)
tests/fixture/run-caddy-acceptance.sh
```

The acceptance runner needs Linux x86-64, Python 3, OpenSSL, ffmpeg and the Jellyfin runtime libraries; see [Caddy CI](../.github/workflows/caddy-test.yml). Fixtures are synthetic silent media, private temporary accounts and loopback TLS. Actual unmodified browser journeys are separate from API/transport checks. Do not extrapolate browser results to untested physical TVs, phones, Live TV or arbitrary plugins. HTTP/2 or HTTP/3 extended WebSockets are not certified by an HTTP/1.1 upgrade test.

Start with [handler.go](handler.go) for the actual decision, [routes.go](routes.go) for the entire exception list and [identity.go](identity.go) for identity interpretation. [credentials.go](credentials.go) canonicalizes user bearer carriers; [sessions.go](sessions.go) holds the narrow artwork state; [assets.go](assets.go) serves the verified client files; [module.go](module.go) provisions the Caddy handler and enforces the connection trust boundary. The original [threat model](../THREAT_MODEL.md) still applies.

Local Caddy-specific results and the exact binary hash: [verification](VERIFICATION.md).
