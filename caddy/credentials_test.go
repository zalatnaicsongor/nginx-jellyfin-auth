package jellyfingate

import (
	"net/http"
	"net/url"
	"strings"
	"testing"
)

const tokenA = "0123456789abcdef0123456789abcdef"
const tokenB = "abcdef0123456789abcdef0123456789"

func TestCredentials(t *testing.T) {
	tests := []struct {
		name, header, query, legacy string
		public, valid               bool
		token, queryOut             string
	}{
		{"header", `MediaBrowser Client="Test", Token="` + tokenA + `"`, "", "", false, true, tokenA, ""},
		{"query", `MediaBrowser Client="Test"`, "a=1&a=2&ApiKey=" + tokenA, "", false, true, tokenA, "a=1&a=2&ApiKey=" + tokenA},
		{"redundant", `MediaBrowser Token="` + tokenA + `"`, "ApiKey=" + tokenA, tokenA, false, true, tokenA, "ApiKey=" + tokenA},
		{"conflict", `MediaBrowser Token="` + tokenA + `"`, "ApiKey=" + tokenB, "", false, false, "", ""},
		{"duplicate", "", "ApiKey=" + tokenA + "&APIKEY=" + tokenA, "", false, false, "", ""},
		{"encoded carrier", "", "Api%4bey=" + tokenA, "", false, false, "", ""},
		{"legacy query", "", "api_key=" + tokenA, "", false, false, "", ""},
		{"legacy header", "", "", tokenA, false, false, "", ""},
		{"trailing comma", `MediaBrowser Token="` + tokenA + `",`, "", "", false, false, "", ""},
		{"duplicate field", `MediaBrowser Token="` + tokenA + `", Token="` + tokenA + `"`, "", "", false, false, "", ""},
		{"other scheme", "Bearer " + tokenA, "", "", false, false, "", ""},
		{"browser prelogin", `MediaBrowser Device="Browser", Token="null"`, "width=200&ApiKey=undefined", "null", true, true, "", "width=200"},
		{"private null", `MediaBrowser Token="null"`, "", "", false, false, "", ""},
	}
	for _, tc := range tests {
		t.Run(tc.name, func(t *testing.T) {
			h := make(http.Header)
			if tc.header != "" {
				h.Set("Authorization", tc.header)
			}
			if tc.legacy != "" {
				h.Set("X-Emby-Token", tc.legacy)
			}
			q, err := parseQuery(tc.query)
			var c credentials
			if err == nil {
				c, err = parseCredentials(h, q, tc.query, tc.public)
			}
			if (err == nil) != tc.valid {
				t.Fatalf("expected valid=%v", tc.valid)
			}
			if tc.valid && (c.token != tc.token || c.query != tc.queryOut || c.token != "" && !strings.Contains(c.authorization, `Token="`+tc.token+`"`)) {
				t.Fatal("unexpected canonical credentials")
			}
		})
	}
	h := make(http.Header)
	h.Add("Authorization", `MediaBrowser Token="`+tokenA+`"`)
	h.Add("Authorization", `MediaBrowser Token="`+tokenA+`"`)
	if _, err := parseCredentials(h, url.Values{}, "", false); err == nil {
		t.Fatal("duplicate HTTP credential header accepted")
	}
}
