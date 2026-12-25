#!/usr/bin/env bash
# Start a new, loopback-only Jellyfin instance, seed it, run one command, dispose of it.
set -euo pipefail
umask 077
here=$(cd "$(dirname "$0")" && pwd)
: "${JF_DISTRIBUTION:?set to extracted official Linux Jellyfin 12.4 directory}"
test "$#" -gt 0 || { echo "Usage: with-server.sh COMMAND [ARG ...]" >&2; exit 2; }
dist=$(cd "$JF_DISTRIBUTION" && pwd)
test "$("$dist/jellyfin" --version 2>&1)" = "Jellyfin.Server 12.4.0.0" || { echo "Expected Jellyfin 12.4" >&2; exit 2; }
ffmpeg=$(command -v ffmpeg)
# Separate assignment from export: export can mask mktemp's failure status.
tmp=$(cd -- "${TMPDIR:-/tmp}" && pwd -P)
JF_TEST_ROOT=$(mktemp -d -- "$tmp/jfg-instance.XXXXXXXX")
[[ -n "$JF_TEST_ROOT" && "$JF_TEST_ROOT" == "$tmp"/jfg-instance.* && -d "$JF_TEST_ROOT" && ! -L "$JF_TEST_ROOT" && -O "$JF_TEST_ROOT" ]] ||
  { echo "Failed to create a fresh private fixture directory" >&2; exit 2; }
export JF_TEST_ROOT
cleanup() {
  test -z "${pid:-}" || { kill "$pid" 2>/dev/null || true; wait "$pid" 2>/dev/null || true; }
  rm -rf -- "$JF_TEST_ROOT"
}
trap cleanup EXIT
mkdir -p "$JF_TEST_ROOT"/{data,config,cache,log,home,public,restricted}
if [[ -n ${JF_MEDIA_PLUGIN_ZIP:-} ]]; then
  python3 - "$JF_MEDIA_PLUGIN_ZIP" "$JF_TEST_ROOT/data/plugins" <<'PYPLUGIN'
import json, sys, zipfile
from pathlib import Path
artifact, plugins = map(Path, sys.argv[1:])
folder = "Media Authorization_1.0.0.0"
dll = "Jellyfin.Plugin.MediaAuthorization.dll"
expected = {f"{folder}/{dll}", f"{folder}/meta.json"}
with zipfile.ZipFile(artifact) as z:
    assert len(z.infolist()) == len(expected) and set(z.namelist()) == expected
    assert z.testzip() is None and all(m.file_size < 1_000_000 for m in z.infolist())
    manifest = json.loads(z.read(f"{folder}/meta.json"))
    assert manifest["targetAbi"] == "12.4.0.0" and manifest["assemblies"] == [dll]
    assert manifest["autoUpdate"] is False and manifest["status"] == "Active"
    assert z.read(f"{folder}/{dll}")[:2] == b"MZ"
    dest = plugins / folder
    dest.mkdir(parents=True)
    for name in (dll, "meta.json"):
        (dest / name).write_bytes(z.read(f"{folder}/{name}"))
PYPLUGIN
fi
if [[ -n ${JF_LITEFIN_PLUGIN_ZIP:-} ]]; then
  python3 - "$JF_LITEFIN_PLUGIN_ZIP" "$JF_TEST_ROOT/data/plugins/Litefin Client_2.12.0.0" <<'PYZIP'
import sys, hashlib, zipfile
from pathlib import Path
src,dst=map(Path,sys.argv[1:])
if hashlib.sha256(src.read_bytes()).hexdigest()!="f94f108f534bd361354986e434d763449465e779401e57a0bbf9445c5ce669b4": raise SystemExit("unexpected Litefin plugin digest")
with zipfile.ZipFile(src) as z:
    for m in z.infolist():
        target=(dst/m.filename).resolve()
        if not target.is_relative_to(dst.resolve()) or m.external_attr>>28==10: raise RuntimeError("unsafe archive entry")
    z.extractall(dst)
PYZIP
fi
p=$(python3 -c 'import socket; s=socket.socket();s.bind(("127.0.0.1",0));print(s.getsockname()[1])')
export JF_ORIGIN="http://127.0.0.1:$p" JF_FIXTURE="$JF_TEST_ROOT/accounts.json"
cat > "$JF_TEST_ROOT/config/network.xml" <<XML
<NetworkConfiguration>
 <LocalNetworkAddresses><string>127.0.0.1</string></LocalNetworkAddresses>
 <InternalHttpPort>$p</InternalHttpPort><HttpServerPortNumber>$p</HttpServerPortNumber>
 <EnableIPv4>true</EnableIPv4><EnableIPv6>false</EnableIPv6><AutoDiscovery>false</AutoDiscovery>
 <EnableUPnP>false</EnableUPnP><EnableRemoteAccess>false</EnableRemoteAccess>
</NetworkConfiguration>
XML
for key in public restricted; do
  color=blue; [[ $key == restricted ]] && color=red
  if [[ $key == public && ${JF_FIXTURE_FORCE_TRANSCODE:-0} == 1 ]]; then
    "$ffmpeg" -nostdin -loglevel error -f lavfi -i "testsrc2=s=320x180:r=15:d=18" -an -c:v ffv1 -threads 1 "$JF_TEST_ROOT/$key/Fixture ${key^} (2020).mkv"
  elif [[ $key == public && ${JF_BENCH_MEDIA:-0} == 1 ]]; then
    "$ffmpeg" -nostdin -loglevel error -f lavfi -i "testsrc2=s=1280x720:r=24:d=18" -an -c:v libx264 -preset ultrafast -crf 18 -threads 1 -pix_fmt yuv420p -g 48 -movflags +faststart "$JF_TEST_ROOT/$key/Fixture ${key^} (2020).mp4"
  else
    "$ffmpeg" -nostdin -loglevel error -f lavfi -i "color=c=$color:s=320x180:r=15:d=18" -an -c:v libx264 -threads 1 -pix_fmt yuv420p -g 30 -movflags +faststart "$JF_TEST_ROOT/$key/Fixture ${key^} (2020).mp4"
  fi
  "$ffmpeg" -nostdin -loglevel error -f lavfi -i "color=c=$color:s=240x360" -frames:v 1 -threads 1 "$JF_TEST_ROOT/$key/Fixture ${key^} (2020)-poster.jpg"
done
if [[ ${JF_FIXTURE_SUBTITLE:-0} == 1 ]]; then
  printf '%s\n' '1' '00:00:00,000 --> 00:00:01,000' 'Synthetic cue one' '' >"$JF_TEST_ROOT/public/Fixture Public (2020).en.srt"
fi
# No externally retrieved metadata or plugins needed by fixtures. Only loopback egress is needed.
HOME="$JF_TEST_ROOT/home" HTTP_PROXY=http://127.0.0.1:1 HTTPS_PROXY=http://127.0.0.1:1 http_proxy=http://127.0.0.1:1 https_proxy=http://127.0.0.1:1 NO_PROXY=127.0.0.1,localhost no_proxy=127.0.0.1,localhost \
  "$dist/jellyfin" --datadir "$JF_TEST_ROOT/data" --configdir "$JF_TEST_ROOT/config" --cachedir "$JF_TEST_ROOT/cache" --logdir "$JF_TEST_ROOT/log" --webdir "$dist/jellyfin-web" --ffmpeg "$ffmpeg" --nonetchange >"$JF_TEST_ROOT/server.log" 2>&1 &
pid=$!
export JF_TEST_PID="$pid"
if [[ ${JF_EXPECT_STARTUP_REJECTION:-0} == 1 ]]; then
  test -n "${JF_MEDIA_PLUGIN_ZIP:-}"
  for _ in {1..150}; do
    if ! kill -0 "$pid" 2>/dev/null; then
      # Jellyfin can report a fatal startup error and still exit zero.
      # Require the exact guard diagnostic and absence of the listener.
      wait "$pid" || true
      grep -q 'Pinned media method-route selectors changed.' "$JF_TEST_ROOT/server.log"
      python3 - "$p" <<'PYPORT'
import socket, sys
try:
    with socket.create_connection(("127.0.0.1", int(sys.argv[1])), timeout=.3):
        raise SystemExit("Unexpected listener after inventory rejection")
except ConnectionRefusedError:
    pass
PYPORT
      echo "PASS mismatched selector inventory prevents server startup"
      exit 0
    fi
    sleep .1
  done
  echo "Server did not reject changed selector inventory" >&2
  exit 1
fi
python3 "$here/seed.py"
"$@"
