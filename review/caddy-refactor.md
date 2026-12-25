# Caddy readability refactor

The behavior of the published Caddy implementation at `d51771547ea2d254ffb1b1009b381cca68891beb` is the contract. This change refactors structure, not the authentication policy, public route inventory, Caddyfile syntax, dependencies or streaming implementation.

## Smaller functions

Measured by parsing each non-test Go file using `go/parser` and counting declaration start through closing brace, including blank lines/comments within the function. Caddy's trivial command entry point is excluded.

| Before | Physical lines before | After |
|---|---:|---|
| `Provision` | 88 | 21, plus independent configuration, transport and asset setup functions |
| `parseCredentials` | 73 | 15, orchestration of header parsing, query merge and legacy-header validation |
| `ServeHTTP` | 67 | 16, with a separate 18-line request pipeline |
| `assets.mount` | 61 | 23, distinct root opening/indexing/redirect registration |
| `authorize` | 59 | 11, separate public decision and private/artwork verification |
| `RoundTrip` | 49 | 16, explicit outgoing request and response-filter boundary |
| `assets.serve` | 47 | 16 for lookup/redirect, 21 for file serving |
| `UnmarshalCaddyfile` | 45 | 20, with option mapping separate |

- Maximum function size: **88 → 29 lines**. Functions over 35 lines: **8 → 0**.
- Declaration count: 38 → 85; average size: 22.71 → 12.87 lines. These are small, separately named steps rather than a code-golf reduction in total source.
- Private admission has a single `verifyUser` function seam. Tests can count identity checks and verify the exact authority without starting Caddy or a Jellyfin server. Cookie plans are calculated independently and applied only after a successful origin response.
- Existing Go unit tests retained; additional focused tests exercise classification, fresh identity lookup/no fallback, cookie transitions, Caddyfile configuration, request sanitization before native Caddy, and upload limit enforcement.

## Regression evidence

An independent reviewer compared the baseline and frozen candidate against 27,981 generated synthetic cases: 16,221 parser, route, canonical-forwarding, entry, identity and cookie-input cases, and 11,760 actual authorization calls with a synthetic loopback identity oracle, comparing status, canonical forwarding, exact number of identity lookups and cookie-update decisions. All matched. Configuration and static-file trust boundaries were also independently reviewed; invalid configuration may report a different initial error when multiple independent fields are invalid, but still fails closed.

Refactored binary: Caddy 2.11.9, Go 1.26.12, Linux x86-64, static CGO-free build.

```
SHA256 7be5a30a0eca375ba1e4ca7d93534839e033656ae125a32874ca97637a41c1f6
```

A clean export in a different directory rebuilt identically byte for byte. Go tests (including race detector), gofmt and go vet passed. The example Caddyfile successfully adapted. The same pinned packages and fixtures are used as in the original implementation.

See the [independent acceptance record](caddy-refactor-acceptance.md) and [test procedure](../tests/CADDY.md). No production endpoint, configuration or household account was accessed. The trust/replay limits remain unchanged.
