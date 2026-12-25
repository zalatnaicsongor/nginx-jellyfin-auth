package jellyfingate

import (
	"net/http"
	"net/netip"
	"sync"
)

type admissionLimit struct {
	sync.Mutex
	total int
	perIP map[string]int
}

func (l *admissionLimit) acquire(ip string) bool {
	l.Lock()
	defer l.Unlock()
	if l.total >= 128 || l.perIP[ip] >= 32 {
		return false
	}
	l.total++
	l.perIP[ip]++
	return true
}
func (l *admissionLimit) release(ip string) {
	l.Lock()
	defer l.Unlock()
	l.total--
	l.perIP[ip]--
	if l.perIP[ip] == 0 {
		delete(l.perIP, ip)
	}
}

func (s *runtimeState) clientIP(r *http.Request) (string, bool) {
	if r.Host != s.public.Host && !(s.public.Scheme == "https" && s.public.Port() == "" && r.Host == s.public.Host+":443") {
		return "", false
	}
	if (r.TLS != nil) != (s.public.Scheme == "https") {
		return "", false
	}
	remote, err := netip.ParseAddrPort(r.RemoteAddr)
	if err != nil {
		return "", false
	}
	peer := remote.Addr().Unmap()
	if !s.peer.IsValid() {
		return peer.String(), peer.IsLoopback()
	}
	raw, err := single(r.Header, "CF-Connecting-IP")
	if peer != s.peer || err != nil {
		return "", false
	}
	ip, err := netip.ParseAddr(raw)
	if err != nil || ip.Zone() != "" || ip.IsUnspecified() || ip.IsMulticast() || ip.Unmap() == peer {
		return "", false
	}
	return ip.Unmap().String(), true
}
func (s *runtimeState) setIdentityHeaders(r *http.Request, ip, auth string) {
	r.Host = s.public.Host
	r.Header.Set("X-Forwarded-For", ip)
	r.Header.Set("X-Forwarded-Host", s.public.Host)
	r.Header.Set("X-Forwarded-Proto", s.public.Scheme)
	r.Header.Set("X-Forwarded-Port", s.port)
	if auth != "" {
		r.Header.Set("Authorization", auth)
	}
}
