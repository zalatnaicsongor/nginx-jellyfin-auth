package jellyfingate

import (
	"context"
	"errors"
	"net/http"
	"net/http/httptrace"
	"net/textproto"
	"strings"
)

var requestHeaders = []string{"Accept", "Accept-Language", "User-Agent", "Content-Type", "Origin", "Range", "If-Range", "If-None-Match", "If-Modified-Since", "Sec-WebSocket-Key", "Sec-WebSocket-Version", "Sec-WebSocket-Protocol", "Sec-WebSocket-Extensions"}
var droppedResponseHeaders = []string{"Expires", "Pragma", "Age", "Surrogate-Control", "CDN-Cache-Control", "Cloudflare-CDN-Cache-Control", "Set-Cookie", "Access-Control-Allow-Origin", "Access-Control-Allow-Credentials", "X-Accel-Redirect", "X-Accel-Buffering", "Location", "Refresh", "Trailer"}

type decisionKey struct{}

// Native proxy warning logs must not see the original bearer query, cookie,
// referrer or Quick Connect secret. Restore checked authority only at RoundTrip.
func privateProxyRequest(r *http.Request, d decision) *http.Request {
	out := r.Clone(context.WithValue(r.Context(), decisionKey{}, d))
	out.URL.RawQuery = ""
	out.URL.ForceQuery = false
	out.RequestURI = out.URL.EscapedPath()
	out.Header = proxyHeaders(r.Header)
	out.Trailer = nil
	return out
}

// Caddy's native reverse_proxy owns streaming, HEAD, ranges, upgrades and
// connection cleanup. This RoundTripper fixes the trust boundary only.
func (s *runtimeState) RoundTrip(in *http.Request) (*http.Response, error) {
	d, ok := in.Context().Value(decisionKey{}).(decision)
	if !ok {
		return nil, errors.New("missing gateway decision")
	}
	res, err := s.transport.RoundTrip(s.originRequest(in, d))
	if err != nil {
		return nil, err
	}
	filtered, err := filterOriginResponse(res)
	if err != nil {
		return nil, err
	}
	s.sessions.apply(filtered, d.cookie)
	return filtered, nil
}

func (s *runtimeState) originRequest(in *http.Request, d decision) *http.Request {
	out := in.Clone(withoutInformationalHeaders(in.Context()))
	out.URL.Scheme = s.origin.Scheme
	out.URL.Host = s.origin.Host
	out.URL.RawQuery = d.cred.query
	out.URL.ForceQuery = false
	out.RequestURI = ""
	out.Header = proxyHeaders(in.Header)
	out.Trailer = nil
	s.setIdentityHeaders(out, d.ip, d.cred.authorization)
	return out
}

func withoutInformationalHeaders(ctx context.Context) context.Context {
	// Caddy may forward 1xx before RoundTrip returns. Clear fields before its
	// chained trace callback inspects them.
	return httptrace.WithClientTrace(ctx, &httptrace.ClientTrace{
		Got1xxResponse: func(_ int, h textproto.MIMEHeader) error {
			clear(h)
			return nil
		},
	})
}

func filterOriginResponse(res *http.Response) (*http.Response, error) {
	if res.StatusCode >= 300 && res.StatusCode < 400 && res.StatusCode != http.StatusNotModified {
		res.Body.Close()
		return nil, errors.New("unapproved upstream redirect")
	}
	for _, k := range droppedResponseHeaders {
		res.Header.Del(k)
	}
	// Go can populate trailers on EOF, after this method has returned.
	// Hand Caddy a separate response without a Trailer map; stream its body untouched.
	filtered := *res
	filtered.Trailer = nil
	privacy(filtered.Header)
	return &filtered, nil
}

var privacyHeaders = map[string]string{
	"Cache-Control":          "private, no-store",
	"Referrer-Policy":        "no-referrer",
	"X-Content-Type-Options": "nosniff",
}

func privacy(h http.Header) {
	for name, value := range privacyHeaders {
		h.Set(name, value)
	}
}

func clearPrivacy(h http.Header) {
	for name := range privacyHeaders {
		h.Del(name)
	}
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
