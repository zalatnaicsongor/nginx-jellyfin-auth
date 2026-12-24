# Jellyfin authentication gateway

**Version-scoped, fail-closed NGINX + njs policy for a private Jellyfin origin.** Keep ordinary Jellyfin login; no client or core-server source patches, external authentication login, VPN, client certificates, custom Go gateway, or additional decision daemon. Media and byte ranges remain in NGINX's native reverse proxy. JavaScript makes bounded authentication/authorization decisions through private Jellyfin metadata requests.

**Release status:** locally verified **bounded VOD candidate**; not approved for public deployment. This is not authorization to change production and is **not a blanket claim of client compatibility**. Check [COMPATIBILITY.md](COMPATIBILITY.md), [SECURITY.md](SECURITY.md), [BENCHMARKS.md](BENCHMARKS.md) and actual test/review outputs before considering public deployment. The initial local-file profile deliberately rejects insufficiently bound or unreviewed features. If your desired feature is unsupported, the secure fallback is to keep it private, not relax the allowlist.

## What the boundary does

- Retains a real Jellyfin user's existing session, verifies current user and current item/action policy, and restricts forwarded media to the same approved local source. Server-wide API keys are not a substitute for user identity. No positive authorization decision cache in the initial policy. New requests are revalidated when revocation/policy changes; already-open streams may continue until closed.
- Uses an exact public bootstrap and static asset boundary. Explicitly verified credentials and resources are required after login. Unknown routes, ambiguous requests and unavailable validation fail closed. Private metadata, artwork, source selection, downloads and sidecars are distinct permissions, not blanket token checks.
- Optional same-origin opaque browser cookie is scoped to approved GET/HEAD media contexts, never a generic API login or separate authentication page. The default cookie TTL is 900 s, configurable; it still requires a valid user session and current resource policy. No native-player cookie assumption.
- Maintains a bounded, volatile binding to a successfully authenticated original PlaybackInfo response where needed to approve local VOD HLS. Default job TTL 21,600 s, configurable. It is not a new bearer or a first-media-request registration; current user and policy must remain authorized. The implemented HLS profile requires explicit remux and audio-transcode permission, plus video-transcode permission for video; a more restrictive user may therefore not get HLS despite being allowed to direct-play. It does not rewrite HLS playlists or transform media bodies.
- Does **not** prevent replay of a URL containing a currently valid bearer, stop an authorized viewer recording bytes, or enforce third-party/off-origin services. Does not support multiple/alternate sources, Live TV/remote media, arbitrary progressive transcodes, legacy/unbound playback or unreviewed APIs. See [exact scope and evidence](COMPATIBILITY.md).

Architecture and alternatives: [ADR 0001](ADR-0001.md), [ARCHITECTURE.md](ARCHITECTURE.md), [RESEARCH.md](RESEARCH.md), [THREAT_MODEL.md](THREAT_MODEL.md). Six Astra 6.2 Ultra workstreams investigated the source; two fresh Astra 6.2 Ultra reviewers independently assessed the implemented gateway and retested fixes.

## What was actually verified

| Scenario | Result in the isolated, version-pinned environment |
|---|---|
| Stock Jellyfin Web 12.4, Moonfin Web 3.2.0, Litefin Web 2.12.0 | All three **passed** real UI login, advancing direct-play video, HTTP 206 and seek/resume over trusted TLS through the gateway. Stock Web and Moonfin confirmed decoded video; Litefin’s Movi playhead advanced. Stock Web also loaded private artwork using its validated browser session. All three direct journeys passed again on the final implementation candidate. This is Chromium, not iOS or TV hardware. |
| Authorization and direct transport | Real fixture: ordinary login; unauthorized, malformed/conflicting and revoked credentials denied; restricted library and download permission checked; exact bytes, Range and HEAD; browser-cookie boundaries and expiry; denial on unavailable authorization. See [independent results](SECURITY.md). |
| HLS | Actual server-issued local VOD TS and fMP4 master/variant/part/init passed, as did owner-bound job cleanup and issued multicodec-list narrowing. Independent review decoded H.264 frames and exercised seek/reconnect. **Stock Web 12.4 forced FFV1→real fMP4 HLS also passed over trusted TLS**: master and main playlists 200, six HLS parts 200, decoded video and seek/resume. This is not a blanket claim of end-to-end HLS on every application, browser or codec; see [client-specific results](COMPATIBILITY.md). |
| Subtitles | Independent API retrieval of the fixture’s SRT and WebVTT representations returned the expected byte-identical data. Full client-side rendering, fonts and other formats are not certified. |
| Security review | Two fresh reviewers identified high-severity credential-canonicalization, trusted-ingress and playback-report binding findings; fixes were applied and independently retested; see the exact fixes and remaining limitations in [SECURITY.md](SECURITY.md). |
| Performance | Fresh decisions add real cost: on the measured single-client loopback benchmark, median full-file first byte 18.66 → 70.41 ms, median 64 KiB Range first byte 12.51 → 42.77 ms; full-file throughput 340.5 → 178.6 MiB/s. An admitted direct Range made two extra Jellyfin metadata requests. [Results and limitations](BENCHMARKS.md), not a claim about production/WAN performance. |

Known minor limitation: one optional prelogin stock-Web Branding GET with a nullish-token value receives 403 under the strict credential parser; ordinary login, direct playback and the forced HLS journey still passed. No public credential-parser exception was added. Unverified or excluded: actual native/TV/mobile hardware, Moonfin/Litefin full-app HLS playback, Safari native HLS and many codec/sidecar combinations, unbound/nonlocal HLS or arbitrary progressive transcodes, multiple sources/versions, Live TV/tuners, remote or `.strm` content, custom plugin APIs, public administration/setup and full Quick Connect. Keep unsupported/ambiguous flows denied. The gateway protects admission of new requests, not a copied valid bearer URL or an already-admitted response in flight.

## Requirements and reproducible local testing

- Pinned source/fixture target: **Jellyfin 12.4.0** (stable v12.4), NGINX **1.30.9**, official dynamic **njs 1.0.3 with QuickJS** (`js_engine qjs`). Use ABI-matched packages; `nginx -t` must actually load the engine and module. `js_access` was introduced in 0.9.9 but that is not a support claim for older versions. The official 1.30.9-trixie image pins njs 1.0.2; the earlier capability test with 1.0.2 is not a full gateway acceptance run on that image.
- Renderer Python 3 (stdlib). Known immutable local static-only client package trees (optional alternate web apps). Canonical root deployment at one hostname; not an arbitrary base-prefix implementation. Fixed private/loopback IPv4 Jellyfin origin and listener. For HTTPS Jellyfin origin, trusted PEM CA and certificate identity matching the fixed origin address; no verification bypass.
- Test fixture requires x86-64 Debian 13 compatible runtime, bash, curl, dpkg-deb, Python 3, Node.js (JavaScript unit tests), OpenSSL, CA roots, FFmpeg with libx264 and runtime libraries. It creates a new Jellyfin profile and synthetic **silent** visual test videos; not a user's media library. Playwright 1.62.0, Chromium 156.0.8078.79 and NSS `certutil` (`libnss3-tools` on Debian) are the separate browser-test prerequisites. No Docker daemon or production credentials are required. The included CI workflow provisions a disposable Debian container; it has not been triggered on a remote by this project.

Run from this repository's root as an ordinary non-root user on a disposable machine:

```sh
tests/tools/fetch-runtime.sh "$PWD/.test-runtime"  # requires a new directory; verifies hashes
export JF_DISTRIBUTION="$PWD/.test-runtime/jellyfin"
export JF_NGINX_BIN="$PWD/.test-runtime/pkg/usr/sbin/nginx"
export JF_NJS_MODULE="$PWD/.test-runtime/pkg/usr/lib/nginx/modules/ngx_http_js_module.so"
export PYTHONDONTWRITEBYTECODE=1

for test_file in tests/unit/*.mjs; do node "$test_file"; done
python3 research/probes/nginx_access.py "$JF_NGINX_BIN" "$JF_NJS_MODULE"
python3 tests/integration/capture_bounds.py "$JF_NGINX_BIN" "$JF_NJS_MODULE"
python3 tests/integration/trusted_peer.py "$JF_NGINX_BIN" "$JF_NJS_MODULE"
python3 review/verify-capture.py
python3 review/verify-ingress.py
tests/fixture/with-server.sh python3 tests/fixture/verify-origin.py
tests/fixture/with-server.sh tests/fixture/with-gateway.sh python3 tests/integration/check.py
JF_TEST_TLS=1 tests/fixture/with-server.sh tests/fixture/with-gateway.sh python3 tests/integration/check.py
JF_TEST_TLS=1 JF_TEST_COOKIE_TTL=2 tests/fixture/with-server.sh tests/fixture/with-gateway.sh python3 tests/integration/expiry.py
JF_TEST_TLS=1 tests/fixture/with-server.sh tests/fixture/with-gateway.sh python3 tests/integration/hls.py
tests/fixture/with-server.sh python3 tests/integration/outage.py
JF_TEST_TLS=1 tests/fixture/with-server.sh tests/fixture/with-gateway.sh python3 review/verify-identity.py
JF_TEST_TLS=1 JF_FIXTURE_SUBTITLE=1 tests/fixture/with-server.sh tests/fixture/with-gateway.sh python3 review/verify-stream.py
JF_TEST_TLS=1 JF_BENCH_MEDIA=1 tests/fixture/with-server.sh tests/fixture/with-gateway.sh python3 review/verify-transfer.py
JF_BENCH_MEDIA=1 tests/fixture/with-server.sh tests/fixture/with-gateway.sh python3 benchmarks/run.py
```

This runs only local fixture data; it isn't a production health check. See [test guide](tests/README.md) for updated commands and browser prerequisites, [compatibility matrix](COMPATIBILITY.md) for the exact release and engine tested, and [benchmarks](BENCHMARKS.md) for measurement boundaries. Keep `.test-runtime` and all generated client/fixture archives outside version control. Test TLS supplies a disposable CA to the Python client. For actual browser replay, use [the checksummed alternate client asset extraction and browser recipe](tests/README.md#reproduce-the-three-gateway-browser-tests), including `JF_TEST_TLS=1 JF_TEST_BROWSER_TRUST=1` to trust the temporary CA only in the fixture's private browser profile. Never disable verification. For the stock Web forced-HLS profile, repeat the trusted-TLS browser fixture with `JF_FIXTURE_FORCE_TRANSCODE=1` (see [the exact runnable command](research/web.md#actual-gateway-results-trusted-https-unmodified-stock-web)); the standard direct fixture is not a transcoding test. The supplied GitHub Actions workflow runs the pinned CLI/unit, integration and independent review commands, not the manual browser journey; no hosted CI run was triggered. Browser assets and the browser runtime are also not in the repository.

## Render a gateway candidate (no install or reload)

[`nginx/render.py`](nginx/render.py) renders a **standalone reference NGINX configuration** in a **fresh, privately owned empty** runtime directory; repeat rendering requires a new directory, rather than overwriting the old candidate. It does not edit existing NGINX, change a system service, install packages, create a certificate, or set up a firewall. Default browser session TTL is 900 s; default VOD job TTL is 21,600 s. Override deliberately with `--cookie-ttl-seconds`, `--job-ttl-seconds`; `--no-browser-cookies` disables browser fallback, and may make tokenless artwork unavailable. `python3 nginx/render.py --help` displays current supported options. Direct media continues through native NGINX.

The fixture wrappers above are the preferred test entry point. For an already isolated *test* origin at `127.0.0.1:8096`, use a fresh candidate directory, installed matching module (absolute path) and unmodified, verified public **static** client files. Never use a Jellyfin data/config/plugin directory as a static root. Every shipped static file selected by the renderer becomes public; use only the correct reviewed release asset tree with no keys, profiles, credentials or sensitive configuration. Dynamic APIs do not fall through the static mount. Example for the approved deployment design below, with **placeholder** paths/hostname:

```sh
CANDIDATE="$PWD/.test-runtime/candidate"
python3 nginx/render.py \
  --origin http://127.0.0.1:8096 \
  --listen 127.0.0.1:8443 \
  --runtime "$CANDIDATE" \
  --module /usr/lib/nginx/modules/ngx_http_js_module.so \
  --web-root /path/to/verified/jellyfin-web \
  --public-host jellyfin.example.com \
  --trusted-proxy 127.0.0.1/32 \
  --tls-cert /path/to/origin/fullchain.pem \
  --tls-key /path/to/origin/privkey.pem
nginx -p "$CANDIDATE/" -c "$CANDIDATE/nginx.conf" -e stderr -t
```

The generated files are `nginx.conf`, `gateway.js`, `request.js`, `policy.js`, `settings.js`, plus private runtime files during a test. They reference the actual module, absolute paths and selected asset tree. Protect source and runtime files; grant the service's **specific** trusted user access to what it needs. Do not world-enable certificate keys or runtime. The example assumes cloudflared is a trusted process on the same host; for a different controlled IPv4 peer, use its exact address as an IPv4 `/32` (repeat `--trusted-proxy` for separately trusted connectors). The renderer rejects broader CIDRs. In production tunnel mode missing, ambiguous or invalid `CF-Connecting-IP` cannot fall back to a presumed LAN identity. The existing NGINX installation must still be inspected for conflicts, effective defaults, logging, worker permissions and integration before cutover. The generated top-level config cannot be pasted wholesale into an existing `server {}` block. See [the reviewed merge and deployment example](nginx/DEPLOYMENT_EXAMPLE.md) and [cloudflared example](nginx/cloudflared.example.yml). The intended solution is one existing NGINX process with the reviewed configuration and module, not a second streaming proxy; integrating into the actual service is site-specific and not yet authorized.

Optional static web clients for a **verified** release tree: add `--litefin-root /path/to/verified/litefin-web-index-root` (`/litefin/`) and/or `--moonfin-root /path/to/verified/Moonfin/Web` (`/Moonfin/Web/`) to the same renderer invocation. Tree roots must contain each release's `index.html` and package assets. Litefin's [release plugin ZIP](https://github.com/MoazSalem/litefin/releases/download/v2.12.0/Litefin.Client.Plugin_2.12.0.zip) SHA256 `f94f108f534bd361354986e434d763449465e779401e57a0bbf9445c5ce669b4` contains a web application and plugin DLL; select only the shipped `web/` directory (verified archive contains `web/index.html`), not the complete plugin. Same-origin COOP/COEP and WASM MIME requirements matter. Moonfin's [release bundle](https://github.com/Moonfin-Client/Moonfin-Core/releases/download/3.2.0/moonfin-web-v3.2.0.tar.gz) SHA256 `f652b9040986968b5180289c60165c26fe5e4fb8883ce228e428236046b65261` has `index.html` at the archive root and uses `/Moonfin/Web/` base href. Preserve that mount and the release's documented runtime config, using the same API origin. For local HTTPS, use a certificate whose SAN matches the listener name, with trust installed for the test client. The verified `tests/tools/extract-browser-assets.py` helper creates the two static-only roots from the pinned archives. See [browser setup](tests/README.md#reproduce-the-three-gateway-browser-tests). Actual gateway and baseline status for each backend are separated in [COMPATIBILITY.md](COMPATIBILITY.md).

## Existing Cloudflare Tunnel: separate service-entitlement constraint

**Do not assume the existing public Tunnel can carry video under the user's plan.** Cloudflare's [video delivery guidance](https://developers.cloudflare.com/fundamentals/reference/policies-compliances/delivering-videos-with-cloudflare/) says public Tunnel hostnames proxy through Cloudflare and that on Free, Pro or Business plans, video delivery without an appropriate paid service can be redirected or restricted. [Service-specific terms](https://www.cloudflare.com/service-specific-terms-application-services/) also describe restrictions on CDN video delivery. Cache bypass is not an entitlement to video delivery. Verify plan/terms for this workload first. If not permitted, agree a separate supported network path (e.g. direct or private connected VPS edge to NGINX, retaining the hostname where feasible); that involves a significant deployment choice and is not authorized by generating a config.

For an otherwise permitted public hostname and the exact trusted local tunnel peer described above, a **reference** locally managed `cloudflared` ingress (values are placeholders, no production changes):

```yaml
ingress:
  - hostname: jellyfin.example.com
    service: https://127.0.0.1:8443
    originRequest:
      originServerName: jellyfin.example.com
      httpHostHeader: jellyfin.example.com
      noTLSVerify: false
      # caPool: /path/to/trusted/origin-ca.pem # required for a private CA
  - service: http_status:404
```

The origin certificate must cover `jellyfin.example.com`; use the actual CA trust path when needed. `cloudflared` must verify that TLS identity, not merely connect to HTTPS. Do not share production certificates/keys or tunnel credentials. Reference: [Cloudflare origin parameters](https://developers.cloudflare.com/tunnel/reference/origin-parameters/). In Jellyfin's **Known Proxies**, trust only the actual NGINX address used for upstream requests; ensure the validation and media path use the same validated client address. Restrict direct Jellyfin and gateway origin listeners so only the intended private ingress and authorized administration/test environment can reach them. Do not trust caller-supplied forwarding headers from arbitrary peers; isolate the trusted peer from untrusted local applications, and review other ingress/alternate hostnames/port mappings. Reject unmatched hosts. Never expose a separate unguarded Jellyfin listener as fallback.

Use a hostname-wide [Cloudflare Bypass cache rule](https://developers.cloudflare.com/cache/how-to/cache-rules/settings/) in addition to the gateway's `Cache-Control: private, no-store`; verify no overlapping cache rule, Worker or other intermediary can serve protected cached data. Remove any previously shared cached private objects before exposing the gateway. Native Range and 206 should remain unchanged ([Cloudflare range behavior](https://developers.cloudflare.com/cache/reference/range-requests/)); test through the permitted tunnel ingress before declaring success. No cache hit may bypass the gateway. Sanitize logging across all scopes and upstream components: URL queries, cookies, headers, raw error context, paths containing capabilities, referer, traces and diagnostics. The generated safe access log records status, response bytes and time; request-bearing NGINX error output is suppressed, not retained as a hidden debug feed. Jellyfin, cloudflared, Cloudflare and client consoles require their own separate audit.

## Deployment, upgrade, and rollback checklist

**Do not perform these on the user's actual system until explicit authorization and local acceptance/security review have succeeded.** This is an operator guide, not a completed deployment.

1. Keep the existing origin private. Record installed NGINX+njs and Jellyfin versions, relevant effective configs, service ownership, certificates' SAN/chain, Known Proxies, actual tunnel peer and alternate exposed routes without exporting any secrets. Confirm Cloudflare entitlement. Restrict fallback listeners and remove shared-media caches. Keep production credentials and private keys out of Git and test fixtures.
2. Reproduce isolated suite, including positive and negative outcomes, HLS binding and current authorization, and actual required client/browser/device playback. Review current [security findings](SECURITY.md), [test matrix](COMPATIBILITY.md) and exact supported subset before going public. Archive the precise tested base and configuration, executable and asset hashes, not credential-bearing logs.
3. Prepare candidate NGINX configuration on a disposable/staging-only listener; use an official ABI-matched module. Run `nginx -t` with the exact eventual candidate prefix/config, check expected effective scopes, permissions and safe logs. Confirm package install/reload policy before proceeding. A reference configuration test alone is not evidence that an existing custom site is safe. Evaluate memory, disk temp handling, timeouts, worker limits and behavior after reload/expiry. No blind global replacement.
4. After authorization, integrate the reviewed candidate with the existing service and trusted listener configuration. Preserve a privately stored prior **known safe** configuration and explicit rollback instructions before the change. Use service-native configuration test (typically `nginx -t`) and then the operator's usual graceful reload (e.g. system service `reload`); do not change unrelated sites or restart Jellyfin. Confirm the effective service config and version, and repeat post-change tests using designated fixtures and a permitted ingress. Verify TLS identity, no direct-origin bypass, safe Range/seek, logout/revocation, positive authenticated playback and denial of anonymous/other-library access. Failures must not be hidden by widening a route or enabling legacy credentials.
5. Rollback: if candidate fails validation, abandon it without touching the service. On runtime failure, revert through the same configuration-test/graceful-reload workflow **only** to a previously safe authentication gate. If reverting to the old unguarded proxy would re-expose media, disable public access and retain private administration while fixing the issue; never silently restore insecure public access. Clear obsolete volatile playback/session state and do not leave old listener routes accessible. Retest both positive and negative behavior. An upgrade of Jellyfin, njs, NGINX or client static packages requires rerunning the pinned-contract and regression matrix before enabling refreshed public access.

## Repository and artifacts

- `nginx/`: renderer, strict request interpretation, policy, NGINX JS controller.
- `tests/`: non-production isolated fixture, unit checks, adversarial/integration tests and unmodified browser clients' test runners.
- `benchmarks/`: controlled test workloads, never existing user media.
- `research/`: pinned source details, reference transport probes, client findings.
- [RESEARCH.md](RESEARCH.md), [ADR-0001.md](ADR-0001.md), [ARCHITECTURE.md](ARCHITECTURE.md), [THREAT_MODEL.md](THREAT_MODEL.md), [SECURITY.md](SECURITY.md), [COMPATIBILITY.md](COMPATIBILITY.md), [BENCHMARKS.md](BENCHMARKS.md): evidence, decision, limits, review and results.

For disclosure of a suspected issue, avoid sharing raw tokens, media URLs, logs or credentials. Verify only against the isolated fixture. No push, hosted CI trigger or change to the user's infrastructure is implied by this repository.
