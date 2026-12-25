package jellyfingate

import (
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

func TestValidRequest(t *testing.T) {
	for _, tc := range []struct {
		name, path, method, override string
		rewrite, valid               bool
	}{
		{"normal", "/Items", "GET", "", false, true},
		{"absolute target", "http://example.test/Items", "GET", "", false, false},
		{"changed path", "/Items", "GET", "", true, false},
		{"method override", "/Items", "POST", "DELETE", false, false},
		{"CONNECT", "/Items", "CONNECT", "", false, false},
	} {
		t.Run(tc.name, func(t *testing.T) {
			r := httptest.NewRequest(tc.method, tc.path, nil)
			if tc.override != "" {
				r.Header.Set("X-HTTP-Method-Override", tc.override)
			}
			if tc.rewrite {
				r.URL.Path = "/System/Info/Public"
			}
			if validRequest(r) != tc.valid {
				t.Fatal("unexpected ingress acceptance")
			}
		})
	}
}

func TestUploadLimit(t *testing.T) {
	w := httptest.NewRecorder()
	r := httptest.NewRequest("POST", "/Items", strings.NewReader("oversized"))
	if limitUpload(w, r, 1) || w.Code != http.StatusRequestEntityTooLarge {
		t.Fatal("oversized body not rejected")
	}
	r = httptest.NewRequest("POST", "/Items", strings.NewReader("oversized"))
	r.ContentLength = -1
	if !limitUpload(httptest.NewRecorder(), r, 1) {
		t.Fatal("unknown size not streamed")
	}
	var b [8]byte
	if _, err := r.Body.Read(b[:]); err == nil {
		t.Fatal("streaming limit did not enforce cap")
	}
}
