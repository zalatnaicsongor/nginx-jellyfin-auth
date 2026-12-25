# Caddy Jellyfin authentication gateway

Block anonymous downloads of known Jellyfin URLs without adding another login in front of the household. Unmodified Jellyfin Web, Moonfin and Litefin clients use their normal user credentials. This branch builds a native Go module into **Caddy v2.11.9**. It does not modify Jellyfin, rewrite playlists, or add a sidecar.

Every nonpublic request gets one fresh `GET /Users/Me` against your private Jellyfin server. No user identity means no media, even with a known item ID. A valid service API key is not a user session. Exact bootstrap/login routes and verified static files are the only anonymous exceptions. Optional same-origin cookies cover artwork reads, not media or generic APIs.

**Scope:** all authenticated household users are trusted. A copied URL that includes a live user token still authorizes the holder. Don't use this as DRM or a substitute for account-level authorization.

- [Build and configure the Caddy gateway](caddy/README.md) · [example Caddyfile](caddy/Caddyfile.example)
- [Verified binary and test results](caddy/VERIFICATION.md) · [full acceptance record](review/caddy-acceptance.md) · [reproduce the tests](tests/CADDY.md)
- [Local Caddy vs NGINX benchmark](benchmarks/CADDY.md)

The NGINX implementation and its history are retained for comparison: [NGINX baseline documentation](NGINX_BASELINE.md). No running service is switched by checking out this branch.
