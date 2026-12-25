#!/usr/bin/env bash
# Run only INSIDE with-server.sh; same real fixture interface as with-gateway.sh.
set -euo pipefail
umask 077
here=$(cd "$(dirname "$0")" && pwd)
exec python3 "$here/caddy_fixture.py" "$@"
