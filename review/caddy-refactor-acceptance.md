# Independent compiled acceptance after behavior-preserving Caddy refactor

The production refactor is at ce5d41e, with focused unit tests at f908078829aa3fe8f29944115d4ebee7924db80a. The actual executable was copied to a private fixture runtime, made read/execute-only, and SHA-256 verified before each suite. Tested executable: Linux x86-64 statically linked and stripped, Caddy v2.11.9, custom module http.handlers.jellyfin_gate, 57,921,662 bytes, SHA-256 7be5a30a0eca375ba1e4ca7d93534839e033656ae125a32874ca97637a41c1f6. The current built executable matched that byte-identically again after browser testing. No application source changes were made by the independent tester.

All results use official checksummed Jellyfin Server 12.4.0, ephemeral accounts, generated silent synthetic clips only and no production services or user data. The verified stock Web 12.4, Moonfin 3.2.0 and Litefin 2.12.0 releases ran in Chromium headless shell 156.0.8078.159, Playwright 1.62.0, with a temporary CA explicitly trusted in a new browser profile. No certificate bypass. These are regressions of the named previous identity-only behavior, not a universal proof of Jellyfin internals or native clients.

## Actual browser journeys: six passes, both suites exit 0

| App | Ordinary H.264 playback | Forced FFV1 → actual server HLS |
|---|---|---|
| Stock Web 12.4 | Ordinary login/restoration, two movie posters 200, PlaybackInfo 200, two playing reports 204, 206, decoded moving video and seek/resume; no blocked route observed. | Master/main playlists 200 (2), fMP4 parts 200 (7), two posters 200, two reports 204, login/restoration and decoded video/seek. |
| Litefin 2.12.0 | UI login, PlaybackInfo, video 200/206, moving Movi playhead 1.04 s, keyboard seek jump >3 s, WebCodecs/WASM and cross-origin isolation. | HLS playlists 200 (2), parts 200 (9), advancing Movi playhead 1.19 s, keyboard seek, actual runtime WASM/WebCodecs and cross-origin isolation. |
| Moonfin 3.2.0 | UI login, PlaybackInfo 200, stream 206, actual decoded width 320, resumed at 9.42 s after seeking to 9 s. | Actual playlist and media-part responses 2xx, actual decoded width 320, resumed at 9.41 s after seeking to 9 s. |

## Complete non-browser compiled acceptance: exit 0

- Generic identity: exact 14 public bootstrap operations, static GET/HEAD, nine adjacent negative path/method/query shapes, six authenticated methods, preserved body/duplicate benign query fields/token, native >1 MiB body; exactly one /Users/Me decision and no item lookup. Invalid/non-user/malformed/oversized identity and validation outage fail closed, conflicting/legacy-only/private-placeholder denied, no fixture credential in proxy log.
- Trusted simulated Cloudflare connector: same verified forwarded IP/host for decision and data plane, spoofed caller forwarded headers stripped, missing/invalid/duplicate/peer-as-client denied. Independent ingress/redirect/no-store and off-origin redirect refusal passed.
- Real origin control cases for two synthetic user roles passed (21 checks). Real TLS **47 checks passed**, including actual valid server API key rejected as non-user in header and query, media/ranges, current users/disabled/revoked sessions, download and ordinary upstream metadata policy, opaque secure same-origin artwork cookie fallback restricted to read-only assets. No fixture token in proxy log sinks.
- Genuine Quick Connect protocol completed and real new user session accessed media (206); unapproved/unknown/anonymous authorize denied. Actual WebSocket upgrade returned 101 with correct accept; absent and invalid user token denied.
- Actual cookie expiry while underlying bearer remains valid, and validation outage (healthy media origin received zero requests).
- Real TS and fMP4 master/variant/part and fMP4 init; missing/invalid bearer denied and authenticated cleanup 204. Independent identity/report/ping/two-cookie/log checks passed. Indexed SRT and generated VTT expected cue and bytes equal local origin; TS and fMP4 both six listed segments, sequential 45+45=90 decoded frames, seek to final 45, sampled same-rendition payload/init equal origin, replay equal.

- Native direct transfer: exact 18,350,197-byte synthetic full GET 200, HEAD 200, suffix 113 bytes 206, open-ended 563 bytes 206, ranged HEAD 206, unsatisfiable range 416, Last-Modified 304, matching If-Range 206, stale If-Range 200, abort and reconnection/resumption verify exact next 65,536 bytes.

**Disposition:** the same real acceptance runner completed with exit 0, and both actual browser suites completed exit 0 on the stated immutable refactor artifact. The named previous identity-only behaviors still pass. This is not a change to the trusted-household security model or a promise of universal native clients. No hosted CI dispatch, production changes or remote pushes by this reviewer.
