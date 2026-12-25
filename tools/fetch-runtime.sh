#!/usr/bin/env bash
# Exact tested public distribution, no NuGet/server build or user data.
set -euo pipefail
umask 077
: "${1:?Usage: fetch-runtime.sh NEW-DIRECTORY}"
test "$#" -eq 1
mkdir -- "$1"
runtime=$(cd -- "$1" && pwd -P)
mkdir "$runtime"/{sdk,jellyfin,dotnet-home,scratch}
curl -fsSL --retry 2 --max-time 300 \
  https://builds.dotnet.microsoft.com/dotnet/Sdk/10.0.403/dotnet-sdk-10.0.403-linux-x64.tar.gz \
  -o "$runtime/sdk.tar.gz"
printf '%s  %s\n' b7b3d8461cf98b07d2552ce9199702fa3ad010ac2671a5f8cd5136f7534e50f6855ba7bbb02b11494563f1d04156276a31cda1103b900e5eecd0d9473dc7b9c5 "$runtime/sdk.tar.gz" | sha512sum -c
tar -xzf "$runtime/sdk.tar.gz" -C "$runtime/sdk" --no-same-owner --no-same-permissions
curl -fsSL --retry 2 --max-time 300 \
  https://repo.jellyfin.org/files/server/linux/stable/v12.4/amd64/jellyfin_12.4-amd64.tar.gz \
  -o "$runtime/jellyfin.tar.gz"
printf '%s  %s\n' e835e224571ac9186eed1d2239eeb0e972ab31eb61ade44594289afc94c15875 "$runtime/jellyfin.tar.gz" | sha256sum -c
# The official tar has one distribution root.
tar -xzf "$runtime/jellyfin.tar.gz" --strip-components=1 -C "$runtime/jellyfin" --no-same-owner --no-same-permissions
test "$("$runtime/jellyfin/jellyfin" --version 2>&1)" = "Jellyfin.Server 12.4.0.0"
echo "Verified official SDK + Jellyfin distributions."
