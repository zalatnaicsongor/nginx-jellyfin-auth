package jellyfingate

import (
	"errors"
	"net/http"
	"strings"

	"github.com/caddyserver/caddy/v2/modules/caddyhttp"
)

func (g *Gate) ServeHTTP(w http.ResponseWriter, r *http.Request, next caddyhttp.Handler) error {
	s := g.state
	privacy(w.Header())
	ip, ok := s.clientIP(r)
	if !ok {
		w.WriteHeader(http.StatusForbidden)
		return nil
	}
	if !s.limit.acquire(ip) {
		w.WriteHeader(http.StatusTooManyRequests)
		return nil
	}
	defer s.limit.release(ip)
	s.serve(w, r, ip, next)
	return nil
}

func (s *runtimeState) serve(w http.ResponseWriter, r *http.Request, ip string, next caddyhttp.Handler) {
	if !validRequest(r) {
		w.WriteHeader(http.StatusBadRequest)
		return
	}
	if s.assets.serve(w, r) {
		return
	}
	d, status := s.authorize(r, ip)
	if status != 0 {
		w.WriteHeader(status)
		return
	}
	if !limitUpload(w, r, s.maxBody) {
		return
	}
	s.forward(w, r, d, next)
}

// Public exceptions and cookie admissions must see the real wire path, not an
// earlier Caddy rewrite. Absolute-form requests and method overrides are denied.
func validRequest(r *http.Request) bool {
	if r.URL.IsAbs() || r.URL.Host != "" || !strings.HasPrefix(r.RequestURI, "/") || len(r.RequestURI) > 32768 {
		return false
	}
	if r.Method == http.MethodConnect && !extendedWebSocket(r) {
		return false
	}
	for _, key := range []string{"X-Http-Method-Override", "X-Method-Override", "X-Http-Method"} {
		if len(r.Header.Values(key)) != 0 {
			return false
		}
	}
	raw, _, _ := strings.Cut(r.RequestURI, "?")
	return raw == r.URL.EscapedPath()
}

func extendedWebSocket(r *http.Request) bool {
	return r.ProtoMajor == 2 && r.Header.Get(":protocol") == "websocket" ||
		r.ProtoMajor == 3 && r.Proto == "websocket"
}

func limitUpload(w http.ResponseWriter, r *http.Request, maxBytes int64) bool {
	if r.ContentLength > maxBytes {
		w.WriteHeader(http.StatusRequestEntityTooLarge)
		return false
	}
	if r.Body != nil {
		r.Body = http.MaxBytesReader(w, r.Body, maxBytes)
	}
	return true
}

func (s *runtimeState) forward(w http.ResponseWriter, r *http.Request, d decision, next caddyhttp.Handler) {
	clearPrivacy(w.Header()) // Native reverse_proxy copies the transport's final headers.
	if err := s.proxy.ServeHTTP(w, privateProxyRequest(r, d), next); err != nil {
		privacy(w.Header())
		var limit *http.MaxBytesError
		if errors.As(err, &limit) {
			w.WriteHeader(http.StatusRequestEntityTooLarge)
		} else {
			w.WriteHeader(http.StatusBadGateway)
		}
	}
}
