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

// Verify a user, not merely a successful HTTP response or service API key.
func (s *runtimeState) identify(ctx context.Context, token, clientIP string) (string, int) {
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, s.origin.String()+"/Users/Me", nil)
	if err != nil {
		return "", http.StatusServiceUnavailable
	}
	s.setIdentityHeaders(req, clientIP, tokenAuthorization(token))
	req.Header.Set("Accept", "application/json")
	req.Header.Set("Accept-Encoding", "identity")
	res, err := s.oracle.Do(req)
	if err != nil {
		return "", http.StatusServiceUnavailable
	}
	defer res.Body.Close()
	return readIdentity(res)
}

func readIdentity(res *http.Response) (string, int) {
	// Failure of the oracle is distinct from an invalid session. Neither admits.
	switch res.StatusCode {
	case 400, 401, 403, 404:
		return "", http.StatusUnauthorized
	case http.StatusOK:
	default:
		return "", http.StatusServiceUnavailable
	}
	if !identityContent(res.Header) {
		return "", http.StatusServiceUnavailable
	}
	body, err := io.ReadAll(io.LimitReader(res.Body, identityCap+1))
	if err != nil || len(body) > identityCap || !utf8.Valid(body) {
		return "", http.StatusServiceUnavailable
	}
	return decodeIdentity(body)
}

func identityContent(h http.Header) bool {
	media, params, err := mime.ParseMediaType(h.Get("Content-Type"))
	if err != nil || media != "application/json" || len(params) > 1 || len(params) == 1 && !strings.EqualFold(params["charset"], "utf-8") {
		return false
	}
	encoding := h.Get("Content-Encoding")
	return encoding == "" || strings.EqualFold(encoding, "identity")
}

type userIdentity struct {
	ID     string `json:"Id"`
	Policy *struct {
		Disabled *bool `json:"IsDisabled"`
	} `json:"Policy"`
}

func (me userIdentity) enabledID() string {
	id := strings.ToLower(strings.ReplaceAll(me.ID, "-", ""))
	if !uuid.MatchString(me.ID) || id == "00000000000000000000000000000000" {
		return ""
	}
	if me.Policy == nil || me.Policy.Disabled == nil || *me.Policy.Disabled {
		return ""
	}
	return id
}

func decodeIdentity(body []byte) (string, int) {
	if !uniqueJSON(body) {
		return "", http.StatusServiceUnavailable
	}
	var me userIdentity
	if err := json.Unmarshal(body, &me); err != nil {
		return "", http.StatusServiceUnavailable
	}
	id := me.enabledID()
	if id == "" {
		return "", http.StatusUnauthorized
	}
	return id, 0
}

// encoding/json normally accepts duplicate keys (including case aliases).
// Check them before decoding the security-relevant identity fields.
func uniqueJSON(body []byte) bool {
	d := json.NewDecoder(bytes.NewReader(body))
	d.UseNumber()
	if !uniqueValue(d, 0) {
		return false
	}
	_, err := d.Token()
	return err == io.EOF
}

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
		return uniqueObject(d, depth)
	case json.Delim('['):
		return uniqueArray(d, depth)
	default:
		return true
	}
}

func uniqueObject(d *json.Decoder, depth int) bool {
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
}

func uniqueArray(d *json.Decoder, depth int) bool {
	for d.More() {
		if !uniqueValue(d, depth+1) {
			return false
		}
	}
	end, err := d.Token()
	return err == nil && end == json.Delim(']')
}
