#!/usr/bin/env bash
# Build an intentionally mismatched inventory in a fresh throwaway copy; the
# actual release package remains unchanged and is the only uploaded artifact.
set -euo pipefail
umask 077
repo=$(cd -- "$(dirname "$0")/.." && pwd -P)
tmp=$(cd -- "${TMPDIR:-/tmp}" && pwd -P)
copy=$(mktemp -d -- "$tmp/jfg-inventory-test.XXXXXXXX")
[[ "$copy" == "$tmp"/jfg-inventory-test.* && -d "$copy" && ! -L "$copy" && -O "$copy" ]]
trap 'rm -rf -- "$copy"' EXIT
cp -a "$repo"/{src,tools,global.json,NuGet.Config} "$copy/"
rm -rf -- "$copy/src/Jellyfin.Plugin.MediaAuthorization/bin" "$copy/src/Jellyfin.Plugin.MediaAuthorization/obj"
python3 - "$copy/src/Jellyfin.Plugin.MediaAuthorization/MediaInventory.cs" <<'PY'
from pathlib import Path
import sys
p=Path(sys.argv[1])
s=p.read_text()
old='("{itemId}/stream.{container}", "GET")'
assert old in s
p.write_text(s.replace(old,'("{itemId}/unexpected.{container}", "GET")',1))
PY
"$copy/tools/build.sh"
JF_MEDIA_PLUGIN_ZIP="$copy/dist/jellyfin-media-authorization-12.4.0.zip" \
  JF_EXPECT_STARTUP_REJECTION=1 "$repo/tests/fixture/with-server.sh" true
