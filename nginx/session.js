/** Optional, short-lived, opaque same-origin browser session for artwork only. */
import crypto from "crypto";
import settings from "./settings.js";
import { cookie, rawHeader, uuid } from "./request.js";

export const tokenDigest = (value) =>
  crypto.createHash("sha256").update(value).digest("hex");

export function sameOrigin(r) {
  // Browser headers alone are never authentication.
  try {
    if (rawHeader(r, "Sec-Fetch-Site") !== "same-origin") return false;
    const origin = rawHeader(r, "Origin");
    if (origin !== null && origin !== settings.publicOrigin) return false;
    return ["cors", "same-origin", "no-cors", "navigate"].includes(
      rawHeader(r, "Sec-Fetch-Mode"),
    );
  } catch {
    return false;
  }
}

export function readBrowserSession(r) {
  let id = null;
  if (settings.cookies) {
    try {
      id = cookie(r);
      if (id) {
        const raw = ngx.shared.browser.get(tokenDigest(id));
        if (typeof raw === "string") {
          const state = JSON.parse(raw);
          if (
            state &&
            typeof state.token === "string" &&
            uuid(state.id) === state.id &&
            tokenDigest(state.token) === state.digest
          )
            return { id, state };
        }
      }
    } catch {
      // Malformed or duplicate cookies never confer authority.
    }
  }
  return { id, state: null };
}

export function updateBrowserSession(
  r,
  identity,
  previous,
  usingCookie,
  loggingOut,
) {
  if (loggingOut) {
    if (sameOrigin(r) && previous.id)
      r.variables.jfg_cookie_delete = previous.id;
    return;
  }
  if (usingCookie) return;
  if (
    previous.state &&
    previous.state.digest !== identity.digest &&
    sameOrigin(r)
  ) {
    r.variables.jfg_cookie_delete = previous.id;
  }
  if (
    !settings.cookies ||
    !sameOrigin(r) ||
    !["GET", "HEAD"].includes(r.method)
  )
    return;
  if (
    previous.id &&
    previous.state?.id === identity.id &&
    previous.state.digest === identity.digest
  )
    return;
  // Private to this request. The response filter issues the cookie only on success.
  r.variables.jfg_cookie_candidate = JSON.stringify(identity);
}

function appendCookie(r, value) {
  const prior = r.headersOut["Set-Cookie"];
  const values =
    prior === undefined ? [] : Array.isArray(prior) ? prior : [prior];
  r.headersOut["Set-Cookie"] = [...values, value];
}

export function headers(r) {
  if (r.status < 200 || r.status >= 300) return;
  try {
    const old = r.variables.jfg_cookie_delete;
    if (old) {
      ngx.shared.browser.delete(tokenDigest(old));
      appendCookie(
        r,
        "__Host-jfgw=; Path=/; Secure; HttpOnly; SameSite=Strict; Max-Age=0",
      );
    }
    const candidate = r.variables.jfg_cookie_candidate;
    if (candidate) {
      const id = Buffer.from(
        globalThis.crypto.getRandomValues(new Uint8Array(24)),
      ).toString("hex");
      if (
        ngx.shared.browser.add(
          tokenDigest(id),
          candidate,
          settings.cookieTTL * 1000,
        )
      ) {
        appendCookie(
          r,
          `__Host-jfgw=${id}; Path=/; Secure; HttpOnly; SameSite=Strict; Max-Age=${settings.cookieTTL}`,
        );
      }
    }
  } catch {
    // If state cannot be stored, issue no new browser authorization.
  }
}
