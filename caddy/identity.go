package jellyfingate

import (
	"bytes"
	"context"
	"encoding/json"
	"io"
	"mime"
	"net/http"
	"strings"
	"unicode/utf8"
)

const identityCap = 512 << 10

// Verify a user, not merely a successful HTTP response or a service API key.
// A failed oracle is different from an invalid session; neither admits a request.
func (s *runtimeState) identify(ctx context.Context, token, clientIP string) (string, int) {
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, s.origin.String()+"/Users/Me", nil)
	if err != nil {
		return "", 503
	}
	s.setIdentityHeaders(req, clientIP, `MediaBrowser Token="`+token+`"`)
	req.Header.Set("Accept", "application/json")
	req.Header.Set("Accept-Encoding", "identity")
	response, err := s.oracle.Do(req)
	if err != nil {
		return "", 503
	}
	defer response.Body.Close()
	switch response.StatusCode {
	case 400, 401, 403, 404:
		return "", 401
	case 200:
	default:
		return "", 503
	}
	media, params, err := mime.ParseMediaType(response.Header.Get("Content-Type"))
	if err != nil || media != "application/json" || len(params) > 1 || len(params) == 1 && !strings.EqualFold(params["charset"], "utf-8") {
		return "", 503
	}
	if ce := response.Header.Get("Content-Encoding"); ce != "" && !strings.EqualFold(ce, "identity") {
		return "", 503
	}
	body, err := io.ReadAll(io.LimitReader(response.Body, identityCap+1))
	if err != nil || len(body) > identityCap || !utf8.Valid(body) {
		return "", 503
	}
	return decodeIdentity(body)
}

func decodeIdentity(body []byte) (string, int) {
	d := json.NewDecoder(bytes.NewReader(body))
	d.UseNumber()
	if !uniqueValue(d, 0) {
		return "", 503
	}
	if _, err := d.Token(); err != io.EOF {
		return "", 503
	}
	var me struct {
		ID     string `json:"Id"`
		Policy *struct {
			Disabled *bool `json:"IsDisabled"`
		} `json:"Policy"`
	}
	if err := json.Unmarshal(body, &me); err != nil {
		return "", 503
	}
	id := strings.ToLower(strings.ReplaceAll(me.ID, "-", ""))
	if !uuid.MatchString(me.ID) || id == "00000000000000000000000000000000" || me.Policy == nil || me.Policy.Disabled == nil || *me.Policy.Disabled {
		return "", 401
	}
	return id, 0
}

// encoding/json normally accepts duplicate keys (including case aliases).
// Check them before decoding the security-relevant identity fields.
func uniqueValue(d *json.Decoder, depth int) bool {
	if depth > 40 {
		return false
	}
	tok, err := d.Token()
	if err != nil {
		return false
	}
	switch tok {
	case json.Delim('{'):
		seen := map[string]bool{}
		for d.More() {
			t, err := d.Token()
			k, ok := t.(string)
			k = strings.ToLower(k)
			if err != nil || !ok || seen[k] || !uniqueValue(d, depth+1) {
				return false
			}
			seen[k] = true
		}
		end, err := d.Token()
		return err == nil && end == json.Delim('}')
	case json.Delim('['):
		for d.More() {
			if !uniqueValue(d, depth+1) {
				return false
			}
		}
		end, err := d.Token()
		return err == nil && end == json.Delim(']')
	default:
		return true
	}
}
