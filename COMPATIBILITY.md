# Identity-only compatibility evidence

Version scope: Jellyfin 12.4.0, official NGINX 1.30.9 + njs 1.0.3 (QuickJS); stock Jellyfin Web 12.4; Moonfin 3.2.0; Litefin 2.12.0. The source findings in research/ and previous strict-branch results explain credential carriage and tested modes, but are **not independent proof of this branch's every client mode**.

Current identity-only scope: all protected APIs accept an existing verified current-user token, without resource-specific route restrictions. This removes the strict branch's source/job/playlist parameter exclusions. It does not create credentials for clients that omit them, or guarantee existing upstream/transport limitations disappear.

| Area | Expected/verified boundary |
|---|---|
| Ordinary username/password login | Verified exact public bootstrap and login; same unchanged user credentials. |
| QuickConnect | Exact original public initiate, secret polling and exchange, current-user approve. Real disposable trusted-TLS fixture tested initiate, pending poll, authorized approval, approved poll, exchange, current-user match and media 206; unknown/unapproved and anonymous approval denied. |
| Stock Web | Runtime passed browser direct and forced-HLS playback and seek, public branding placeholder handled; same-origin artwork cookie. |
| Litefin Web | Runtime passed browser direct and forced-HLS playback and seek from immutable exact same-origin release assets, including required COOP/COEP. Authenticated dynamic plugin routes are not public. |
| Moonfin Web | Runtime passed browser direct and forced-HLS playback and seek from same-origin pinned static mount; normal client playback credentials. |
| HLS | Pass original query/header bearer and all upstream-selected metadata unchanged. Real branch test of TS/fMP4 chains passed. All three actual web clients passed forced HLS (decoded playback and seek), in addition to the three direct-play journeys, with Chromium 156.0.8078.159, Playwright 1.62.0 and trusted fixture TLS. No extra response-body filter. |
| Native/TV/mixed engines | Source audits show current user credentials passed by multiple backends. Device testing unavailable unless specifically reported. Tokenless native artwork/child requests without a credential remain denied. |
| Legacy-only credentials or API keys | Not the verified/current user profile; no exemption for server API keys or mere presence of ApiKey (actual server-level key denied in header and query). |
| Cookie-only generic/media/unsafe/external requests | Denied by design; cookie is only same-origin read-only artwork convenience. |
| Dynamic remote-source redirects, external origins | Unexpected redirects denied rather than risk forwarding credentials to a foreign origin. Local normal transport remains unchanged. |

See [research](RESEARCH.md) for exact upstream source versions and browser fixture methodology. Review actual test outputs before deploying to the household's devices; no promise of currently untested platforms.

**Executed real fixture checks:** 47 TLS assertions (including real non-user API key, enabled/disabled/revoked current-user checks, normal login, cookie scope, byte ranges/HEAD and logs), QuickConnect, real authenticated WebSocket upgrade with anonymous/fake denial, TS/fMP4 chains, three direct and three forced-HLS browser journeys, and >1 MiB generic authenticated native request-body pass-through. Browser packages use the pinned release checksums and disposable CA. No production or physical device test. See [test commands](tests/README.md) and [independent review](review/identity-only-review.md).
