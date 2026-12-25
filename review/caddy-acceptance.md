# Independent compiled Caddy acceptance

Final evaluated binary: Caddy 2.11.9, custom module http.handlers.jellyfin_gate, Linux x86-64 statically linked and stripped, 57,909,374 bytes, SHA-256 6c2fc8351b0fb135912a2d4a84676a549bd0b69f5fa709ca6289862163833883. Compiled with pinned Go 1.26.12 and the native Caddy reverse_proxy data path (not a separate Go sidecar). Actual runtime version and module registration checked. Go unit tests including the informational/trailer hardening, go vet and race were additionally reported passing by the implementation author. All tests below were independently run against the actual compiled binary in fresh disposable TLS fixtures.

The tests use checksum-verified Jellyfin Server 12.4.0, ephemeral accounts, generated silent synthetic clips only and no user data. The real browser journeys used untouched stock Jellyfin Web 12.4, verified Moonfin 3.2.0 and Litefin 2.12.0 releases, Chromium headless shell 156.0.8078.159, Playwright 1.62.0, an ephemeral test CA explicitly trusted by a fresh browser profile. No certificate bypass, production/tunnel access, real media or accounts.

## Final actual browser outcomes

All six browser journeys on the hardened binary passed; both direct and forced-HLS three-client processes exited zero.

| App | Ordinary H.264 playback | Forced FFV1 → actual server HLS |
|---|---|---|
| Stock Web | Ordinary login/restoration, two movie posters 200, PlaybackInfo 200, two playing reports 204, 206, decoded moving video and seek/resume; no blocked route observed. | Master/main playlists 200 (2), fMP4 parts 200 (7), two posters 200, two reports 204, login/restoration and decoded video/seek. |
| Litefin 2.12.0 | UI login, PlaybackInfo, video 200/206, moving Movi playhead 1.17 s, keyboard seek jump >3 s, WebCodecs/WASM and cross-origin isolation. | HLS playlists 200 (2), parts 200 (9), advancing Movi playhead 1.23 s, keyboard seek, actual runtime WASM/WebCodecs and cross-origin isolation. |
| Moonfin 3.2.0 | UI login, PlaybackInfo 200, stream 206, actual decoded width 320, resumed at 9.38 s after seeking to 9 s. | Actual playlist and media-part responses 2xx, actual decoded width 320, resumed at 9.28 s after seeking to 9 s. |

The initial native reverse_proxy build also passed named core identity tests and observed Stock/Litefin browser journeys, but execution connection was briefly interrupted and remaining process handles lost. All relevant observations were repeated and collected for the final hardened binary, so that interruption leaves no missing final acceptance result. Browser diagnostic callback teardown was made safe without weakening playback/seek checks.

## Final native compiled acceptance suite

Command tests/fixture/run-caddy-acceptance.sh completed exit 0:
- Generic default-protected fixture: exact 14 bootstrap method/path/query shapes (including Quick Connect), exact static GET/HEAD, nine adjacent wrong method/path/query negative cases, six authenticated methods, preserved duplicate benign query fields, body and token, native >1 MiB body; exactly one /Users/Me decision and no item lookup for ordinary protected operations. Unknown/disabled/service/non-user, outage, malformed and oversized decisions fail closed and forward zero data-plane requests, conflict/legacy-only/private placeholder denied and no fixture credentials in proxy log sinks.
- Trusted simulated connector: same verified forwarded IP/host for decision and data plane, spoofed caller forwarded headers stripped, missing/invalid/duplicate/peer-as-client denied. Independent local authority/redirect/control headers, no-store and off-origin redirect refusal passed.
- Real origin control cases for two synthetic user roles passed. **All 47 real TLS/Jellyfin assertions** including exact media bytes/HEAD, real service-level API key accepted at ordinary origin but /Users/Me rejects it (400 via both forms), then gateway rejects it via both forms, explicit conflicts, current users, disabled and revoked sessions, ordinary Jellyfin item metadata/download policy, artwork cookie and flags, expiry, state-changing/cross-origin/invalid-token cookie negative conditions. No bearer/opaque cookie found in fixture gateway logs.
- Genuine Quick Connect complete protocol including approved user-matching new session and 206; unapproved, unknown and unauthenticated authorize denied. Real valid-user WebSocket 101 with correct Sec-WebSocket-Accept; missing/invalid credential denied.
- Real cookie expiry while underlying bearer still valid. Decision outage: available media origin received zero requests.
- Actual TS and fMP4 master/variant/part and fMP4 init, missing/invalid token denied, ordinary authenticated cleanup 204. No per-resource/job ownership decision was added.
- Independent canonical identity, conflicting principals, ordinary authenticated reports/ping, separate user cookies, no log token/cookie. Indexed SRT and generated VTT expected cue and bytes equal local origin. For both TS/fMP4: six listed segments, sequential 45+45=90 decoded frames, seek to final 45, same-rendition sampled media/init bytes equal origin, replay equal.
- Native direct transfer: exact 18,350,197-byte synthetic full GET 200, HEAD 200, suffix 113 bytes 206, open-ended 563 bytes 206, ranged HEAD 206, unsatisfiable range 416, Last-Modified 304, matching If-Range 206, stale If-Range 200, abort and reconnection/resumption verify exact next 65,536 bytes.

CI YAML has parsed and all referenced test paths exist. The workflow builds from the pinned Go toolchain and runs module unit/formatter/vet plus compiled Caddy acceptance in disposable Debian 13. Browser tests remain manual; no hosted CI dispatch. See [CADDY test reproduction](../tests/CADDY.md) and [matched TLS benchmark](../benchmarks/CADDY.md).

## Scope

This is **identity-only**, not a tenant/per-library isolation layer. A validated household user's authenticated resource/API operations remain Jellyfin's responsibility. The two ordinary upstream policy examples do not establish comprehensive enforcement across all resource routes. Exact public and cookie helper scopes are validated, but native mobile/TV, Safari native HLS, cast/receiver, arbitrary plugins, all media codecs, live TV, tunnel deployment and production capacity remain outside these tests. No production service or remote GitHub operation was performed by the test author.
