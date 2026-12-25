> This example is the **identity-only** profile for mutually trusted users. For stricter per-resource enforcement use the archival strict branch.

# Reviewed NGINX/Tunnel configuration example (not a production change)

The renderer makes a standalone candidate config for a dedicated origin listener; the project does **not** operate the user's running server. Runtime tests use extracted, unprivileged NGINX 1.30.9 and njs 1.0.3 (QuickJS required), exact official static client directories, and a private Jellyfin 12.4.0 loopback listener.

Start in the directory extracted from the tested `nginx-jellyfin-auth.zip`
(deployment artifact, **no npm or Node installation**). If starting from a source
checkout instead, run `npm ci && npm run build` on a build machine and transfer that
ZIP. The renderer (Python 3.9+ standard library) combines the NGINX template with
your local settings and reviewed static assets. It installs the single minified
QuickJS module as `gateway.js` next to privately generated `settings.js`. It never
starts NGINX. Do not copy the repository's readable `nginx/gateway.js` into a live
vhost: it is a source entry point, not the deployment artifact.

An example on the machine that already runs NGINX and cloudflared (replace every hostname/path/port with reviewed local values):

```sh
python3 nginx/render.py \
  --origin http://127.0.0.1:8096 \
  --listen 127.0.0.1:8443 \
  --public-host jellyfin.example.com \
  --trusted-proxy 127.0.0.1/32 \
  --tls-cert /path/to/existing/fullchain.pem \
  --tls-key /path/to/existing/private-key.pem \
  --module /usr/lib/nginx/modules/ngx_http_js_module.so \
  --runtime /path/to/private/jfg-candidate \
  --web-root /path/to/verified/jellyfin-web \
  --moonfin-root /path/to/verified/Moonfin/Web \
  --litefin-root /path/to/verified/litefin-web-assets
nginx -p /path/to/private/jfg-candidate -c /path/to/private/jfg-candidate/nginx.conf -e stderr -t
```

Use a new empty private runtime directory for each candidate render (the renderer refuses to overwrite an existing configuration). Omit either optional client asset root if not using it; each supplied root must be a verified, immutable distribution directory containing `index.html`. The renderer generates exact public locations for verified package files and NGINX serves these files directly; a non-manifest path falls into the globally authenticated proxy, never a public plugin/API fallback. The Litefin local static mount provides its reviewed COOP/COEP headers. Do not mount a writable user media/data tree. Ordinary native API request body cap is 32 MiB by default, configurable via --max-body-mib (1..1024). The ordinary plugin API isn't implicitly public. Only a fixed private IPv4 origin address, exact hostname and canonical root API are supported initially. For HTTPS from NGINX to Jellyfin, use `--origin https://127.0.0.1:8096 --origin-ca /path/to/ca.pem` and a certificate that validates for the selected IP; verification remains enabled.

Production notes:

* Use the vendor ABI-matched `nginx-module-njs` package and QuickJS engine on the existing NGINX; compare the deployed package versions to the tested versions. Test the effective merged configuration. The example is a **standalone** candidate, not an instruction to replace a multi-vhost config wholesale. Integrate the dynamic module in the main context and the candidate's necessary HTTP-level directives and exact isolated vhost into a copy of the running configuration. Preserve unrelated vhosts and existing certificate/service management. In particular, review unique upstream/zone/import/variable names, real-IP trust scopes, log sinks, listener defaults, inherited directives, shared dictionary, header filter, body/time/range limits, and host/port routing. Keep the candidate's private runtime/config and static files readable to the actual NGINX service identity without exposing any credentials.
* Restrict origin listener to the exact cloudflared peer (renderer requires each peer as an IPv4 /32) and the Jellyfin listener to trusted NGINX. The default vhost rejects nonmatching hostnames. In tunnel mode the access handler requires a unique, valid CF-Connecting-IP matching NGINX's trusted peer-resolved client address; missing or misconfigured input cannot become LAN identity. Configure Jellyfin to trust only the actual NGINX peer, so its remote-user policy sees the same client address for validation and media. Do not accept client-supplied forwarding or identity headers.
* Use the existing tunnel and certificate trust setup; see [cloudflared.example.yml](cloudflared.example.yml). Preserve hostname/certificate validation, `originServerName` and a suitable CA; never disable verification. Set Cloudflare cache bypass for the **entire private media hostname**, remove any existing cached media, and verify that no other tunnel routes, Workers or origin listeners bypass authorization. Check the [video-delivery guidance](https://developers.cloudflare.com/fundamentals/reference/policies-compliances/delivering-videos-with-cloudflare/) and service eligibility before production use.
* NGINX raw request-associated error logs are discarded and the example access log includes only status, bytes and time. Separately audit Jellyfin, cloudflared, Cloudflare and observability systems for query bearer/cookie leakage. The gateway cannot guarantee an independently configured upstream or unmodified client console is secret-free. Never publish private config, certificates or raw debug traffic.
* With approval, retain an exact known-good prior config before enabling; validate candidate with `nginx -t`, verify the full acceptance suite and a controlled private canary, then use the existing service's graceful reload process. If a necessary client flow remains unsupported, do not switch production traffic. Roll back by restoring the known-good config and validating before reload. Do not silently restore a publicly exposed unauthenticated media path; keep traffic private while choosing a safe next step. No production reload or route change has been performed.

The default optional browser artwork session TTL is 900 seconds. It is not a positive auth cache; current /Users/Me validation still runs on each protected request and expired state fails closed. No PlaybackInfo observer, job association or resource-policy layer exists on this identity-only branch. `--no-browser-cookies` turns off browser cookie issuance/use, not the normal Jellyfin credential checks. The browser compatibility tests justify the narrow artwork scope; no cookie-only generic API or stream access. An independently uncredentialed native request cannot be made safe by allowing all image or media paths.
