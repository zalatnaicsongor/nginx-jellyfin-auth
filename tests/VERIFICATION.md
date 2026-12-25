# Native package verification

Local candidate on official Jellyfin 12.4.0 Linux x86-64, .NET SDK 10.0.403
(.NET 10.0.14), December 25, 2026. All tests used generated silent visual media
and disposable accounts on an isolated loopback-only process.

- Clean rebuilt plugin ZIP matched the earlier compiled ZIP byte-for-byte.
  ZIP SHA-256 `0e673215d132c64084fa04e57f9b859472f80c2c12c4faab00f18d16e91d53c4`.
  DLL SHA-256 `008c384e74ab9c83b0d6fa9a85f4f53a22f8a15929ff1e58e206e52809073638`.
- **8 baseline checks passed.** Anonymous range returned exact generated
  fixture bytes; the operator canary explicitly detected the absent plugin.
- **41 packaged-plugin checks passed**, including native startup logging the
  11 actions and 16 exact method-route selectors, anonymous denial on every
  selector, real current-user ranges/HEAD and generated subtitle bytes,
  existing native public artwork/static/login/discovery, existing protected
  download, genuine native TS and fMP4 HLS parts/init, invalid/revoked/disabled
  accounts, real non-user API key denial only on new media policy, unchanged
  existing system API key access, and positive/negative ingress canary.
- Real Quick Connect initiation, pending poll, authenticated approval, poll,
  exchange, new user identity and media range passed; unapproved, unknown
  and anonymously approved requests did not mint sessions.
- A separate build deliberately changing one audited selector **failed startup**
  with the expected inventory guard error and no live listener. This does not
  remove the missing/disabled-plugin caveat.
- Independent source review found no blocking fault; its recommendation to
  explicitly exercise every anonymous HEAD selector was implemented/tested.
- The research precursor's four actual browser flows (Stock Web and Litefin,
  both direct and forced-HLS playback/seek) are historical evidence; see
  [tests](README.md) for reproduction. Local protocol acceptance is not a
  claim of physical native device or Live TV compatibility.

The CI workflow rebuilds, compares bytes and reruns acceptance in the pinned
Debian 13 container before artifact upload. No production service was accessed.
