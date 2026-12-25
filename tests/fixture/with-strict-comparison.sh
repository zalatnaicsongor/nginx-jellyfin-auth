#!/usr/bin/env bash
# Optional benchmark-only third listener, built from an unmodified strict-main archive.
set -euo pipefail
umask 077
: "${JF_TEST_ROOT:?invoke inside with-server.sh and with-gateway.sh}"
: "${JF_GATEWAY:?missing identity gateway}"
: "${JF_TEST_STRICT_ROOT:?path to strict-main archive}"
: "${JF_NGINX_BIN:?}" "${JF_NJS_MODULE:?}" "${JF_DISTRIBUTION:?}" "${JF_ORIGIN:?}"
[[ $(basename "$JF_TEST_ROOT") == jfg-instance.* && "$JF_ORIGIN" =~ ^http://127\.0\.0\.1:[0-9]+$ && $# -ge 1 ]] || exit 2
strict=$(realpath "$JF_TEST_STRICT_ROOT")
runtime=$(mktemp -d "$JF_TEST_ROOT/strict.XXXXXXXX")
upstream=${JF_TEST_DECISION_FIXTURE_ORIGIN:-$JF_ORIGIN}
[[ "$upstream" =~ ^http://127\.0\.0\.1:[0-9]+$ ]] || exit 2
port=$(python3 -c 'import socket; s=socket.socket();s.bind(("127.0.0.1",0));print(s.getsockname()[1])')
scheme=http; tls_args=()
if [[ ${JF_TEST_TLS:-0} == 1 ]]; then
 scheme=https
 tls_args=(--tls-cert "$JF_TEST_ROOT/fixture-test.crt" --tls-key "$JF_TEST_ROOT/fixture-test.key")
fi
python3 "$strict/nginx/render.py" --origin "$upstream" --listen "127.0.0.1:$port" --runtime "$runtime" --module "$JF_NJS_MODULE" --web-root "$JF_DISTRIBUTION/jellyfin-web" "${tls_args[@]}"
args=("$JF_NGINX_BIN" -p "$runtime/" -c "$runtime/nginx.conf" -e stderr)
"${args[@]}" -t
"${args[@]}" >/dev/null 2>"$runtime/stderr" &
pid=$!
cleanup(){ kill "$pid" 2>/dev/null || true; wait "$pid" 2>/dev/null || true; }
trap cleanup EXIT
export JF_STRICT_GATEWAY="$scheme://127.0.0.1:$port"
export JF_STRICT_GATEWAY_NGINX_PID_FILE="$runtime/fixture-observed.pid"
printf '%d\n' "$pid" > "$JF_STRICT_GATEWAY_NGINX_PID_FILE"
python3 - "$port" <<'PY'
import socket,sys,time
for _ in range(100):
    try:
        with socket.create_connection(("127.0.0.1",int(sys.argv[1])),.15): break
    except OSError: time.sleep(.05)
else: raise SystemExit("strict comparison fixture failed to start")
PY
"$@"
