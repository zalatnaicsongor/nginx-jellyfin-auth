# Threat model — anonymous denial for trusted family accounts

## Protect against

An anonymous visitor who knows the URI of a private Jellyfin video, audio, image or other resource cannot obtain that resource without a current Jellyfin user credential. Expired/revoked/disabled accounts and invalid or fabricated tokens likewise cannot admit a new request. An API key-shaped string, arbitrary session ID, device identifier, playback ID or query-key presence is not authentication. Server API keys are *not current users*, and fail this branch's identity check.

## Trust assumptions

Every authenticated Jellyfin user is mutually trusted (owner, girlfriend and sister). This is an edge gate, not a replacement for Jellyfin's resource-level authorization. All ordinary authenticated media/actions/APIs/plugins are forwarded to Jellyfin after identity verification. It is acceptable for an upstream operation that lacks additional own resource policy to return data to another valid household user. This choice is why the strict item/source/session policy remains independently in the archival strict branch.

Trust NGINX's matched njs build and exact private origin, the authenticated transport between cloudflared/NGINX, restricted peer identity and verified immutable public client asset files. Treat callers, arbitrary headers/query strings/cookies and public cache as untrusted. Avoid exposing Jellyfin directly anywhere else.

## Scope limits

- A currently valid bearer included in a known URL is itself a credential, and replay works while valid. This is not protection against token theft, compromised users, plugin bugs, privileged valid user abuse or recording legitimately accessible content.
- Cookie-only authority is scoped to same-origin read-only artwork, not state/API/media requests. Every protected request still has a fresh identity check; no persistent positive cache.
- No mid-connection revalidation on already-admitted streams/WebSockets. Revocation governs subsequent admissions.
- Restrict public paths to exact audited discovery/sign-in operations and static package files. These intentionally reveal public server information and configured public profile/login information, not private library resources. QuickConnect approval remains protected; polling/exchange use Jellyfin's original secret protocol.
- Existing server/Tunnel service terms, TLS, firewall isolation, no public CDN/media caching, secret-safe logging and account management remain required deployment safeguards.

See [ADR 0002](ADR-0002.md) and [SECURITY.md](SECURITY.md).
