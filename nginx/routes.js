/* Only exceptions to global user authentication in the v12.4 identity-only profile.
   These functions receive a canonical raw path that exactly matches NGINX's URI. */
const readPublic = new Set([
  "/system/info/public",
  "/system/ping",
  "/getutctime",
  "/users/public",
  "/quickconnect/enabled",
  "/branding/configuration",
  "/branding/css",
  "/branding/css.css",
  "/branding/splashscreen",
]);
const guid = "(?:[0-9a-f]{32}|[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})";
const itemArt = new RegExp(
  "^/items/" +
    guid +
    "/images/(?:primary|art|backdrop|banner|logo|thumb|disc|box|boxrear|screenshot|menu|chapter|profile)(?:/[0-9]{1,8})?$",
  "i",
);
const userArt = new RegExp(
  "^/users/" + guid + "/images/(?:primary|profile)(?:/0)?$",
  "i",
);
const imageKeys = new Set([
  "apikey",
  "width",
  "height",
  "maxwidth",
  "maxheight",
  "fillwidth",
  "fillheight",
  "quality",
  "blur",
  "unplayedcount",
  "imageindex",
  "percentplayed",
  "tag",
  "backgroundcolor",
  "foregroundlayer",
  "format",
]);
export function publicRoute(method, path, args) {
  if (!path) return null;
  const p = path.toLowerCase();
  // Public, version-audited endpoints. Query cannot select a different action.
  // Splashscreen sizing is the only non-credential bootstrap parameter supported.
  const keys = Object.keys(args);
  const safeQuery = keys.every(
    (k) =>
      k === "apikey" ||
      (p === "/branding/splashscreen" && imageKeys.has(k)) ||
      (p === "/quickconnect/connect" && k === "secret"),
  );
  if (!safeQuery) return null;
  if (
    method === "POST" &&
    (p === "/users/authenticatebyname" ||
      p === "/users/authenticatewithquickconnect")
  )
    return "login";
  if (method === "POST" && p === "/quickconnect/initiate") return "bootstrap";
  if (
    method === "GET" &&
    p === "/quickconnect/connect" &&
    typeof args.secret === "string" &&
    /^[0-9a-f]{64}$/i.test(args.secret)
  )
    return "bootstrap";
  if (
    (method === "GET" && readPublic.has(p)) ||
    (method === "POST" && p === "/system/ping")
  )
    return "bootstrap";
  return null;
}
export function cookieArtwork(method, path, args) {
  if (!path || !["GET", "HEAD"].includes(method)) return false;
  // Do not make a cookie a generic API credential. Leave media/playlist requests
  // and every state-changing action to explicit Jellyfin user tokens.
  return (
    Object.keys(args).every(
      (k) => imageKeys.has(k) && typeof args[k] === "string",
    ) &&
    (itemArt.test(path) ||
      userArt.test(path) ||
      path.toLowerCase() === "/userimage")
  );
}
