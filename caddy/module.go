// Package jellyfingate adds a terminal Caddy HTTP handler for trusted households.
// Authentication is local middleware; media streaming uses Go's reverse proxy.
package jellyfingate

import (
	"crypto/tls"
	"crypto/x509"
	"errors"
	"fmt"
	"net"
	"net/http"
	"net/netip"
	"net/url"
	"os"
	"regexp"
	"strconv"
	"strings"
	"sync"
	"time"

	"github.com/caddyserver/caddy/v2"
	"github.com/caddyserver/caddy/v2/caddyconfig/caddyfile"
	"github.com/caddyserver/caddy/v2/caddyconfig/httpcaddyfile"
	"github.com/caddyserver/caddy/v2/modules/caddyhttp"
	"github.com/caddyserver/caddy/v2/modules/caddyhttp/reverseproxy"
)

func init() {
	caddy.RegisterModule(Gate{})
	httpcaddyfile.RegisterHandlerDirective("jellyfin_gate", func(h httpcaddyfile.Helper) (caddyhttp.MiddlewareHandler, error) {
		g := new(Gate)
		return g, g.UnmarshalCaddyfile(h.Dispenser)
	})
	httpcaddyfile.RegisterDirectiveOrder("jellyfin_gate", httpcaddyfile.Before, "reverse_proxy")
}

type Gate struct {
	Upstream     string `json:"upstream"`
	PublicOrigin string `json:"public_origin"`
	TrustedPeer  string `json:"trusted_peer,omitempty"`
	OriginCA     string `json:"origin_ca,omitempty"`
	WebRoot      string `json:"web_root,omitempty"`
	MoonfinRoot  string `json:"moonfin_root,omitempty"`
	LitefinRoot  string `json:"litefin_root,omitempty"`
	CookieTTL    *int   `json:"cookie_ttl,omitempty"`
	MaxBodyMiB   int    `json:"max_body_mib,omitempty"`
	state        *runtimeState
}

func (Gate) CaddyModule() caddy.ModuleInfo {
	return caddy.ModuleInfo{ID: "http.handlers.jellyfin_gate", New: func() caddy.Module { return new(Gate) }}
}

func (g *Gate) UnmarshalCaddyfile(d *caddyfile.Dispenser) error {
	for d.Next() {
		if !d.Args(&g.Upstream) || d.NextArg() {
			return d.ArgErr()
		}
		seen := map[string]bool{}
		for nest := d.Nesting(); d.NextBlock(nest); {
			k := d.Val()
			var v string
			if seen[k] || !d.Args(&v) || d.NextArg() {
				return d.ArgErr()
			}
			seen[k] = true
			switch k {
			case "public_origin":
				g.PublicOrigin = v
			case "trusted_peer":
				g.TrustedPeer = v
			case "origin_ca":
				g.OriginCA = v
			case "web_root":
				g.WebRoot = v
			case "moonfin_root":
				g.MoonfinRoot = v
			case "litefin_root":
				g.LitefinRoot = v
			case "cookie_ttl":
				i, err := strconv.Atoi(v)
				if err != nil {
					return d.Err("integer seconds required")
				}
				g.CookieTTL = &i
			case "max_body_mib":
				i, err := strconv.Atoi(v)
				if err != nil {
					return d.Err("integer MiB required")
				}
				g.MaxBodyMiB = i
			default:
				return d.Errf("unknown jellyfin_gate option: %s", k)
			}
		}
	}
	return nil
}

type runtimeState struct {
	origin, public *url.URL
	proxy          *reverseproxy.Handler
	peer           netip.Addr
	port           string
	oracle         *http.Client
	transport      *http.Transport
	sessions       sessions
	assets         assets
	limit          admissionLimit
	maxBody        int64
}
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

var publicName = regexp.MustCompile(`^[a-z0-9](?:[a-z0-9.-]{0,251}[a-z0-9])?$`)

func fixedURL(raw string) (*url.URL, error) {
	u, e := url.Parse(raw)
	if e != nil || u.Host == "" || u.User != nil || !(u.Scheme == "http" || u.Scheme == "https") || u.Path != "" || u.ForceQuery || u.RawQuery != "" || u.Fragment != "" || u.Scheme+"://"+u.Host != raw {
		return nil, errors.New("expected absolute HTTP(S) origin with no path, userinfo, query or fragment")
	}
	return u, nil
}
func (g *Gate) Provision(ctx caddy.Context) error {
	o, err := fixedURL(g.Upstream)
	if err != nil {
		return err
	}
	op, err := netip.ParseAddrPort(o.Host)
	if err != nil || !op.Addr().Is4() || (!op.Addr().IsPrivate() && !op.Addr().IsLoopback()) || op.Port() == 0 {
		return errors.New("Jellyfin origin must be fixed private IPv4:port")
	}
	p, err := fixedURL(g.PublicOrigin)
	if err != nil {
		return err
	}
	if strings.EqualFold(o.Host, p.Host) {
		return errors.New("gateway and Jellyfin origin must be distinct")
	}
	if !publicName.MatchString(p.Hostname()) || strings.Contains(p.Hostname(), "..") {
		return errors.New("invalid public hostname")
	}
	port := p.Port()
	if port == "" {
		if p.Scheme == "https" {
			port = "443"
		} else {
			port = "80"
		}
	}
	n, e := strconv.Atoi(port)
	if e != nil || n < 1 || n > 65535 {
		return errors.New("invalid external port")
	}
	var peer netip.Addr
	if g.TrustedPeer != "" {
		peer, err = netip.ParseAddr(strings.TrimSuffix(g.TrustedPeer, "/32"))
		if err != nil || !peer.Is4() || !peer.IsValid() || peer.IsUnspecified() || peer.IsMulticast() || p.Scheme != "https" {
			return errors.New("trusted_peer needs one exact IPv4 peer and public HTTPS")
		}
	} else if ip, err := netip.ParseAddr(p.Hostname()); err != nil || !ip.IsLoopback() {
		return errors.New("public deployment requires trusted_peer; direct test mode is loopback-only")
	}
	ttl := 900
	if g.CookieTTL != nil {
		ttl = *g.CookieTTL
	}
	if ttl < 0 || ttl > 3600 {
		return errors.New("cookie_ttl must be 0..3600 seconds")
	}
	if p.Scheme != "https" {
		ttl = 0
	}
	size := g.MaxBodyMiB
	if size == 0 {
		size = 32
	}
	if size < 1 || size > 1024 {
		return errors.New("max_body_mib must be 1..1024")
	}
	transport := &http.Transport{Proxy: nil, DialContext: (&net.Dialer{Timeout: 4 * time.Second, KeepAlive: 30 * time.Second}).DialContext, DisableCompression: true, MaxIdleConnsPerHost: 32, IdleConnTimeout: 90 * time.Second, TLSHandshakeTimeout: 4 * time.Second, ResponseHeaderTimeout: 2 * time.Minute, MaxResponseHeaderBytes: 1 << 20}
	if o.Scheme == "https" {
		ca, err := os.ReadFile(g.OriginCA)
		if err != nil {
			return fmt.Errorf("read origin CA: %w", err)
		}
		pool := x509.NewCertPool()
		if !pool.AppendCertsFromPEM(ca) {
			return errors.New("invalid origin CA")
		}
		transport.TLSClientConfig = &tls.Config{RootCAs: pool, MinVersion: tls.VersionTLS12}
	} else if g.OriginCA != "" {
		return errors.New("origin_ca requires HTTPS")
	}
	s := &runtimeState{origin: o, public: p, peer: peer, port: port, transport: transport,
		oracle:   &http.Client{Timeout: 4 * time.Second, Transport: transport, CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }},
		sessions: sessions{values: map[string]browserSession{}, ttl: time.Duration(ttl) * time.Second}, assets: assets{files: map[string]asset{}, redirects: map[string]string{}}, limit: admissionLimit{perIP: map[string]int{}}, maxBody: int64(size) << 20}
	for _, mount := range []struct{ dir, prefix string }{{g.WebRoot, "/web/"}, {g.MoonfinRoot, "/Moonfin/Web/"}, {g.LitefinRoot, "/litefin/"}} {
		if err := s.assets.mount(mount.dir, mount.prefix); err != nil {
			s.assets.close()
			return err
		}
	}
	s.proxy = &reverseproxy.Handler{Upstreams: reverseproxy.UpstreamPool{&reverseproxy.Upstream{Dial: o.Host}}, Transport: s, FlushInterval: -1}
	if err := s.proxy.Provision(ctx); err != nil {
		s.assets.close()
		return err
	}
	g.state = s
	return nil
}
func (g *Gate) Cleanup() error {
	if s := g.state; s != nil {
		s.transport.CloseIdleConnections()
		s.assets.close()
		return s.proxy.Cleanup()
	}
	return nil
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

var _ caddy.Provisioner = (*Gate)(nil)
var _ caddy.CleanerUpper = (*Gate)(nil)
var _ caddyhttp.MiddlewareHandler = (*Gate)(nil)
