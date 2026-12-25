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
		if part == "" {
			continue
		}
		name, value, hasEquals := strings.Cut(part, "=")
		k, e1 := url.QueryUnescape(name)
		v, e2 := url.QueryUnescape(value)
		k = strings.ToLower(k)
		if e1 != nil || e2 != nil || k == "" || !utf8.ValidString(k) || !utf8.ValidString(v) || hasControl(k) || hasControl(v) {
			return nil, errInvalid
		}
		if k == "apikey" || k == "api_key" {
			if strings.ToLower(name) != k || values.Has(k) || !hasEquals {
				return nil, errInvalid
			}
		}
		values.Add(k, v)
	}
	return values, nil
}

func parseCredentials(h http.Header, q url.Values, raw string, public bool) (credentials, error) {
	c := credentials{query: raw}
	header, err := single(h, "Authorization")
	if err != nil {
		return c, err
	}
	var fields []string
	if header != "" {
		if len(header) > 8192 || len(header) < 14 || !strings.EqualFold(header[:13], "MediaBrowser ") {
			return c, errInvalid
		}
		tail := header[13:]
		seen := map[string]bool{}
		for tail != "" {
			m := authField.FindStringSubmatch(tail)
			if m == nil || seen[m[1]] {
				return c, errInvalid
			}
			tail = tail[len(m[0]):]
			if m[3] == "," && tail == "" {
				return c, errInvalid
			}
			name, v := m[1], m[2]
			seen[name] = true
			if name == "Token" {
				if !bearer.MatchString(v) {
					if public && placeholder(v) {
						continue
					}
					return c, errInvalid
				}
				c.token = v
			}
			fields = append(fields, name+`="`+v+`"`)
		}
	}
	if q.Has("api_key") {
		return c, errInvalid
	}
	if q.Has("apikey") {
		qt := q.Get("apikey")
		switch {
		case public && placeholder(qt):
			var kept []string
			for part := range strings.SplitSeq(raw, "&") {
				k, _, _ := strings.Cut(part, "=")
				if !strings.EqualFold(k, "apikey") {
					kept = append(kept, part)
				}
			}
			c.query = strings.Join(kept, "&")
		case !bearer.MatchString(qt) || c.token != "" && c.token != qt:
			return c, errInvalid
		case c.token == "":
			c.token = qt
			fields = append(fields, `Token="`+qt+`"`)
		}
	}
	for _, name := range []string{"X-Emby-Token", "X-MediaBrowser-Token"} {
		// Native clients sometimes repeat the real token in legacy headers. Never forward them.
		vs := h.Values(name)
		if len(vs) > 1 || len(vs) == 1 && !(public && placeholder(vs[0])) && (c.token == "" || vs[0] != c.token) {
			return c, errInvalid
		}
	}
	if len(h.Values("X-Emby-Authorization")) != 0 {
		return c, errInvalid
	}
	if len(fields) != 0 {
		c.authorization = "MediaBrowser " + strings.Join(fields, ", ")
	}
	return c, nil
}
