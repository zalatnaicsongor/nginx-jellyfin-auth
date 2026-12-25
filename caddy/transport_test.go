package jellyfingate

import (
	"context"
	"io"
	"net/http"
	"net/http/httptest"
	"net/http/httptrace"
	"net/textproto"
	"net/url"
	"strings"
	"testing"
)

// All traffic is between two local, synthetic HTTP peers. The result verifies
// that native streaming can keep the body intact without forwarding origin hints.
func TestEarlyHintsAndTrailers(t *testing.T) {
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Header.Get("Authorization") != `MediaBrowser Token="`+tokenA+`"` || r.URL.Query().Get("ApiKey") != tokenA || r.Host != "public.example" || r.Header.Get("X-Forwarded-For") != "192.0.2.9" {
			t.Error("canonical data request not forwarded")
		}
		if r.Header.Get("Cookie") != "" || r.Header.Get("Referer") != "" {
			t.Error("private input header forwarded")
		}
		w.Header().Set("Link", "</style>; rel=preload")
		w.WriteHeader(103)
		w.Header().Del("Link")
		w.Header().Set("Set-Cookie", "untrusted=test")
		w.Header().Set("Trailer", "X-Fixture-Trailer")
		w.WriteHeader(200)
		w.(http.Flusher).Flush()
		io.WriteString(w, "synthetic")
		w.Header().Set("X-Fixture-Trailer", "after")
	}))
	defer srv.Close()
	o, _ := url.Parse(srv.URL)
	p, _ := url.Parse("https://public.example")
	s := runtimeState{origin: o, public: p, port: "443", transport: &http.Transport{}}
	defer s.transport.CloseIdleConnections()
	c := credentials{query: "ApiKey=" + tokenA, token: tokenA, authorization: `MediaBrowser Token="` + tokenA + `"`}
	ctx := context.WithValue(t.Context(), decisionKey{}, decision{ip: "192.0.2.9", cred: c})
	received := false
	ctx = httptrace.WithClientTrace(ctx, &httptrace.ClientTrace{Got1xxResponse: func(code int, h textproto.MIMEHeader) error {
		received = true
		if code != 103 || len(h) != 0 {
			t.Error("unexpected informational fields")
		}
		return nil
	}})
	req, _ := http.NewRequestWithContext(ctx, "GET", srv.URL+"/fixture", nil)
	req.Header.Set("Cookie", "household=test")
	req.Header.Set("Referer", "https://public.example/")
	res, err := s.RoundTrip(req)
	if err != nil {
		t.Fatal(err)
	}
	defer res.Body.Close()
	body, err := io.ReadAll(res.Body)
	if err != nil || string(body) != "synthetic" || !received || len(res.Trailer) != 0 || res.Header.Get("Set-Cookie") != "" || !strings.Contains(res.Header.Get("Cache-Control"), "no-store") {
		t.Fatal("unexpected response serialization")
	}
}

func TestPrivateProxyRequest(t *testing.T) {
	r := httptest.NewRequest("GET", "/Videos/id?ApiKey="+tokenA, nil)
	r.Header.Set("Authorization", tokenAuthorization(tokenA))
	r.Header.Set("Cookie", "private-cookie")
	r.Header.Set("Referer", "https://example.test/?ApiKey="+tokenA)
	r.Header.Set("CF-Connecting-IP", "forged")
	r.Header.Set("Range", "bytes=0-127")
	r.Header.Set("Upgrade", "websocket")
	r.Header.Set("Sec-WebSocket-Protocol", "test")
	d := decision{ip: "192.0.2.3", cred: credentials{query: r.URL.RawQuery, token: tokenA, authorization: tokenAuthorization(tokenA)}}
	out := privateProxyRequest(r, d)
	if out.URL.RawQuery != "" || out.RequestURI != "/Videos/id" || out.Header.Get("Authorization") != "" || out.Header.Get("Cookie") != "" || out.Header.Get("Referer") != "" || out.Header.Get("CF-Connecting-IP") != "" {
		t.Fatal("secret or trust data remained in logging-facing request")
	}
	if out.Header.Get("Range") != "bytes=0-127" || out.Header.Get("Upgrade") != "websocket" || out.Header.Get("Sec-WebSocket-Protocol") != "test" {
		t.Fatal("application or upgrade headers lost")
	}
	if r.URL.RawQuery == "" || out.Context().Value(decisionKey{}) != d {
		t.Fatal("lost input or checked authority")
	}
}
