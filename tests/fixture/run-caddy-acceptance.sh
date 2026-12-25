#!/usr/bin/env bash
# Standard local-only acceptance against the compiled Caddy binary. Browser tests separate.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../.." && pwd)
cd "$repo"
export JF_TEST_IMPLEMENTATION=caddy JF_TEST_TLS=1 PYTHONDONTWRITEBYTECODE=1
export JF_CADDY_BIN="${JF_CADDY_BIN:-$repo/caddy/bin/caddy}"
: "${JF_DISTRIBUTION:?set to pinned extracted Jellyfin 12.4 server}"
test -x "$JF_CADDY_BIN"
"$JF_CADDY_BIN" version
"$JF_CADDY_BIN" list-modules | grep -Fx http.handlers.jellyfin_gate
python3 tests/integration/identity_passthrough.py
python3 tests/integration/trusted_peer.py
python3 review/verify-ingress.py
tests/fixture/with-server.sh python3 tests/fixture/verify-origin.py
tests/fixture/with-server.sh tests/fixture/with-caddy.sh bash -ec 'python3 tests/integration/quickconnect.py; python3 tests/integration/websocket.py; python3 tests/integration/check.py'
JF_TEST_COOKIE_TTL=2 tests/fixture/with-server.sh tests/fixture/with-caddy.sh python3 tests/integration/expiry.py
tests/fixture/with-server.sh python3 tests/integration/outage.py
JF_FIXTURE_SUBTITLE=1 tests/fixture/with-server.sh tests/fixture/with-caddy.sh bash -ec 'python3 tests/integration/hls.py; python3 review/verify-identity.py; python3 review/verify-stream.py'
JF_BENCH_MEDIA=1 tests/fixture/with-server.sh tests/fixture/with-caddy.sh python3 review/verify-transfer.py
echo 'PASS complete compiled-Caddy acceptance suite'
