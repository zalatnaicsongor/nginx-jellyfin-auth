#!/usr/bin/env bash
# Optional benchmark third listener; same real fixture and ephemeral TLS CA.
set -euo pipefail
umask 077
: "${JF_TEST_ROOT:?invoke inside with-server.sh and with-caddy.sh}"
: "${JF_GATEWAY_CA:?Caddy comparison uses trusted TLS}"
: "${JF_TEST_NGINX_ROOT:?path to identity-only NGINX implementation}"
: "${JF_NGINX_BIN:?}" "${JF_NJS_MODULE:?}" "${JF_DISTRIBUTION:?}" "${JF_ORIGIN:?}"
[[ $(basename "$JF_TEST_ROOT") == jfg-instance.* && "$JF_ORIGIN" =~ ^http://127\.0\.0\.1:[0-9]+$ && $# -ge 1 ]] || exit 2
repo=$(realpath "$JF_TEST_NGINX_ROOT")
runtime=$(mktemp -d "$JF_TEST_ROOT/nginx-comparison.XXXXXXXX")
upstream=${JF_TEST_DECISION_FIXTURE_ORIGIN:-$JF_ORIGIN}
[[ "$upstream" =~ ^http://127\.0\.0\.1:[0-9]+$ ]] || exit 2
port=$(python3 -c 'import socket; s=socket.socket();s.bind(("127.0.0.1",0));print(s.getsockname()[1])')
python3 "$repo/nginx/render.py" --origin "$upstream" --listen "127.0.0.1:$port" --runtime "$runtime" --module "$JF_NJS_MODULE" \
  --web-root "$JF_DISTRIBUTION/jellyfin-web" --tls-cert "$JF_TEST_ROOT/qa-leaf.crt" --tls-key "$JF_TEST_ROOT/qa-leaf.key"
args=("$JF_NGINX_BIN" -p "$runtime/" -c "$runtime/nginx.conf" -e stderr)
"${args[@]}" -t
"${args[@]}" >/dev/null 2>"$runtime/stderr" &
pid=$!
cleanup(){ kill "$pid" 2>/dev/null || true; wait "$pid" 2>/dev/null || true; }
trap cleanup EXIT
export JF_NGINX_GATEWAY="https://127.0.0.1:$port"
export JF_NGINX_GATEWAY_PID_FILE="$runtime/fixture-observed.pid"
printf '%d\n' "$pid" > "$JF_NGINX_GATEWAY_PID_FILE"
python3 - "$port" <<'PY'
import os,socket,ssl,sys,time
ca=ssl.create_default_context(cafile=os.environ["JF_GATEWAY_CA"])
for _ in range(100):
    try:
        with socket.create_connection(("127.0.0.1",int(sys.argv[1])),.2) as raw:
            with ca.wrap_socket(raw,server_hostname="127.0.0.1"):
                break
    except OSError: time.sleep(.05)
else: raise SystemExit("NGINX comparison fixture failed trusted TLS")
PY
"$@"
