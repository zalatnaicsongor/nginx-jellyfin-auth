#!/usr/bin/env bash
set -euo pipefail
umask 077
cd -- "$(dirname "$0")/.."
: "${JF_DISTRIBUTION:?set to official Jellyfin 12.4 distribution directory}"
dist=$(cd -- "$JF_DISTRIBUTION" && pwd -P)
test "$("$dist/jellyfin" --version 2>&1)" = "Jellyfin.Server 12.4.0.0"
dotnet=${DOTNET:-dotnet}
export DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_SKIP_FIRST_TIME_EXPERIENCE=1 DOTNET_GENERATE_ASPNET_CERTIFICATE=false DOTNET_NOLOGO=1
test "$("$dotnet" --version)" = "10.0.403"
"$dotnet" build src/Jellyfin.Plugin.MediaAuthorization/Jellyfin.Plugin.MediaAuthorization.csproj \
  -c Release -p:JellyfinDist="$dist" -p:PathMap="$(pwd)=/source"
python3 tools/package.py
