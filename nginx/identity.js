/** Resolve one current user; unknown/untrusted upstream responses fail closed. */
import settings from "./settings.js";
import { jsonUnique, uuid } from "./request.js";

export async function currentUser(r, token) {
  try {
    const response = await ngx.fetch(settings.origin + "/Users/Me", {
      method: "GET",
      verify: true,
      max_response_body_size: settings.metadataCap,
      headers: {
        Authorization: `MediaBrowser Token="${token}"`,
        Host: settings.authority,
        "X-Forwarded-For": r.variables.remote_addr,
        "X-Forwarded-Proto": settings.externalScheme,
        "X-Forwarded-Host": settings.authority,
        "X-Forwarded-Port": String(settings.externalPort),
        Accept: "application/json",
        "Accept-Encoding": "identity",
      },
    });

    if ([400, 401, 403, 404].includes(response.status)) return { error: 401 };
    const contentType = response.headers.get("Content-Type");
    const encoding = response.headers.get("Content-Encoding");
    if (
      response.status !== 200 ||
      typeof contentType !== "string" ||
      !/^application\/json(?:\s*;\s*charset\s*=\s*utf-8)?$/i.test(
        contentType,
      ) ||
      (encoding && encoding.toLowerCase() !== "identity")
    )
      return { error: 503 };

    const user = jsonUnique(await response.text(), settings.metadataCap);
    if (!user || Array.isArray(user) || typeof user !== "object")
      return { error: 503 };
    const id = uuid(user.Id);
    if (!id || !user.Policy || user.Policy.IsDisabled !== false)
      return { error: 401 };
    return { id };
  } catch {
    // Origin outage, malformed or oversized identity response. Do not proxy.
    return { error: 503 };
  }
}
