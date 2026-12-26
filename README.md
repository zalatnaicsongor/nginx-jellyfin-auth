# Jellyfin Media Authorization

A small **native Jellyfin plugin** for **12.4.0**. Require a real, current Jellyfin
user on the built-in media endpoints which otherwise allow unauthenticated
requests. No extra reverse proxy, additional network authentication request,
VPN, separate login, client patch or media-body processing.

The intended deployment is a trusted household using local-file video-on-demand
(VOD), behind its existing HTTPS/tunnel. This is anonymous-denial, not DRM or
isolation between authenticated users.

## Scope

- Adds native authorization metadata to 11 audited controller actions (16
  exact HTTP method/route selectors): direct video/audio, legacy HLS parts,
  standalone subtitle streams, media attachments, and two live-stream/recording
  actions. The build references and tests the exact official 12.4.0 server.
- Jellyfin's own authentication and default authorization policy verify the
  user. Missing, invalid, revoked and disabled credentials are rejected. The
  added policy requires a user, not a server API key. Existing authenticated
  endpoints retain their original semantics, including legitimate service API
  keys. A URL containing a currently valid bearer is still a credential.
- **No change to already-authenticated endpoints** (modern HLS, trickplay,
  universal audio, library, original-file/download, etc.). Public password and
  Quick Connect bootstrap, static web client and **public artwork including
  item/user images remain public as before**.
- **VOD profile: Live TV is unsupported.** The server creates internal
  unauthenticated HTTP URLs for FFmpeg/live-recording readers. The plugin
  protects those two actions rather than inventing a trusted-LAN exception;
  this can break Live TV. Verify separately before using a Live TV installation.
  Some old native clients request legacy HLS/subtitle/attachment URLs without
  credentials and may similarly break. Arbitrary third-party routes, DLNA,
  users' resource/source/session ownership, and cache/logging policy are
  outside this plugin's boundary.

See [security and deployment guardrails](SECURITY.md) before enabling it.

## Install from the Jellyfin plugin catalog

Add a repository in **Dashboard → Plugins → Repositories**:

- Name: Media Authorization
- Repository URL: `https://raw.githubusercontent.com/zalatnaicsongor/nginx-jellyfin-auth/main/manifest.json`

Open the Catalog and install **Media Authorization 1.0.0.0**. Use only the exact
Jellyfin **12.4.0** server. Jellyfin's manifest ABI check is a minimum version,
not an upper bound; this plugin deliberately validates the exact server release.
Keep ingress closed during installation, restart, and run the [ingress canary](#verify-ingress)
before reopening it. Do not enable automatic plugin updates.

The [versioned catalog package](releases/1.0.0.0/) is built from the successful
CI artifact without modifying DLL bytes; the download URL is commit-pinned.
Its ZIP has the DLL and metadata at root so the Jellyfin catalog installer
can extract them into the plugin's version directory. Use the manual CI ZIP
below instead if installing by hand.

## Install from CI

Download **`jellyfin-media-authorization-12.4.0`** from a successful
[Actions run](https://github.com/zalatnaicsongor/nginx-jellyfin-auth/actions/workflows/test.yml)
on the main branch. Extract the Actions artifact and verify:

```sh
sha256sum -c SHA256SUMS
```

The inner ZIP contains one folder, `Media Authorization_1.0.0.0`, holding only
the plugin DLL and `meta.json`. With **external access blocked**, stop the exact
Jellyfin 12.4.0 server and extract this folder into its **data directory's
`plugins` directory** (for example `/config/plugins` in a typical container or
`/var/lib/jellyfin/plugins` on a typical Linux package install). Confirm the
actual data directory for your installation. Restart Jellyfin, confirm
`Media Authorization` is active, and run the [ingress canary](#verify-ingress)
before making the media endpoints available from the Internet. Retain the
previous known-good deployment until it passes. The manual CI artifact is independent of the versioned catalog package above.

## Verify ingress

Use a harmless, owner-created silent MP4 in a test library, with a known item ID
(and its source ID if different). Use a current **non-admin user** with permission
to play that canary. Do not select private content as a test item. From a trusted
machine, place the token in an environment variable without putting it into
shell history or a command line:

```sh
read -rsp 'Canary user session token: ' JF_CANARY_TOKEN; echo
export JF_CANARY_TOKEN
python3 tools/verify-ingress.py --url 'https://jellyfin.example.org' --item CANARY_UUID
unset JF_CANARY_TOKEN
```

Use the official HTTPS ingress with valid TLS and the actual configured base
path, if any. This script checks a positive authenticated byte range, then
missing-credential GET and HEAD and a random invalid credential. No token, full
URL or media data is logged. It fails nonzero if the server responds
unexpectedly or is unavailable. Test privately while ingress is held, and
repeat against the public HTTPS path after opening access. The script is a
**canary, not an enforcement mechanism**: Jellyfin may continue serving if a
plugin is missing or fails to load. Arrange a stop/closed-ingress condition on
startup/upgrade until verification succeeds. Keep the affected routes blocked
and roll back if the canary fails.

## Build and test

The official .NET SDK **10.0.403** and official Jellyfin **12.4.0** Linux x86-64
distribution are pinned. The downloader verifies the SDK SHA-512 and Jellyfin
release SHA-256; no external NuGet dependencies or server build are required.
For Linux x86-64 with curl, Python 3, ffmpeg/libx264 and Jellyfin runtime libraries:

```sh
tools/fetch-runtime.sh /absolute/path/to/new-private-runtime
export DOTNET=/absolute/path/to/new-private-runtime/sdk/dotnet
export DOTNET_CLI_HOME=/absolute/path/to/new-private-runtime/dotnet-home
export JF_DISTRIBUTION=/absolute/path/to/new-private-runtime/jellyfin
export TMPDIR=/absolute/path/to/new-private-runtime/scratch
tools/build.sh
(cd dist && sha256sum -c SHA256SUMS)
# Unmodified baseline (real generated local media, no plugin):
unset JF_MEDIA_PLUGIN_ZIP
tests/fixture/with-server.sh python3 tests/fixture/check.py
# Test the actual packaged plugin with the official release:
export JF_MEDIA_PLUGIN_ZIP="$PWD/dist/jellyfin-media-authorization-12.4.0.zip"
JF_FIXTURE_SUBTITLE=1 tests/fixture/with-server.sh python3 tests/fixture/check.py
```

Fixtures use a fresh loopback-only process, disposable generated silent videos,
a generated text cue and temporary accounts. Do not point them at an existing
server. CI builds the plugin twice from clean generated output, verifies the
ZIP digest and runs baseline plus packaged-plugin positive/negative tests before
uploading it. Browser test scripts for Stock Web and Litefin are also included;
see [test evidence and reproduction](tests/README.md).

## Code and archived variants

Start at [ServiceRegistrator.cs](src/Jellyfin.Plugin.MediaAuthorization/ServiceRegistrator.cs)
(native DI and Jellyfin authorization), [MediaInventory.cs](src/Jellyfin.Plugin.MediaAuthorization/MediaInventory.cs)
(the pinned typed endpoint inventory), and [MediaConvention.cs](src/Jellyfin.Plugin.MediaAuthorization/MediaConvention.cs)
(validate version/metadata/selector inventory before adding a named policy).
This plugin runs inside Jellyfin, not a gateway.

- Prior NGINX+njs identity-only gateway, documentation, tests, and exact
  pre-plugin state are preserved on the [nginx branch](https://github.com/zalatnaicsongor/nginx-jellyfin-auth/tree/nginx).
- [Caddy implementation](https://github.com/zalatnaicsongor/nginx-jellyfin-auth/tree/caddy)
  and [strict per-resource gateway](https://github.com/zalatnaicsongor/nginx-jellyfin-auth/tree/strict)
  are preserved independently. Use a gateway if you need additional coverage of
  artwork/third-party routes or a fail-closed ingress independent of plugin
  lifecycle.
