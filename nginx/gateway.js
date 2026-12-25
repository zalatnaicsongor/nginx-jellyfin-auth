/** NGINX access-phase policy. NGINX, not JavaScript, forwards the response body. */
import settings from "./settings.js";
import { publicRoute, cookieArtwork } from "./routes.js";
import { rawHeader, parsePath, query, credential } from "./request.js";
import { currentUser } from "./identity.js";
import {
  readBrowserSession,
  sameOrigin,
  tokenDigest,
  updateBrowserSession,
  headers,
} from "./session.js";

function trustedIngress(r) {
  if (r.variables.host !== settings.host || r.variables.jfg_peer_ok !== "1") {
    return false;
  }
  if (settings.trustedProxy) {
    // Don't accidentally use the connector's LAN address as the client identity.
    const client = rawHeader(r, "CF-Connecting-IP");
    if (
      !client ||
      client !== r.variables.remote_addr ||
      client === r.variables.realip_remote_addr
    ) {
      return false;
    }
  }
  const host = rawHeader(r, "host");
  return (
    host === settings.authority ||
    (settings.publicOrigin.startsWith("https://") &&
      host === settings.host + ":443")
  );
}

function canonicalPath(target, normalized) {
  try {
    return parsePath(target, normalized);
  } catch {
    // No public exception or artwork cookie for an unusual path. With an explicit
    // validated token it remains Jellyfin's job to decide whether the route exists.
    return null;
  }
}

function allowBootstrap(r, target, kind, credentials, previous) {
  if (credentials.stripQuery) {
    // The audited web clients may send a literal placeholder before login.
    // Preserve other query fields (e.g. splash screen dimensions) byte-for-byte.
    r.variables.args = target
      .slice(target.indexOf("?") + 1)
      .split("&")
      .filter((pair) => pair.split("=")[0].toLowerCase() !== "apikey")
      .join("&");
  }
  if (kind === "login" && sameOrigin(r) && previous.id) {
    r.variables.jfg_cookie_delete = previous.id;
  }
}

async function access(r) {
  try {
    if (!trustedIngress(r)) return r.return(403);
    if (
      ["X-HTTP-Method-Override", "X-Method-Override", "X-HTTP-Method"].some(
        (name) => rawHeader(r, name) !== null,
      )
    )
      return r.return(400);

    const target = r.variables.request_uri;
    if (!target || target.length > 32768 || !target.startsWith("/"))
      return r.return(400);

    const path = canonicalPath(target, r.uri);
    const args = query(target);
    const bootstrap = publicRoute(r.method, path, args);
    const credentials = credential(r, args, Boolean(bootstrap));
    r.variables.jfg_auth = credentials.canonical || "";
    const previous = readBrowserSession(r);
    if (bootstrap)
      return allowBootstrap(r, target, bootstrap, credentials, previous);

    // Explicit credentials always win. Ambient browser credentials only fill the
    // narrow tokenless-artwork gap; never forward the incoming Cookie header.
    let token = credentials.token;
    const usingCookie = !token;
    if (usingCookie) {
      if (
        !settings.cookies ||
        !cookieArtwork(r.method, path, args) ||
        !sameOrigin(r) ||
        !previous.state
      )
        return r.return(401);
      token = previous.state.token;
      r.variables.jfg_auth = `MediaBrowser Token="${token}"`;
    }
    if (!token) return r.return(401);

    const digest = tokenDigest(token);
    const identity = await currentUser(r, token);
    if (identity.error) return r.return(identity.error);
    if (
      usingCookie &&
      (previous.state.id !== identity.id || previous.state.digest !== digest)
    ) {
      return r.return(401);
    }

    const loggingOut =
      r.method === "POST" && path?.toLowerCase() === "/sessions/logout";
    updateBrowserSession(
      r,
      { id: identity.id, digest, token },
      previous,
      usingCookie,
      loggingOut,
    );
    // Allow: no per-item policy, PlaybackInfo processing or decision cache.
  } catch {
    return r.return(403);
  }
}

function staticAccess(r) {
  // Installed ONLY for exact release-manifest file locations.
  try {
    if (!trustedIngress(r) || !["GET", "HEAD"].includes(r.method))
      return r.return(403);
    const raw = r.variables.request_uri.split("?")[0];
    const path = decodeURIComponent(raw);
    if (
      path !== r.uri ||
      raw.length > 4096 ||
      path.includes("\\") ||
      path.includes("//") ||
      /[\u0000-\u001f\u007f]/.test(path) ||
      path.split("/").some((part) => part === "." || part === "..") ||
      /%2f|%5c|%25/i.test(raw)
    )
      return r.return(404);
  } catch {
    return r.return(404);
  }
}

export default { access, headers, staticAccess };
