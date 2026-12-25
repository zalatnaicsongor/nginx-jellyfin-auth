package jellyfingate

import (
	"net/http"
	"net/http/httptest"
	"net/url"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func TestPublishedRoutes(t *testing.T) {
	for _, tc := range []struct {
		method, path, query string
		public              bool
	}{
		{"GET", "/System/Info/Public", "", true}, {"GET", "/System/Info/Public/anything", "", false}, {"POST", "/Users/AuthenticateByName", "", true}, {"GET", "/Users/AuthenticateByName", "", false},
		{"POST", "/QuickConnect/Initiate", "", true}, {"POST", "/QuickConnect/Authorize", "", false}, {"GET", "/QuickConnect/Connect", "secret=" + strings.Repeat("a", 64), true}, {"GET", "/QuickConnect/Connect", "secret=short", false},
		{"GET", "/System/Info/Public", "unlisted=true", false},
	} {
		r := httptest.NewRequest(tc.method, tc.path, nil)
		q, _ := url.ParseQuery(tc.query)
		if got := publicRoute(tc.method, canonical(r), q); got != tc.public {
			t.Fatalf("%s %s: got %v", tc.method, tc.path, got)
		}
	}
	for _, p := range []string{"/Items/" + tokenA + "/Images/Primary", "/UserImage", "/Users/" + tokenB + "/Images/Profile/0"} {
		if !artwork("HEAD", strings.ToLower(p), nil) || artwork("POST", strings.ToLower(p), nil) || artwork("GET", strings.ToLower(p), url.Values{"extra": {"v"}}) {
			t.Fatal("unexpected artwork scope")
		}
	}
}
func TestBoundedArtworkSession(t *testing.T) {
	s := sessions{values: map[string]browserSession{}, ttl: time.Minute}
	key := s.issue(tokenA, "id")
	if len(key) != 48 || strings.Contains(key, tokenA) {
		t.Fatal("opaque cookie missing")
	}
	v, ok := s.lookup(key)
	if !ok || v.token != tokenA {
		t.Fatal("cookie not found")
	}
	s.forget(key)
	if _, ok := s.lookup(key); ok {
		t.Fatal("stale cookie")
	}
	s.values[key] = browserSession{tokenA, "id", time.Now().Add(-time.Second)}
	if _, ok := s.lookup(key); ok {
		t.Fatal("expired cookie")
	}
	h := http.Header{}
	setCookie(h, key, 60)
	cookie, err := http.ParseSetCookie(h.Get("Set-Cookie"))
	if err != nil || !cookie.HttpOnly || !cookie.Secure || cookie.Domain != "" || cookie.SameSite != http.SameSiteStrictMode {
		t.Fatal("unsafe cookie flags")
	}
	h.Set("Cookie", cookieName+"="+key+"; "+cookieName+"="+key)
	if browserID(h) != "" {
		t.Fatal("duplicate cookie")
	}
}
func TestStaticManifest(t *testing.T) {
	dir := t.TempDir()
	os.WriteFile(filepath.Join(dir, "index.html"), []byte("only this file"), 0600)
	a := assets{files: map[string]asset{}, redirects: map[string]string{}}
	defer a.close()
	if err := a.mount(dir, "/litefin/"); err != nil {
		t.Fatal(err)
	}
	w := httptest.NewRecorder()
	if !a.serve(w, httptest.NewRequest("GET", "/litefin/index.html", nil)) || w.Code != 200 || w.Body.String() != "only this file" || w.Header().Get("Cross-Origin-Embedder-Policy") != "credentialless" {
		t.Fatal("static client asset")
	}
	for _, p := range []string{"/litefin/API", "/litefin/new.js", "/litefin%2findex.html"} {
		if a.serve(httptest.NewRecorder(), httptest.NewRequest("GET", p, nil)) {
			t.Fatal("unexpected public static match")
		}
	}
	os.Symlink("index.html", filepath.Join(dir, "alias"))
	b := assets{files: map[string]asset{}, redirects: map[string]string{}}
	defer b.close()
	if b.mount(dir, "/web/") == nil {
		t.Fatal("symlink accepted")
	}
}
