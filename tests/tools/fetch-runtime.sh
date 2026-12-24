#!/usr/bin/env bash
# Extract a checksummed x86-64 Debian 13 test toolchain into a NEW local directory.
# No system installation, production credentials, Docker daemon or persistent services.
set -euo pipefail
umask 077
here="${1:?Usage: fetch-runtime.sh NEW-DIRECTORY}"
[[ $(uname -m) == x86_64 ]] || { echo "Test binaries require x86-64" >&2; exit 2; }
mkdir -- "$here"
here=$(cd "$here" && pwd)
fetch() {
  local url=$1 sha=$2 name=$3
  curl --proto '=https' --proto-redir '=https' --tlsv1.2 --fail --location --silent --show-error \
       --max-time 240 --retry 3 "$url" -o "$here/$name"
  (cd "$here"; printf '%s  %s\n' "$sha" "$name" | sha256sum --check --status) ||
    { echo "Digest mismatch: $name" >&2; exit 1; }
}
fetch 'https://repo.jellyfin.org/files/server/linux/stable/v12.4/amd64/jellyfin_12.4-amd64.tar.gz' \
  e835e224571ac9186eed1d2239eeb0e972ab31eb61ade44594289afc94c15875 jellyfin.tar.gz
fetch 'https://nginx.org/packages/debian/pool/nginx/n/nginx/nginx_1.30.9-1~trixie_amd64.deb' \
  a1ab4bde00007c0f3799306e264c401c0db0f85a03b77e8d41399250e1814e34 nginx.deb
fetch 'https://nginx.org/packages/debian/pool/nginx/n/nginx-module-njs/nginx-module-njs_1.30.9+1.0.3-1~trixie_amd64.deb' \
  07af20337a16611069e3cde3f31070b9b24f76abe9fe5ed33e1243e9a18be1ad njs.deb
tar -xzf "$here/jellyfin.tar.gz" -C "$here" --no-same-owner --no-same-permissions
mkdir "$here/pkg"
dpkg-deb -x "$here/nginx.deb" "$here/pkg"
dpkg-deb -x "$here/njs.deb" "$here/pkg"
version=$("$here/jellyfin/jellyfin" --version 2>&1 || :)
[[ "$version" == 'Jellyfin.Server 12.4.0.0' ]] || { echo "Unsupported Jellyfin fixture" >&2; exit 1; }
printf '%s\n' "$version"
"$here/pkg/usr/sbin/nginx" -v
