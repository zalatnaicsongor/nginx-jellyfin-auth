/* Canonical credential interpretation for Jellyfin 12.4 identity-only ingress. No IO. */
const tokenRe = /^[a-fA-F0-9]{32}$/;
const idRe =
  /^(?:[a-fA-F0-9]{32}|[a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12})$/;

export function uuid(s) {
  const id =
    typeof s === "string" && idRe.test(s)
      ? s.replace(/-/g, "").toLowerCase()
      : null;
  return id === "00000000000000000000000000000000" ? null : id;
}

export function rawHeader(r, name) {
  const matches = r.rawHeadersIn.filter(
    (header) => header[0].toLowerCase() === name.toLowerCase(),
  );
  if (matches.length > 1) throw Error("duplicate-header");
  return matches.length ? matches[0][1] : null;
}

export function parsePath(uri, normalized) {
  const path = uri.split("?")[0];
  if (
    path.length > 2048 ||
    path !== normalized ||
    !/^\/[a-zA-Z0-9._~+@/-]*$/.test(path) ||
    path.includes("//") ||
    path.split("/").some((s) => s === "." || s === "..")
  )
    throw Error("path");
  return path;
}
// Parse the full query only to identify credential carriers and audited exceptions.
// Leave unrelated repeated parameters untouched on authenticated API forwarding.

export function query(uri) {
  const questionMark = uri.indexOf("?");
  const result = Object.create(null);
  if (questionMark === -1) return result;
  const rawQuery = uri.slice(questionMark + 1);
  if (rawQuery.length > 32768) throw Error("query-size");
  if (!rawQuery) return result;
  const parts = rawQuery.split("&");
  if (parts.length > 128) throw Error("query-count");
  for (const part of parts) {
    if (!part) continue;
    const equals = part.indexOf("="),
      rawKey = equals < 0 ? part : part.slice(0, equals);
    const key = decodeURIComponent(rawKey.replace(/\+/g, " ")).toLowerCase();
    if (!key || /[\u0000-\u001f\u007f]/.test(key)) throw Error("query-key");
    const value = decodeURIComponent(
      equals < 0 ? "" : part.slice(equals + 1).replace(/\+/g, " "),
    );
    if (/[\u0000-\u001f\u007f]/.test(value)) throw Error("query-control");
    if (key === "apikey" || key === "api_key") {
      if (rawKey.toLowerCase() !== key || key in result || equals < 0)
        throw Error("query-credential-ambiguous");
    }
    if (key in result)
      result[key] = Array.isArray(result[key])
        ? [...result[key], value]
        : [result[key], value];
    else result[key] = value;
  }
  return result;
}
const placeholder = (s) => s === "" || s === "null" || s === "undefined";

export function parseAuth(header, publicBootstrap = false) {
  if (header === null) return { token: null, canonical: null };
  if (header.length > 8192) throw Error("auth-size");
  const prefix = /^MediaBrowser /i.exec(header);
  if (!prefix) throw Error("auth-scheme");
  const params = Object.create(null);
  let cursor = prefix[0].length;
  while (cursor < header.length) {
    const match =
      /^\s*(Client|Device|DeviceId|Version|Token)="([^"\\\r\n\u0000-\u001f\u007f]*)"\s*(,|$)/.exec(
        header.slice(cursor),
      );
    if (!match || match[1] in params) throw Error("auth-ambiguous");
    params[match[1]] = match[2];
    cursor += match[0].length;
    if (match[3] && cursor === header.length) throw Error("auth-trailing");
  }
  if (!Object.keys(params).length) throw Error("auth-empty");
  // Jellyfin URL-decodes parameter values. Only literal opaque 32-hex user tokens are supported.
  if ("Token" in params && !tokenRe.test(params.Token)) {
    if (!publicBootstrap || !placeholder(params.Token))
      throw Error("auth-token");
    delete params.Token; // observed Stock Web placeholder is not a real credential
  }
  const keys = Object.keys(params);
  return {
    token: params.Token || null,
    canonical: keys.length
      ? "MediaBrowser " +
        keys.map((name) => name + '="' + params[name] + '"').join(", ")
      : null,
  };
}

export function credential(r, args, publicBootstrap = false) {
  const original = rawHeader(r, "authorization");
  const parsed = parseAuth(original, publicBootstrap);
  const headerToken = parsed.token;
  let queryToken = args.apikey;
  let stripQuery = false;
  if (queryToken !== undefined && !tokenRe.test(queryToken)) {
    if (!publicBootstrap || !placeholder(queryToken))
      throw Error("query-token");
    stripQuery = true;
    queryToken = undefined;
  }
  if ("api_key" in args) throw Error("legacy-query");
  if (headerToken && queryToken && headerToken !== queryToken)
    throw Error("conflicting-token");
  const token = headerToken || queryToken || null;
  // A legacy header cannot authenticate on its own.
  // Redundant identical legacy X-Emby-Token headers from clients are stripped upstream.
  for (const name of ["x-emby-token", "x-mediabrowser-token"]) {
    const value = rawHeader(r, name);
    if (
      value !== null &&
      (!token || value !== token) &&
      !(publicBootstrap && placeholder(value))
    )
      throw Error("legacy-conflict");
  }
  if (rawHeader(r, "x-emby-authorization") !== null) throw Error("legacy-auth");
  // Always place the checked explicit bearer in Jellyfin's highest-precedence
  // canonical Authorization field, even when originally supplied by query.
  const canonical =
    token && !headerToken
      ? parsed.canonical
        ? parsed.canonical + ', Token="' + token + '"'
        : 'MediaBrowser Token="' + token + '"'
      : parsed.canonical;
  return { token, canonical, stripQuery };
}
export { jsonUnique } from "./json.js";

export function cookie(r) {
  let result = null;
  for (const [name, value] of r.rawHeadersIn)
    if (name.toLowerCase() === "cookie") {
      if (value.length > 8192) throw Error("cookie-size");
      for (const raw of value.split(";")) {
        const pair = raw.trim();
        const equals = pair.indexOf("=");
        if (equals < 0) continue;
        if (pair.slice(0, equals) === "__Host-jfgw") {
          if (result !== null || !/^[a-f0-9]{48}$/.test(pair.slice(equals + 1)))
            throw Error("cookie-ambiguous");
          result = pair.slice(equals + 1);
        }
      }
    }
  return result;
}
