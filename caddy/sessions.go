package jellyfingate

import (
	"crypto/rand"
	"encoding/hex"
	"net/http"
	"strings"
	"sync"
	"time"
)

const cookieName = "__Host-jfgw"

type browserSession struct {
	token, userID string
	expires       time.Time
}
type sessions struct {
	sync.Mutex
	values map[string]browserSession
	ttl    time.Duration
	sweep  time.Time
}

func (s *sessions) lookup(key string) (browserSession, bool) {
	s.Lock()
	defer s.Unlock()
	v, ok := s.values[key]
	if !ok {
		return browserSession{}, false
	}
	if !time.Now().Before(v.expires) {
		delete(s.values, key)
		return browserSession{}, false
	}
	return v, true
}
func (s *sessions) forget(key string) { s.Lock(); defer s.Unlock(); delete(s.values, key) }
func (s *sessions) issue(token, userID string) string {
	s.Lock()
	defer s.Unlock()
	now := time.Now()
	if now.After(s.sweep) {
		for k, v := range s.values {
			if !now.Before(v.expires) {
				delete(s.values, k)
			}
		}
		s.sweep = now.Add(time.Minute)
	}
	if s.ttl == 0 || len(s.values) >= 4096 {
		return ""
	}
	var b [24]byte
	rand.Read(b[:])
	key := hex.EncodeToString(b[:])
	s.values[key] = browserSession{token, userID, now.Add(s.ttl)}
	return key
}
func browserID(h http.Header) string {
	var result string
	for _, line := range h.Values("Cookie") {
		if len(line) > 8192 {
			return ""
		}
		for c := range strings.SplitSeq(line, ";") {
			k, v, ok := strings.Cut(strings.TrimSpace(c), "=")
			if k != cookieName {
				continue
			}
			if !ok || result != "" || len(v) != 48 || strings.ToLower(v) != v {
				return ""
			}
			if _, err := hex.DecodeString(v); err != nil {
				return ""
			}
			result = v
		}
	}
	return result
}
func sameSite(h http.Header, publicOrigin string) bool {
	site, e1 := single(h, "Sec-Fetch-Site")
	mode, e2 := single(h, "Sec-Fetch-Mode")
	origin, e3 := single(h, "Origin")
	if e1 != nil || e2 != nil || e3 != nil || site != "same-origin" || origin != "" && origin != publicOrigin {
		return false
	}
	switch mode {
	case "same-origin", "cors", "no-cors", "navigate":
		return true
	}
	return false
}
func setCookie(h http.Header, key string, age int) {
	c := &http.Cookie{Name: cookieName, Value: key, Path: "/", MaxAge: age, Secure: true, HttpOnly: true, SameSite: http.SameSiteStrictMode}
	h.Add("Set-Cookie", c.String())
}
