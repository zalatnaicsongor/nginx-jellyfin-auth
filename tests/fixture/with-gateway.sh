#!/usr/bin/env bash
# Run only INSIDE with-server.sh. Disposable loopback listeners: production gateway and plain proxy.
set -euo pipefail
umask 077
here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../.." && pwd)
: "${JF_TEST_ROOT:?start with tests/fixture/with-server.sh}"
: "${JF_NGINX_BIN:?set to pinned extracted nginx}"
: "${JF_NJS_MODULE:?set to matching ngx_http_js_module.so}"
: "${JF_ORIGIN:?missing synthetic server}"
: "${JF_FIXTURE:?missing synthetic fixture metadata}"
: "${JF_DISTRIBUTION:?set to portable server directory}"
[[ $# -ge 1 && $(basename "$JF_TEST_ROOT") == jfg-instance.* && "$JF_FIXTURE" == "$JF_TEST_ROOT/accounts.json" ]] ||
  { echo "Expected disposable fixture and command" >&2; exit 2; }
[[ "$JF_ORIGIN" =~ ^http://127\.0\.0\.1:[0-9]+$ ]] || exit 2
bin=$(realpath "$JF_NGINX_BIN"); mod=$(realpath "$JF_NJS_MODULE")
export PYTHONDONTWRITEBYTECODE=1
base_dir=$(mktemp -d "$JF_TEST_ROOT/plain.XXXXXXXX")
gate_dir=$(mktemp -d "$JF_TEST_ROOT/gateway.XXXXXXXX")
export JF_GATEWAY_RUNTIME="$gate_dir"
read -r base_port gate_port < <(python3 - <<'PY'
import socket
with socket.socket() as b, socket.socket() as g:
 b.bind(("127.0.0.1",0)); g.bind(("127.0.0.1",0)); print(b.getsockname()[1],g.getsockname()[1])
PY
)
scheme=http; tls_args=(); tls_conf=""; listen_opt=""
if [[ ${JF_TEST_TLS:-0} == 1 ]]; then
  scheme=https; key="$JF_TEST_ROOT/fixture-test.key"; crt="$JF_TEST_ROOT/fixture-test.crt"
  ca="$JF_TEST_ROOT/qa-ca.crt"; ca_key="$JF_TEST_ROOT/qa-ca.key"; csr="$JF_TEST_ROOT/qa-leaf.csr"
  openssl req -x509 -newkey rsa:2048 -nodes -days 1 -sha256 -subj '/CN=Ephemeral Jellyfin QA CA' \
    -addext 'basicConstraints=critical,CA:TRUE,pathlen:0' -addext 'keyUsage=critical,keyCertSign,cRLSign' \
    -keyout "$ca_key" -out "$ca" >/dev/null 2>&1
  openssl req -new -newkey rsa:2048 -nodes -subj '/CN=127.0.0.1' -keyout "$key" -out "$csr" >/dev/null 2>&1
  printf '%s\n' 'basicConstraints=critical,CA:FALSE' 'keyUsage=critical,digitalSignature,keyEncipherment' \
    'extendedKeyUsage=serverAuth' 'subjectAltName=IP:127.0.0.1,DNS:localhost' > "$JF_TEST_ROOT/leaf.ext"
  openssl x509 -req -in "$csr" -CA "$ca" -CAkey "$ca_key" -CAcreateserial -days 1 -sha256 \
    -extfile "$JF_TEST_ROOT/leaf.ext" -out "$crt" >/dev/null 2>&1
  export JF_GATEWAY_CA="$ca"
  if [[ ${JF_TEST_BROWSER_TRUST:-0} == 1 ]]; then
    command -v certutil >/dev/null || { echo "Browser trust fixture needs libnss3-tools/certutil" >&2; exit 2; }
    # Per-test HOME only. Do not modify real OS/browser stores. Never ignore certificate errors.
    export HOME="$JF_TEST_ROOT/qa-browser-home" XDG_DATA_HOME="$JF_TEST_ROOT/qa-browser-home/.local/share"
    for db in "$HOME/.pki/nssdb" "$XDG_DATA_HOME/pki/nssdb"; do
      mkdir -p "$db"; certutil -N --empty-password -d "sql:$db"
      certutil -A -d "sql:$db" -n "Ephemeral Jellyfin QA CA" -t 'C,,' -i "$ca"
    done
  fi
  tls_args=(--tls-cert "$crt" --tls-key "$key"); listen_opt=" ssl"
  tls_conf="ssl_certificate \"$crt\"; ssl_certificate_key \"$key\"; ssl_protocols TLSv1.2 TLSv1.3;"
fi
export JF_BASELINE="$scheme://127.0.0.1:$base_port" JF_GATEWAY="$scheme://127.0.0.1:$gate_port"
export JF_BROWSER_ORIGIN="$JF_GATEWAY" JF_BASELINE_NGINX_PID_FILE="$base_dir/nginx.pid"
export JF_GATEWAY_NGINX_PID_FILE="$gate_dir/nginx.pid"
upstream=${JF_TEST_DECISION_FIXTURE_ORIGIN:-$JF_ORIGIN}
[[ "$upstream" =~ ^http://127\.0\.0\.1:[0-9]+$ ]] || exit 2
# Baseline deliberately omits only the gateway's authentication/authorization layer.
cat > "$base_dir/nginx.conf" <<CONF
worker_processes 2; daemon off; pid "$JF_BASELINE_NGINX_PID_FILE";
error_log /dev/null; events { worker_connections 512; }
http {
 access_log off; client_body_temp_path "$base_dir/ct"; proxy_temp_path "$base_dir/pt";
 fastcgi_temp_path "$base_dir/ft"; uwsgi_temp_path "$base_dir/ut"; scgi_temp_path "$base_dir/st";
 server { listen 127.0.0.1:$base_port$listen_opt; $tls_conf
  location / { proxy_buffering off; proxy_request_buffering off; proxy_http_version 1.1;
   proxy_set_header Connection ""; proxy_set_header Host \$http_host;
   proxy_pass $upstream; } }
}
CONF
render=(python3 "$repo/nginx/render.py" --origin "$upstream" --listen "127.0.0.1:$gate_port" --runtime "$gate_dir" --module "$mod" --web-root "$JF_DISTRIBUTION/jellyfin-web")
[[ -z ${JF_TEST_COOKIE_TTL:-} ]] || render+=(--cookie-ttl-seconds "$JF_TEST_COOKIE_TTL")
[[ -z ${JF_TEST_JOB_TTL:-} ]] || render+=(--job-ttl-seconds "$JF_TEST_JOB_TTL")
[[ -z ${JF_MOONFIN_ROOT:-} ]] || render+=(--moonfin-root "$JF_MOONFIN_ROOT")
[[ -z ${JF_LITEFIN_ROOT:-} ]] || render+=(--litefin-root "$JF_LITEFIN_ROOT")
"${render[@]}" "${tls_args[@]}"
base_args=("$bin" -p "$base_dir/" -c "$base_dir/nginx.conf" -e stderr)
gate_args=("$bin" -p "$gate_dir/" -c "$gate_dir/nginx.conf" -e stderr)
"${base_args[@]}" -t
"${gate_args[@]}" -t
base_pid=""; gate_pid=""
stop() {
 for p in "$gate_pid" "$base_pid"; do
  if [[ -n "$p" ]]; then kill "$p" 2>/dev/null || true; wait "$p" 2>/dev/null || true; fi
 done
}
trap stop EXIT
"${base_args[@]}" >/dev/null 2>"$base_dir/stderr" & base_pid=$!
"${gate_args[@]}" >/dev/null 2>"$gate_dir/stderr" & gate_pid=$!
# Pin PID provenance independently of renderer's chosen pid-file name.
export JF_GATEWAY_NGINX_PID_FILE="$gate_dir/fixture-observed.pid"
printf '%d\n' "$gate_pid" > "$JF_GATEWAY_NGINX_PID_FILE"
python3 - "$base_port" "$gate_port" <<'PY'
import socket,sys,time
for port in map(int,sys.argv[1:]):
 for _ in range(100):
  try:
   with socket.create_connection(("127.0.0.1",port),.15): break
  except OSError: time.sleep(.05)
 else: raise SystemExit("fixture proxy did not listen")
PY
"$@"
