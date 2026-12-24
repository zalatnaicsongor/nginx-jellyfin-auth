# Disposable test environment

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
python3 tests/integration/capture_bounds.py "$JF_NGINX_BIN" "$JF_NJS_MODULE"
python3 tests/integration/trusted_peer.py "$JF_NGINX_BIN" "$JF_NJS_MODULE"
python3 review/verify-capture.py
python3 review/verify-ingress.py
tests/fixture/with-server.sh python3 tests/fixture/verify-origin.py
tests/fixture/with-server.sh tests/fixture/with-gateway.sh python3 tests/integration/check.py
JF_TEST_TLS=1 tests/fixture/with-server.sh tests/fixture/with-gateway.sh python3 tests/integration/check.py
JF_TEST_TLS=1 JF_TEST_COOKIE_TTL=2 tests/fixture/with-server.sh tests/fixture/with-gateway.sh python3 tests/integration/expiry.py
tests/fixture/with-server.sh python3 tests/integration/outage.py
JF_TEST_TLS=1 tests/fixture/with-server.sh tests/fixture/with-gateway.sh python3 tests/integration/hls.py
JF_TEST_TLS=1 tests/fixture/with-server.sh tests/fixture/with-gateway.sh python3 review/verify-identity.py
JF_TEST_TLS=1 JF_FIXTURE_SUBTITLE=1 tests/fixture/with-server.sh tests/fixture/with-gateway.sh python3 review/verify-stream.py
JF_TEST_TLS=1 JF_BENCH_MEDIA=1 tests/fixture/with-server.sh tests/fixture/with-gateway.sh python3 review/verify-transfer.py
JF_BENCH_MEDIA=1 tests/fixture/with-server.sh tests/fixture/with-gateway.sh python3 benchmarks/run.py
```

The wrappers start isolated child processes and remove the private fixture directory on normal exit (and ordinary test failure). An external SIGKILL/power loss may leave temporary files; only remove fixture directories that are no longer in use. The full final suite uses a dedicated writable scratch volume with at least several GiB free, outside the code repo; Jellyfin refused some earlier trials because the shared /tmp volume fell below its minimum free space. Synthetic passwords and tokens exist only inside its private files and process memory. Hostnames in the HTTP tests must be loopback. Do not copy the QA credentials, certificates, ephemeral config or raw logs into a repo. Downloaded release files are local tooling; keep them **outside version control**. A prepared toolchain (e.g. fetched once, reused in CI) is also supported through the three environment variables above.

**What is tested:** Positive/negative outcomes against our gateway for fresh Jellyfin accounts in two distinct libraries; range offsets, exact response bytes, HEAD representation length, artwork, download policy, ordinary authentication, cookie expiry/revocation and disabled users. Actual Jellyfin's HLS protocol supplies the master, nested variant, media part and fMP4 init. Test a valid second user with permission to view the same title but not the first user's transcoding session. Cleanup requires the exact recorded device and nonempty PlaySessionId for the owning token; other cleanup attempts deny. The separate outage control leaves data-plane bytes available but makes authorization unavailable, and asserts no request for media reached the fixture. No claims are made about user hardware or production throughput.

**Separate browser runs:** See scripts in `tests/browser` and `COMPATIBILITY.md`. These require Playwright and a browser; CLI smoke tests do not stand in for them. The generic wrapper supplies `JF_BROWSER_ORIGIN` and `JF_GATEWAY`. Supply `JF_LITEFIN_ROOT` and/or `JF_MOONFIN_ROOT` as the unpacked audited web asset directory for those clients. All are optional except the stock server's bundled Web directory. `JF_TEST_TLS=1` uses an ephemeral certificate trusted explicitly by the Python test client; trust is not disabled. Set `JF_TEST_BROWSER_TRUST=1` with `JF_TEST_TLS=1` to install this temporary CA in the disposable browser profile's NSS stores. Install `libnss3-tools` for `certutil`; no existing trust store changes and no certificate-verification bypasses are used. Browser HTTP loopback is useful for client testing but is **not** an Internet deployment configuration.

**Scope:** NGINX and njs package SHA256, Jellyfin distribution and base container digest are fixed. System dependencies (including ffmpeg, CA certificates and the OS security updates installed by CI) resolve from Debian 13 repositories and are not byte-for-byte locked. Browser and optional plugin tests have independent versions. The local CI-equivalent commands are distinct from an actual hosted workflow run; no remote CI has been triggered. The workflows run independent fixture controls for bounded PlaybackInfo observation, trusted peer and redirect safety, current user and cookies, TS/fMP4 decoding and SRT/VTT cue retrieval, plus byte-exact range/conditional/resume transport.

### Reproduce the three gateway browser tests

With Python Playwright 1.62.0, Chromium 156.0.8078.79, NSS `certutil`, and the ordinary runtime environment above, download the **two release archives linked in the repository README**. Keep the archives outside the repository. The helper requires a **new destination** and verifies both exact SHA-256 values before writing:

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

### Final tested implementation snapshot

Local test campaign against the actual code in implementation commit `55fe495` (gateway.js SHA-256 prefix `459b1d4d6232`, policy.js `03f03bb433d3`, request.js `f175e11c801c`, render.py `d5c440f89e9a`). All three normal browser journeys passed through verified TLS; stock Web forced fMP4 HLS also passed separately. The three-client static-root journey, not the optional source-only compatibility rows, is what was tested. The pinned real origin and gateway were recreated in disposable directories; prior /tmp capacity failures were setup failures, not gateway passes. The transfer and authentication results show only the named local routes, users, sources, and credentials. See [COMPATIBILITY.md](../COMPATIBILITY.md) and [SECURITY.md](../SECURITY.md) for precise support boundaries and independent review.
