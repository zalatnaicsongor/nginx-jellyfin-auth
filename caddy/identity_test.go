package jellyfingate

import (
	"context"
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"net/url"
	"strings"
	"sync/atomic"
	"testing"
	"time"
)

const me = `{"Id":"00112233-4455-6677-8899-aabbccddeeff","Policy":{"IsDisabled":false}}`

func TestDecodeIdentity(t *testing.T) {
	for _, tc := range []struct {
		name, body string
		status     int
	}{
		{"valid", me, 0}, {"disabled", strings.Replace(me, "false", "true", 1), 401}, {"absent flag", strings.Replace(me, `"IsDisabled":false`, "", 1), 401},
		{"zero UUID", strings.Replace(me, "00112233-4455-6677-8899-aabbccddeeff", strings.Repeat("0", 32), 1), 401},
		{"duplicate case-insensitive key", strings.Replace(me, `"IsDisabled":false`, `"IsDisabled":false,"isDisabled":true`, 1), 503},
		{"trailing value", me + " {}", 503}, {"not JSON", "unavailable", 503},
	} {
		t.Run(tc.name, func(t *testing.T) {
			_, got := decodeIdentity([]byte(tc.body))
			if got != tc.status {
				t.Fatalf("status %d, want %d", got, tc.status)
			}
		})
	}
}
func TestFreshOracleAndFailures(t *testing.T) {
	var calls atomic.Int32
	response := me
	status := 200
	content := "application/json"
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		calls.Add(1)
		if r.Method != "GET" || r.URL.RequestURI() != "/Users/Me" || r.Host != "jellyfin.example" || r.Header.Get("Authorization") != `MediaBrowser Token="`+tokenA+`"` || r.Header.Get("X-Forwarded-For") != "192.0.2.3" || r.Header.Get("Accept-Encoding") != "identity" {
			t.Error("wrong identity probe")
		}
		w.Header().Set("Content-Type", content)
		w.WriteHeader(status)
		fmt.Fprint(w, response)
	}))
	t.Cleanup(server.Close)
	o, _ := url.Parse(server.URL)
	p, _ := url.Parse("https://jellyfin.example")
	s := runtimeState{public: p, port: "443", origin: o, oracle: server.Client()}
	for _, tc := range []struct {
		status        int
		content, body string
		want          int
	}{{200, "application/json", me, 0}, {200, "application/json; charset=utf-8", me, 0}, {403, "text/plain", "disabled", 401}, {400, "text/plain", "not a user", 401}, {200, "text/html", me, 503}, {200, "application/json", strings.Repeat(" ", identityCap+1), 503}, {502, "text/plain", "unavailable", 503}} {
		content, response, status = tc.content, tc.body, tc.status
		_, got := s.identify(context.Background(), tokenA, "192.0.2.3")
		if got != tc.want {
			t.Fatalf("status=%d want %d", got, tc.want)
		}
	}
	if calls.Load() != 7 {
		t.Fatalf("%d origin calls, wanted one per request", calls.Load())
	}
}
func TestOracleTimeout(t *testing.T) {
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { <-r.Context().Done() }))
	defer server.Close()
	o, _ := url.Parse(server.URL)
	s := runtimeState{public: o, origin: o, port: "80", oracle: &http.Client{Timeout: 50 * time.Millisecond}}
	if _, status := s.identify(context.Background(), tokenA, "127.0.0.1"); status != 503 {
		t.Fatalf("status %d", status)
	}
}
func TestDecodeUnknownFields(t *testing.T) {
	var obj map[string]any
	_ = json.Unmarshal([]byte(me), &obj)
	obj["Names"] = []string{"one", "two"}
	body, _ := json.Marshal(obj)
	if _, s := decodeIdentity(body); s != 0 {
		t.Fatalf("legitimate user metadata denied: %d", s)
	}
}
