# Disposable Caddy acceptance and reproduction

The Caddy branch uses the identity-only Jellyfin contract, not the stricter per-item/session ACL of the historical strict NGINX profile. The test target is an actual compiled Caddy 2.11.9 executable containing the native jellyfin_gate module. All tests are against loopback-only fake origins or freshly seeded Jellyfin 12.4.0 with synthetic silent media and ephemeral accounts. No production service, user credentials or real media belongs in these procedures.

## Build and run the compiled tests

On a disposable Linux x86-64 Debian 13 machine, install Python 3, OpenSSL, curl, make, ffmpeg with libx264 and Jellyfin runtime libraries (ICU, fontconfig, XML, PCRE, zlib, zstd/crypt). The CI workflow shows one such environment. From repository root:

```sh
tests/tools/fetch-caddy-runtime.sh /path/to/NEW-runtime
export PATH=/path/to/NEW-runtime/go/bin:$PATH
export GOTOOLCHAIN=local
export JF_DISTRIBUTION=/path/to/NEW-runtime/jellyfin
export TMPDIR=/path/to/existing-private-scratch
# Optional: use a private writable Go cache.
export GOCACHE=/path/to/private-go-cache GOMODCACHE=/path/to/private-go-mod-cache
(cd caddy && go mod verify && make build && make test check)
export JF_CADDY_BIN="$PWD/caddy/bin/caddy"
tests/fixture/run-caddy-acceptance.sh
```

The downloader checks exact SHA-256 for official Go 1.26.12 and Jellyfin 12.4.0; Caddy v2.11.9 is pinned in go.mod/go.sum. The actual Caddyfile fixture configures a fixed local upstream and exact HTTPS authority, a short-lived real test CA, no admin endpoint, isolated Caddy data/config/home directories and no access logs. Both module and ordinary Caddy baseline use real TLS; the Python test client verifies the CA and listener's identity. Fixture processes and private directories are normally cleaned on success or failure; after abrupt external termination inspect orphaned fixture directories and remove only those no longer used. Jellyfin needs at least several GiB of scratch capacity.

The test runner checks the actual binary's version and presence of the registered module, then all independent synthetic identity/ingress/outage and real Jellyfin controls, including genuine server-level API key rejection, ordinary password and Quick Connect, WebSocket upgrade, cookies, native range/HEAD/304/416/abort-reconnect, genuine TS/fMP4 HLS and media-byte/decoded-frame verification. These are named regression scenarios, not a universal proof of upstream security. The two valid household users are intentionally trusted for authenticated Jellyfin requests; ordinary upstream metadata and download decisions are preserved, not reimplemented.

## Actual browser reproduction

Use Python Playwright 1.62.0, Chromium headless shell 156.0.8078.159 (or explicitly record a different Chromium version), OpenSSL and NSS certutil. The pinned app release files and checksums are documented in the existing NGINX test setup and extractor. Mount only verified packaged static roots:

```sh
python3 tests/tools/extract-browser-assets.py \
  --moonfin /path/to/moonfin-web-v3.2.0.tar.gz \
  --litefin /path/to/Litefin.Client.Plugin_2.12.0.zip /path/to/new-browser-assets
export JF_MOONFIN_ROOT=/path/to/new-browser-assets/moonfin
export JF_LITEFIN_ROOT=/path/to/new-browser-assets/litefin
export JF_CHROMIUM=/absolute/path/to/chromium-headless-shell
export JF_TEST_TLS=1 JF_TEST_BROWSER_TRUST=1 JF_REQUIRE_ART=1
tests/fixture/with-server.sh tests/fixture/with-caddy.sh bash -ec '
  for app in stock_web litefin moonfin; do python3 "tests/browser/$app.py"; done
'
JF_FIXTURE_FORCE_TRANSCODE=1 tests/fixture/with-server.sh tests/fixture/with-caddy.sh bash -ec '
  for app in stock_web litefin moonfin; do python3 "tests/browser/$app.py"; done
'
```

The wrapper uses a separate new browser home and both NSS stores. No production trust store or browser profile is modified, and no TLS verification is disabled. The forced-codec journey must observe actual HLS playlist and part responses, decoded/moving video and seek; generic API playback success alone does not count. Neither browser run infers any native mobile/TV/Safari behavior. Browser tests are documented/manual, not part of the CI job that runs the compiled-Caddy acceptance scripts.

## Optional matched benchmark

Use the verified identity-only NGINX build or archived identity implementation in a separate read-only source tree with its matched NGINX/njs portable runtime. The Caddy fixture starts plain Caddy plus the guarded Caddy listener; the optional NGINX comparison starts a third listener on the same origin and same certificate authority.

```sh
export JF_TEST_IMPLEMENTATION=caddy
export JF_NGINX_BIN=/path/to/portable-nginx
export JF_NJS_MODULE=/path/to/matching-ngx_http_js_module.so
export JF_TEST_NGINX_ROOT=/path/to/verified-identity-nginx-tree
tests/fixture/with-server.sh python3 benchmarks/count_origin.py
JF_BENCH_MEDIA=1 tests/fixture/with-server.sh tests/fixture/with-caddy.sh \
  tests/fixture/with-nginx-comparison.sh bash -ec 'python3 benchmarks/run.py; python3 benchmarks/hls_rate.py'
```

All compared requests use actual local verified HTTPS and fresh client connections; the source is the same real synthetic MP4/Jellyfin instance. Count-only run does not contribute to timings. CPU/RSS samples concern the individual proxy processes; aggregated NGINX RSS can count shared mappings more than once, while Caddy uses a single multithreaded process. Proxy throughput, latency and resource samples are not a production or wide-area capacity estimate; note proxy runtime, exact binary/modules, fixture dimensions, sample count and shared-host variability before interpreting.
