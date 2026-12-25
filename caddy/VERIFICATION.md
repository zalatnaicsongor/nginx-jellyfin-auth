# Caddy candidate verification (original implementation)

For the latest readability-only refactor and its current binary hash, see [refactor verification](../review/caddy-refactor.md). The following records the original implementation, not the current build.

**Linux x86-64 binary:** Caddy v2.11.9, Go 1.26.12, CGO disabled. SHA-256:

```
6c2fc8351b0fb135912a2d4a84676a549bd0b69f5fa709ca6289862163833883
```

A clean export of the committed module rebuilt byte-for-byte identically in a separate path. Go module integrity, gofmt, go vet, normal Go tests and race-enabled Go tests passed. The native `http.handlers.jellyfin_gate` module is present. The example Caddyfile adapted successfully; it is not an installed configuration. The Dockerfile is pinned by digest, but no Docker build/runtime result is claimed.

**Verified with disposable trusted TLS and Jellyfin 12.4.0:**

- 47 fixture assertions including real user-token playback and real non-user API key denial, disabled/revoked sessions, password login, byte ranges, HEAD, artwork-cookie restrictions and credential-free gateway logs.
- Quick Connect initiation, polling, user-authenticated approval and exchange; authenticated WebSocket upgrade vs missing/invalid credential rejection.
- Exact trusted connector and forwarded identity handling, generic authenticated native requests, expiry and oracle outage. A successful ranged media request produced one fresh identity probe and one origin data request, without additional item lookups.
- Chromium headless 156.0.8078.159 with trusted fixture CA: unmodified stock Jellyfin Web, Moonfin 3.2.0 and Litefin 2.12.0. All three direct-play journeys and all three forced-HLS playback/seek journeys passed.
- Separate local transport checks: an interrupted response did not put the fixture's query bearer in the native proxy warning log. Informational response fields and late trailers were stripped while preserving the normal response body and private cache policy.

See the [acceptance and browser reproduction guide](../tests/CADDY.md). These are tests of the particular pinned software and synthetic media, not a production deployment, security proof of Jellyfin, or physical native-device compatibility certification. Requests already admitted can continue after revocation; stolen currently valid bearers can be replayed.
