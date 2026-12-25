#!/usr/bin/env bash
# A fresh x86-64 Linux toolchain for Caddy acceptance; no system install or NGINX needed.
set -euo pipefail
umask 077
here="${1:?Usage: fetch-caddy-runtime.sh NEW-DIRECTORY}"
[[ $(uname -m) == x86_64 ]] || { echo "Pinned test binaries require x86-64" >&2; exit 2; }
mkdir -- "$here"
here=$(cd "$here" && pwd)
fetch() {
  local url=$1 sha=$2 name=$3
  curl --proto '=https' --proto-redir '=https' --tlsv1.2 --fail --location --silent --show-error \
       --max-time 240 --retry 3 "$url" -o "$here/$name"
  (cd "$here"; printf '%s  %s\n' "$sha" "$name" | sha256sum --check --status) ||
    { echo "Digest mismatch: $name" >&2; exit 1; }
}
fetch 'https://go.dev/dl/go1.26.12.linux-amd64.tar.gz' \
  625e6b3f7170876645a980a9c5813c1bba8b3182ba2d06f002b8dcbb599b9f1f go.tgz
fetch 'https://repo.jellyfin.org/files/server/linux/stable/v12.4/amd64/jellyfin_12.4-amd64.tar.gz' \
  e835e224571ac9186eed1d2239eeb0e972ab31eb61ade44594289afc94c15875 jellyfin.tar.gz
tar -xzf "$here/go.tgz" -C "$here" --no-same-owner --no-same-permissions
tar -xzf "$here/jellyfin.tar.gz" -C "$here" --no-same-owner --no-same-permissions
[[ $(GOTOOLCHAIN=local "$here/go/bin/go" version) == 'go version go1.26.12 linux/amd64' ]] || { echo "Unexpected Go version" >&2; exit 1; }
version=$("$here/jellyfin/jellyfin" --version 2>&1 || :)
[[ "$version" == 'Jellyfin.Server 12.4.0.0' ]] || { echo "Unexpected Jellyfin version" >&2; exit 1; }
printf '%s\n' "$version"
GOTOOLCHAIN=local "$here/go/bin/go" version
