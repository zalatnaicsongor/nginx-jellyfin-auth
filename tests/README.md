# Disposable test environment

Build before running the gateway suites: `npm ci && npm run build` from the repository
root. Every fixture uses the same minified module installed by the production renderer.
With the pinned NGINX and njs paths exported below, `python3 tests/integration/verify_package.py`
also extracts the deployment ZIP into a fresh directory and runs the identity suite from
that package alone. It does not need the JavaScript sources or Node on the deployment host.

No production instance, real media, credentials, Docker daemon or existing user profile is used. On an **x86-64 Debian 13** disposable machine, install Python 3, ffmpeg with libx264, OpenSSL, curl, dpkg-deb, CA certificates and the runtime dependencies for NGINX/njs/Jellyfin. The CI file shows one such ephemeral environment. Start as a **non-root user**. Run from repository root:

```sh
tests/tools/fetch-runtime.sh "$PWD/.test-runtime"  # requires a NEW directory; verifies upstream artifact SHA256
export JF_DISTRIBUTION="$PWD/.test-runtime/jellyfin"
export JF_NGINX_BIN="$PWD/.test-runtime/pkg/usr/sbin/nginx"
export JF_NJS_MODULE="$PWD/.test-runtime/pkg/usr/lib/nginx/modules/ngx_http_js_module.so"
export PYTHONDONTWRITEBYTECODE=1
# Optional: use a private scratch filesystem with sufficient free disk space.
# Jellyfin may refuse initialization on a nearly-full /tmp.
# export TMPDIR=/path/to/private/scratch  # existing, writable, >2 GiB free
python3 research/probes/nginx_access.py "$JF_NGINX_BIN" "$JF_NJS_MODULE"
python3 tests/integration/identity_passthrough.py
python3 tests/integration/trusted_peer.py "$JF_NGINX_BIN" "$JF_NJS_MODULE"
python3 review/verify-ingress.py
tests/fixture/with-server.sh python3 tests/fixture/verify-origin.py
tests/fixture/with-server.sh tests/fixture/with-gateway.sh python3 tests/integration/check.py
JF_TEST_TLS=1 tests/fixture/with-server.sh tests/fixture/with-gateway.sh python3 tests/integration/check.py
JF_TEST_TLS=1 tests/fixture/with-server.sh tests/fixture/with-gateway.sh python3 tests/integration/quickconnect.py
JF_TEST_TLS=1 tests/fixture/with-server.sh tests/fixture/with-gateway.sh python3 tests/integration/websocket.py
JF_TEST_TLS=1 JF_TEST_COOKIE_TTL=2 tests/fixture/with-server.sh tests/fixture/with-gateway.sh python3 tests/integration/expiry.py
tests/fixture/with-server.sh python3 tests/integration/outage.py
JF_TEST_TLS=1 tests/fixture/with-server.sh tests/fixture/with-gateway.sh python3 tests/integration/hls.py
JF_TEST_TLS=1 tests/fixture/with-server.sh tests/fixture/with-gateway.sh python3 review/verify-identity.py
JF_TEST_TLS=1 JF_FIXTURE_SUBTITLE=1 tests/fixture/with-server.sh tests/fixture/with-gateway.sh python3 review/verify-stream.py
JF_TEST_TLS=1 JF_BENCH_MEDIA=1 tests/fixture/with-server.sh tests/fixture/with-gateway.sh python3 review/verify-transfer.py
JF_BENCH_MEDIA=1 tests/fixture/with-server.sh tests/fixture/with-gateway.sh python3 benchmarks/run.py
```

The wrappers start isolated child processes and remove the private fixture directory on normal exit (and ordinary test failure). An external SIGKILL/power loss may leave temporary files; only remove fixture directories that are no longer in use. The full final suite uses a dedicated writable scratch volume with at least several GiB free, outside the code repo; Jellyfin refused some earlier trials because the shared /tmp volume fell below its minimum free space. Synthetic passwords and tokens exist only inside its private files and process memory. Hostnames in the HTTP tests must be loopback. Do not copy the QA credentials, certificates, ephemeral config or raw logs into a repo. Downloaded release files are local tooling; keep them **outside version control**. A prepared toolchain (e.g. fetched once, reused in CI) is also supported through the three environment variables above.

**What is tested:** an enabled current user must pass the real /Users/Me oracle before every protected request. Real service API key rejected even though valid for ordinary server APIs; anonymous/invalid/revoked/disabled/token conflicts, default-protected arbitrary API methods and exact bootstrap/static paths. No extra item/source/ownership checks or PlaybackInfo capture in this profile. Ordinary upstream item visibility and download decisions preserved on those specifically tested APIs, not a generic claim of library isolation. Cookie fallback is limited to exact artwork GET/HEAD routes. Tests cover real password and Quick Connect login, range/HEAD/conditional and abort-resume media, TS and fMP4 HLS, decoded frames, seek and replay, subtitles, fail-closed outage, ingress, redirects, separate browser cookies and safe log sinks. Strict-only test files and CI assertions that require gateway PlaybackInfo capture, per-item and transcoding job ownership are removed from this branch; see the archival strict history for that separate profile.

**Separate browser runs:** See scripts in `tests/browser` and `COMPATIBILITY.md`. These require Playwright and a browser; CLI smoke tests do not stand in for them. The generic wrapper supplies `JF_BROWSER_ORIGIN` and `JF_GATEWAY`. Supply `JF_LITEFIN_ROOT` and/or `JF_MOONFIN_ROOT` as the unpacked audited web asset directory for those clients. All are optional except the stock server's bundled Web directory. `JF_TEST_TLS=1` uses an ephemeral certificate trusted explicitly by the Python test client; trust is not disabled. Set `JF_TEST_BROWSER_TRUST=1` with `JF_TEST_TLS=1` to install this temporary CA in the disposable browser profile's NSS stores. Install `libnss3-tools` for `certutil`; no existing trust store changes and no certificate-verification bypasses are used. Browser HTTP loopback is useful for client testing but is **not** an Internet deployment configuration.

**Scope:** NGINX and njs package SHA256, Jellyfin distribution and base container digest are fixed. System dependencies (including ffmpeg, CA certificates and the OS security updates installed by CI) resolve from Debian 13 repositories and are not byte-for-byte locked. Browser and optional plugin tests have independent versions. These local CI-equivalent commands are distinct from a hosted workflow run; see GitHub Actions for the status of each revision. The workflows run independent fixture controls for global user-identity authorization, exact public exceptions, trusted peer and redirect safety, current user and cookies, TS/fMP4 decoding and SRT/VTT cue retrieval, plus byte-exact range/conditional/resume transport.

### Reproduce the three gateway browser tests

With Python Playwright 1.62.0, Chromium 156.0.8078.159, NSS `certutil`, and the ordinary runtime environment above, download the **two release archives linked in the repository README**. Keep the archives outside the repository. The helper requires a **new destination** and verifies both exact SHA-256 values before writing:

```sh
python3 tests/tools/extract-browser-assets.py \
  --moonfin /path/to/moonfin-web-v3.2.0.tar.gz \
  --litefin /path/to/Litefin.Client.Plugin_2.12.0.zip /path/to/new-browser-assets
export JF_MOONFIN_ROOT=/path/to/new-browser-assets/moonfin
export JF_LITEFIN_ROOT=/path/to/new-browser-assets/litefin
export JF_CHROMIUM=/absolute/path/to/chromium-headless-shell
export JF_TEST_TLS=1 JF_TEST_BROWSER_TRUST=1 JF_REQUIRE_ART=1
tests/fixture/with-server.sh tests/fixture/with-gateway.sh bash -ec '
  for app in stock_web litefin moonfin; do python3 "tests/browser/$app.py"; done
'
```

All three clients connect to the **gateway itself**, not an intermediate HTTP frontend. These are manual integration tests; the standard workflow does not download Chromium or alternate clients. Browser testing an up-to-date release instead of the exact software above must be recorded as a new compatibility result.

### Force and verify HLS in each actual web app

The optional source clip uses FFV1 to force normal client-side codec negotiation into HLS. The browser runners must observe actual HLS playlist and part responses, playback advancement and seek. If a browser plays by some non-HLS mode, that is not a forced-HLS pass.

```sh
JF_FIXTURE_FORCE_TRANSCODE=1 tests/fixture/with-server.sh tests/fixture/with-gateway.sh bash -ec '
  for app in stock_web litefin moonfin; do python3 "tests/browser/$app.py"; done
'
```

All six named normal/forced browser journeys passed. Native clients remain untested. See the [identity-only compatibility matrix](../COMPATIBILITY.md) for exact evidence and limits.

### Compare plain, strict and identity-only gateways

Extract the pinned unmodified strict snapshot (or equivalent audited release) to a new private sibling directory, not into this source tree. No remote pushes are needed:

```sh
strict_archive=$(mktemp -d)
git archive 575b8f4e09040253512ae29171aa312ce6ea920b | tar -xf - -C "$strict_archive"
export JF_TEST_STRICT_ROOT="$strict_archive"
tests/fixture/with-server.sh python3 benchmarks/count_origin.py
JF_BENCH_MEDIA=1 tests/fixture/with-server.sh tests/fixture/with-gateway.sh   tests/fixture/with-strict-comparison.sh bash -ec 'python3 benchmarks/run.py; python3 benchmarks/hls_rate.py'
```

The measured comparison uses the same disposable real server and media, three NGINX instances with the same pinned runtime/two workers, fresh client connections and reversed listener order. This is measured loopback cost, not a Cloudflare, WAN or production throughput estimate. The strict profile intentionally does more authorization work.

### Test implementation snapshots

The current deployment module and its independent real-client checks are documented in
[the source-cleanup QA report](../review/source-cleanup-QA.md). The following hashes
describe the original, unbundled baseline at `98ebbee`, not the deployable module.

Original identity-only implementation tested locally: gateway.js SHA-256 `12e5d66b264f761729136d59ef18287fa5f780030f2f510cd47a1eda6be73d62`, request.js `855d39460e2f3dd142c3cd7f846d9aeb2e09e81ce79d99ddc8d79bfcccbc4ed2`, routes.js `a0ac5dbf5840ac905b9201885b3dc54b82c04633eed3550dd06a7f580693b6c0`. The functional/media/browser campaign used the earlier renderer in this same implementation series; final renderer `0d778da8c62cbbaa49958fcc33f9ccdc59a5c0a191827dabbf6e918d091e7969` changes the ordinary request-body limit to configurable 32 MiB default with native streaming. That final renderer independently passed config validation and the generic identity passthrough test, including an authenticated >1 MiB body, all exact public exceptions and invalid-identity denial controls. No gateway authorization logic changed after the real media and browser campaign. Earlier benchmark values are identified as measurements of the same identity-only implementation with the earlier request-body limit, not a new final-renderer timing run. All newly created fixture directories were cleaned, and no credentials, test certificates or HAR files were present in the repository. No hosted CI or production deployment was run.
