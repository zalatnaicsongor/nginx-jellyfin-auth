// Credential parsing accepts the current Jellyfin 12.4 wire format. A query
// credential never competes with the identity sent to the trusted origin.
package jellyfingate

import (
	"errors"
	"net/http"
	"net/url"
	"regexp"
	"strings"
	"unicode/utf8"
)

var errInvalid = errors.New("invalid request")
var bearer = regexp.MustCompile(`^[a-fA-F0-9]{32}$`)
var authField = regexp.MustCompile(`^[ \t]*(Client|Device|DeviceId|Version|Token)="([^"\\\x00-\x1f\x7f]*)"[ \t]*(,|$)`)

type credentials struct {
	token, authorization, query string
}

func single(h http.Header, name string) (string, error) {
	values := h.Values(name)
	if len(values) > 1 || (len(values) == 1 && values[0] == "") {
		return "", errInvalid
	}
	if len(values) == 1 {
		return values[0], nil
	}
	return "", nil
}

func placeholder(value string) bool { return value == "" || value == "null" || value == "undefined" }
func hasControl(s string) bool {
	return strings.IndexFunc(s, func(r rune) bool { return r < 32 || r == 127 }) >= 0
}

// Lowercase decoded keys are for policy only. The original query is forwarded;
// encoded credential names and repeated credential parameters are ambiguous.
func parseQuery(raw string) (url.Values, error) {
	if len(raw) > 32768 || strings.Count(raw, "&") >= 128 || strings.Contains(raw, ";") {
		return nil, errInvalid
	}
	values := url.Values{}
	for part := range strings.SplitSeq(raw, "&") {
		if part != "" {
			if err := addQueryField(values, part); err != nil {
				return nil, err
			}
		}
	}
	return values, nil
}

func addQueryField(values url.Values, part string) error {
	name, value, hasEquals := strings.Cut(part, "=")
	k, e1 := url.QueryUnescape(name)
	v, e2 := url.QueryUnescape(value)
	k = strings.ToLower(k)
	if e1 != nil || e2 != nil || k == "" || !utf8.ValidString(k) || !utf8.ValidString(v) || hasControl(k) || hasControl(v) {
		return errInvalid
	}
	if (k == "apikey" || k == "api_key") && (strings.ToLower(name) != k || values.Has(k) || !hasEquals) {
		return errInvalid
	}
	values.Add(k, v)
	return nil
}

func parseCredentials(h http.Header, q url.Values, raw string, public bool) (credentials, error) {
	header, err := single(h, "Authorization")
	if err != nil {
		return credentials{}, err
	}
	c, err := parseAuthorization(header, public)
	if err != nil {
		return c, err
	}
	c.query = raw
	if err := c.mergeQuery(q, public); err != nil {
		return c, err
	}
	return c, checkLegacyHeaders(h, c.token, public)
}

// Preserve client metadata and field order; clients still need their ordinary
// MediaBrowser header. Only a public prelogin placeholder may be stripped.
func parseAuthorization(header string, public bool) (credentials, error) {
	var c credentials
	if header == "" {
		return c, nil
	}
	if len(header) > 8192 || len(header) < 14 || !strings.EqualFold(header[:13], "MediaBrowser ") {
		return c, errInvalid
	}
	seen := map[string]bool{}
	for tail := header[13:]; tail != ""; {
		m := authField.FindStringSubmatch(tail)
		if m == nil || seen[m[1]] {
			return c, errInvalid
		}
		tail = tail[len(m[0]):]
		if m[3] == "," && tail == "" {
			return c, errInvalid
		}
		seen[m[1]] = true
		if err := c.addHeaderField(m[1], m[2], public); err != nil {
			return c, err
		}
	}
	return c, nil
}

func (c *credentials) addHeaderField(name, value string, public bool) error {
	if name == "Token" {
		if public && placeholder(value) {
			return nil
		}
		if !bearer.MatchString(value) {
			return errInvalid
		}
		c.token = value
	}
	field := name + `="` + value + `"`
	if c.authorization == "" {
		c.authorization = "MediaBrowser " + field
	} else {
		c.authorization += ", " + field
	}
	return nil
}

func (c *credentials) mergeQuery(q url.Values, public bool) error {
	if q.Has("api_key") {
		return errInvalid
	}
	if !q.Has("apikey") {
		return nil
	}
	qt := q.Get("apikey")
	if public && placeholder(qt) {
		c.query = stripAPIKey(c.query)
		return nil
	}
	if !bearer.MatchString(qt) || c.token != "" && c.token != qt {
		return errInvalid
	}
	if c.token == "" {
		return c.addHeaderField("Token", qt, public)
	}
	return nil
}

func stripAPIKey(raw string) string {
	var kept []string
	for part := range strings.SplitSeq(raw, "&") {
		k, _, _ := strings.Cut(part, "=")
		if !strings.EqualFold(k, "apikey") {
			kept = append(kept, part)
		}
	}
	return strings.Join(kept, "&")
}

// Native clients sometimes repeat the real token in legacy headers. Never
// forward them or use them as an independent credential.
func checkLegacyHeaders(h http.Header, token string, public bool) error {
	for _, name := range []string{"X-Emby-Token", "X-MediaBrowser-Token"} {
		vs := h.Values(name)
		if len(vs) > 1 {
			return errInvalid
		}
		if len(vs) == 1 && !(public && placeholder(vs[0])) && (token == "" || vs[0] != token) {
			return errInvalid
		}
	}
	if len(h.Values("X-Emby-Authorization")) != 0 {
		return errInvalid
	}
	return nil
}

func tokenAuthorization(token string) string {
	return `MediaBrowser Token="` + token + `"`
}
