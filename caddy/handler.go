package jellyfingate

import (
	"context"
	"errors"
	"net/http"
	"net/http/httptrace"
	"net/textproto"
	"strings"
	"time"

	"github.com/caddyserver/caddy/v2/modules/caddyhttp"
)

func privacy(h http.Header) {
	h.Set("Cache-Control", "private, no-store")
	h.Set("Referrer-Policy", "no-referrer")
	h.Set("X-Content-Type-Options", "nosniff")
}

type decision struct {
	ip                string
	cred              credentials
	drop, token, user string
}

func (g *Gate) ServeHTTP(w http.ResponseWriter, r *http.Request, next caddyhttp.Handler) error {
	s := g.state
	privacy(w.Header())
	ip, ok := s.clientIP(r)
	if !ok {
		w.WriteHeader(403)
		return nil
	}
	if !s.limit.acquire(ip) {
		w.WriteHeader(429)
		return nil
	}
	defer s.limit.release(ip)
	if r.URL.IsAbs() || r.URL.Host != "" || !strings.HasPrefix(r.RequestURI, "/") || len(r.RequestURI) > 32768 || (r.Method == http.MethodConnect && !((r.ProtoMajor == 2 && r.Header.Get(":protocol") == "websocket") || (r.ProtoMajor == 3 && r.Proto == "websocket"))) {
		w.WriteHeader(400)
		return nil
	}
	for _, key := range []string{"X-Http-Method-Override", "X-Method-Override", "X-Http-Method"} {
		if len(r.Header.Values(key)) != 0 {
			w.WriteHeader(400)
			return nil
		}
	}
	// Preserve the wire path; never grant a public exception on a prior rewrite.
	raw, _, _ := strings.Cut(r.RequestURI, "?")
	if raw != r.URL.EscapedPath() {
		w.WriteHeader(400)
		return nil
	}
	if s.assets.serve(w, r) {
		return nil
	}
	d, status := s.authorize(r, ip)
	if status != 0 {
		w.WriteHeader(status)
		return nil
	}
	if r.ContentLength > s.maxBody {
		w.WriteHeader(413)
		return nil
	}
	if r.Body != nil {
		r.Body = http.MaxBytesReader(w, r.Body, s.maxBody)
	}
	// Even native proxy warning logs must not see the original bearer query,
	// cookies, referrer, or QuickConnect secret. Restore checked authority only
	// inside the final outgoing transport (the Caddy site disables access logs).
	proxyRequest := r.Clone(context.WithValue(r.Context(), decisionKey{}, d))
	proxyRequest.URL.RawQuery = ""
	proxyRequest.URL.ForceQuery = false
	proxyRequest.RequestURI = proxyRequest.URL.EscapedPath()
	proxyRequest.Header = proxyHeaders(r.Header)
	proxyRequest.Trailer = nil
	for _, key := range []string{"Cache-Control", "Referrer-Policy", "X-Content-Type-Options"} {
		w.Header().Del(key)
	}
	if err := s.proxy.ServeHTTP(w, proxyRequest, next); err != nil {
		privacy(w.Header())
		var limit *http.MaxBytesError
		if errors.As(err, &limit) {
			w.WriteHeader(413)
		} else {
			w.WriteHeader(502)
		}
	}
	return nil
}

func (s *runtimeState) authorize(r *http.Request, ip string) (decision, int) {
	d := decision{ip: ip}
	q, err := parseQuery(r.URL.RawQuery)
	if err != nil {
		return d, 400
	}
	path := canonical(r)
	public := publicRoute(r.Method, path, q)
	c, err := parseCredentials(r.Header, q, r.URL.RawQuery, public)
	if err != nil {
		return d, 403
	}
	d.cred = c
	same := s.sessions.ttl > 0 && sameSite(r.Header, s.public.String())
	var cookie string
	var old browserSession
	var known bool
	if same {
		cookie = browserID(r.Header)
		old, known = s.sessions.lookup(cookie)
	}
	if public {
		if same && (path == "/users/authenticatebyname" || path == "/users/authenticatewithquickconnect") {
			d.drop = cookie
		}
		return d, 0
	}
	token := c.token
	if token == "" {
		if !same || !known || !artwork(r.Method, path, q) {
			return d, 401
		}
		token = old.token
		d.cred.authorization = `MediaBrowser Token="` + token + `"`
	}
	id, status := s.identify(r.Context(), token, ip)
	if status != 0 {
		return d, status
	}
	if c.token == "" {
		if old.userID != id {
			return d, 401
		}
		return d, 0
	}
	if same {
		if r.Method == http.MethodPost && path == "/sessions/logout" {
			d.drop = cookie
			return d, 0
		}
		if known && token != old.token {
			d.drop = cookie
		}
		if readMethod(r.Method) && (!known || old.token != token || old.userID != id) {
			d.token, d.user = token, id
		}
	}
	return d, 0
}

// net/http streams bodies and relays upgrades. Rebuild the header set instead
// of trying to enumerate every client-supplied identity/forwarding alias.
var requestHeaders = []string{"Accept", "Accept-Language", "User-Agent", "Content-Type", "Origin", "Range", "If-Range", "If-None-Match", "If-Modified-Since", "Sec-WebSocket-Key", "Sec-WebSocket-Version", "Sec-WebSocket-Protocol", "Sec-WebSocket-Extensions"}
var droppedResponseHeaders = []string{"Expires", "Pragma", "Age", "Surrogate-Control", "CDN-Cache-Control", "Cloudflare-CDN-Cache-Control", "Set-Cookie", "Access-Control-Allow-Origin", "Access-Control-Allow-Credentials", "X-Accel-Redirect", "X-Accel-Buffering", "Location", "Refresh", "Trailer"}

type decisionKey struct{}

// Caddy's native reverse_proxy owns streaming, HEAD, ranges, upgrades and
// connection cleanup. This RoundTripper only fixes the trust boundary at
// the last possible moment, after Caddy synthesizes forwarding metadata.
func (s *runtimeState) RoundTrip(in *http.Request) (*http.Response, error) {
	d, ok := in.Context().Value(decisionKey{}).(decision)
	if !ok {
		return nil, errors.New("missing gateway decision")
	}
	out := in.Clone(in.Context())
	out.URL.Scheme = s.origin.Scheme
	out.URL.Host = s.origin.Host
	out.URL.RawQuery = d.cred.query
	out.URL.ForceQuery = false
	out.RequestURI = ""
	out.Header = proxyHeaders(in.Header)
	out.Trailer = nil
	// Informational responses can be forwarded by Caddy before RoundTrip returns.
	// Remove their fields before Caddy's chained trace callback inspects them.
	out = out.WithContext(httptrace.WithClientTrace(out.Context(), &httptrace.ClientTrace{
		Got1xxResponse: func(_ int, h textproto.MIMEHeader) error { clear(h); return nil },
	}))
	s.setIdentityHeaders(out, d.ip, d.cred.authorization)
	res, err := s.transport.RoundTrip(out)
	if err != nil {
		return nil, err
	}
	if res.StatusCode >= 300 && res.StatusCode < 400 && res.StatusCode != http.StatusNotModified {
		res.Body.Close()
		return nil, errors.New("unapproved upstream redirect")
	}
	for _, k := range droppedResponseHeaders {
		res.Header.Del(k)
	}
	// Go can populate trailers on EOF, after this method has returned.
	// Hand Caddy a separate response with no trailer map; stream its body untouched.
	filtered := *res
	res = &filtered
	res.Trailer = nil
	privacy(res.Header)
	if res.StatusCode >= 200 && res.StatusCode < 300 {
		if d.drop != "" {
			s.sessions.forget(d.drop)
			setCookie(res.Header, "", -1)
		}
		if d.token != "" {
			if id := s.sessions.issue(d.token, d.user); id != "" {
				setCookie(res.Header, id, int(s.sessions.ttl/time.Second))
			}
		}
	}
	return res, nil
}

// Copy exactly the supported application and WebSocket negotiation headers.
// Caddy preserves the conventional WebSocket casing, unlike http.CanonicalHeaderKey.
func proxyHeaders(h http.Header) http.Header {
	out := make(http.Header)
	for key, vs := range h {
		for _, allowed := range requestHeaders {
			if strings.EqualFold(allowed, key) {
				out[key] = append([]string(nil), vs...)
				break
			}
		}
	}
	if strings.EqualFold(h.Get("Upgrade"), "websocket") {
		out.Set("Connection", "Upgrade")
		out.Set("Upgrade", "websocket")
	}
	// Preserve the extended CONNECT pseudo-header only for the native WebSocket adapter.
	if h.Get(":protocol") == "websocket" {
		out.Set(":protocol", "websocket")
	}
	return out
}
