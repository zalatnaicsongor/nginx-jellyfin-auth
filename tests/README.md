# Real Jellyfin acceptance

See the [build and test commands](../README.md#build-and-test). The [local package verification](VERIFICATION.md) records the exact results. The unmodified
baseline reproduces anonymous byte-range access only to a generated silent
fixture. The exact CI package is then loaded into a new disposable server; the
suite verifies native authorization metadata, genuine 128-byte media ranges
and HEAD, subtitle retrieval, TS and fMP4 HLS (including init and segments),
existing public bootstrap and user login/artwork, existing download
authorization, real non-user API key rejection on the added media policy
while existing API routes recognize it, revoked/disabled users, and the
operator canary (including detection of the absent plugin), ordinary native Quick
Connect initiation/approval/exchange, and a negative startup test using a
separate deliberately mismatched inventory. The audio/attachment/live denial checks use dummy synthetic
identifiers; they are not positive native audio, attachment or Live TV tests.

The preceding 75-line research proof from the same mechanisms was verified
on official Jellyfin 12.4.0 with 7 baseline and 37 plugin fixture checks plus
four unmodified Chromium 156.0.8078.159 browser journeys (Stock Web and Litefin
2.12.0, both direct and forced HLS playback/seek). It is historical evidence,
not a substitute for rerunning tests on this production-shaped package.

For optional native browser regression, use Python Playwright, Chromium
headless shell, and optional **official Litefin 2.12.0 plugin archive** SHA-256
`f94f108f534bd361354986e434d763449465e779401e57a0bbf9445c5ce669b4`.
The native fixture wrapper verifies/extracts that exact archive if provided.

```sh
export JF_CHROMIUM=/absolute/path/to/chromium-headless-shell
export JF_LITEFIN_PLUGIN_ZIP=/absolute/path/to/Litefin.Client.Plugin_2.12.0.zip
export JF_MEDIA_PLUGIN_ZIP="$PWD/dist/jellyfin-media-authorization-12.4.0.zip"
export JF_REQUIRE_ART=1
tests/fixture/with-server.sh bash -ec 'python3 tests/browser/stock_web.py; python3 tests/browser/litefin.py'
JF_FIXTURE_FORCE_TRANSCODE=1 tests/fixture/with-server.sh bash -ec 'python3 tests/browser/stock_web.py; python3 tests/browser/litefin.py'
```

No actual user media, browser profile, credentials or production listener
belongs in these tests. They explicitly block browser HTTP/WS to unrelated
origins. CI runs protocol acceptance; browser smoke journeys are optional
manual tests. No physical native devices or Live TV compatibility claim.
