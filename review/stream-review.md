# Independent stream and compatibility review

**Scope and result:** Positive local transport and source checks, 2026-12-24 UTC. Jellyfin Server 12.4.0, NGINX 1.30.9 with njs 1.0.3/QuickJS, ffprobe 7.1.6. I was independent of the gateway and policy authors, used a newly seeded non-admin fixture with silent synthetic footage and verified loopback TLS, and made no production or external requests. This is a pass for the named operations, not general Jellyfin, native-client or production certification.

**Reviewed version:** local base commit `37968f5` plus in-progress implementation; exact post-fix gateway/policy SHA256 prefixes `6932f9bd29eb` and `a04263b6e31a`; final subtitle and HLS recheck used policy `7d6125715f2d`. Reviewed the native proxy directives, PlaybackInfo-only body observer, per-request user/item checks and server-issued HLS binding. Ordinary media, playlists, subtitles and downloads have **no JavaScript body filter**. Proxy buffering and cache are off, upstream content encoding is disabled, and representation validators/ranges are forwarded. No HLS rewrite is performed. Supported local VOD master/variant/segment requests require a matching server-issued item, source, session, user and credential plus current applicable permissions. No external redirect is followed by the gateway. A running transfer is not continuously reauthorized: each *next request* is checked.

## What I actually ran

| Local test | Observed outcome |
|---|---|
| `tests/integration/hls.py` | Real server-issued TS and fMP4 master and variant, first segment, fMP4 init; accepted for owning fixture session and denied without that credential or for other fixture user. |
| [Independent HLS decoding](verify-stream.py) | Both TS and fMP4 returned six segments. First two decoded 60 + 30 = 90 H.264 frames, file-end seek decoded 30 frames, and a fresh connection replayed segment zero unchanged. Sampled first, second, final and replayed segments, and fMP4 init, compared byte-for-byte against the authenticated fixture origin's **same rendition**. This passed again after the capture and exact-route fixes. |
| Text subtitle (actual local sidecar) | With `JF_FIXTURE_SUBTITLE=1`, the server indexed an external English SRT. The gateway served both the SRT and its generated WebVTT with an explicit start time to the authorized user; both contained the expected cue and matched the origin byte-for-byte. Both HLS container tests passed again with that fixture (45 + 45 = 90 frames; final seek 45). This is transport, not visual subtitle rendering. |
| [Independent direct transfer](verify-transfer.py) | Entire 18,350,197-byte synthetic AVC file matched disk and authenticated origin; full GET 200, HEAD 200 and empty with correct length, suffix 113 bytes 206, open-ended 563 bytes 206, ranged HEAD 206 with empty body, unsatisfiable range 416. Last-Modified conditional returned 304; matching/stale If-Range produced 206/200. Aborted after 65,536 bytes; new connection returned the correct next 65,536 with 206. The origin did not emit an ETag, so no runtime ETag claim. |
| `node tests/unit/policy.mjs` | Predicate, binding and exact media-extension separator cases passed after correction. |
| Invalid temp parent for `with-server.sh` | Immediate nonzero exit; no mkdir/cleanup after the invalid parent. |

The tests use the documented fixture only, do not log bearer-bearing URIs/headers, and require no existing server credentials. Reproduce independently with the three pinned runtime paths from [test setup](../tests/README.md):

```sh
JF_FIXTURE_SUBTITLE=1 JF_TEST_TLS=1 tests/fixture/with-server.sh tests/fixture/with-gateway.sh python3 review/verify-stream.py
JF_TEST_TLS=1 JF_BENCH_MEDIA=1 tests/fixture/with-server.sh tests/fixture/with-gateway.sh python3 review/verify-transfer.py
```

## Findings and closure

- **STR-01, medium, fixed.** Earlier `nginx/gateway.js:playbackBody` copied the complete prefix on each chunk and assigned the result into an NGINX request variable. A 512 KiB logical length limit alone didn't linearly bound repeated copying or request-pool allocations. The corrected observer checks the 512 KiB length, 64 chunks and 2 MiB aggregate prefix-work budget **before** concatenating; loss of metadata capture means no HLS association is issued, while original response bytes still pass. It also checks a declared final length before binding. Two MiB is a work-accounting limit, **not** a measured limit on total process RSS. Source re-reviewed; ordinary real HLS rechecked and decoded. Boundary-specific fixture: [capture tests](../tests/integration/capture_bounds.py).
- **STR-02, medium, fixed.** File-extension separators in dynamically constructed regex strings in `nginx/policy.js:classify` were not literal periods. Authors replaced them with `[.]` in direct-stream, HLS, trickplay and subtitle families. I verified the corrected source and reran the unit cases; normal HLS decode still works. This was a gateway grammar mismatch, not a finding about Jellyfin itself.
- **STR-03, medium, fixed.** With a read-only temporary filesystem, `tests/fixture/with-server.sh` masked a failed mktemp with an export assignment and attempted to make top-level directories. My initial read-only run made no changes. The fixed script validates the canonical parent and new private owned directory **before** mkdir/trap installation. I reran an invalid-parent invocation and actual disposable fixture.

No outstanding high/critical issue in this scoped review. [Compatibility matrix](../COMPATIBILITY.md) independently distinguishes actual complete-client runs from source-only or unsupported cases. The transport tests do **not** establish native Safari HLS, external receiver behavior, audio/alternate rendition switching, live content, adaptive bitrate changes, subtitle rendering, multirange, HTTP/3/CDN behavior, prompt upstream encoder shutdown on client cancellation, or memory guarantees for many simultaneous slow clients. A secure gateway can intentionally refuse a format and still be incompatible with that playback mode. For the media fixture the server already issued credential-bearing child URLs; do not generalize this to arbitrary HLS playlists.
