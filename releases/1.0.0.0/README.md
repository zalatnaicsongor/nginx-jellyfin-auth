# Media Authorization 1.0.0.0

Catalog archive of the exact plugin DLL and meta.json from the [successful CI run 51711392629](https://github.com/zalatnaicsongor/nginx-jellyfin-auth/actions/runs/51711392629) at source commit `e8f089c58c8c0e007b7c33914b71e1fa54e8ff78`. The manual installation ZIP wrapper directory was removed because Jellyfin's catalog installer creates the version directory itself. No compiled DLL or metadata byte changed.

- Target: Jellyfin 12.4.0.0 (exact version guard)
- Tested CI artifact SHA-256: `43ddd2d517fb02d2227310540f63782ef14f1b706732de252a951de03ac9f559`
- CI manual ZIP SHA-256: `fdbffcf97d9d15c8e65d673b9ec09c834b41e4fefa8e9ebca39aff41cf1df4f2`
- Catalog ZIP SHA-256: `38f2cb011222a73e2c4d0900a1ad1fe04dfbc1e5f7e2f69ea67389fb0238ca61`
- Catalog ZIP MD5 (Jellyfin manifest field): `a8e5598597ce1457f7b8c54c9cb6abe2`
- DLL SHA-256: `2224b6c81ee5c72f494be582569d52584a90a66c9aeb92792d567b537313b0b1`

This plugin is VOD-only and can fail open if absent or disabled. Follow the [security guardrails](../../SECURITY.md) before opening ingress. Do not rely on catalog compatibility filtering as an upper-version bound.
