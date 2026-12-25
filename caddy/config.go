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
	"time"

	"github.com/caddyserver/caddy/v2/caddyconfig/caddyfile"
)

func (g *Gate) UnmarshalCaddyfile(d *caddyfile.Dispenser) error {
	for d.Next() {
		if !d.Args(&g.Upstream) || d.NextArg() {
			return d.ArgErr()
		}
		seen := map[string]bool{}
		for nest := d.Nesting(); d.NextBlock(nest); {
			key := d.Val()
			var value string
			if seen[key] || !d.Args(&value) || d.NextArg() {
				return d.ArgErr()
			}
			seen[key] = true
			if err := g.setOption(d, key, value); err != nil {
				return err
			}
		}
	}
	return nil
}

func (g *Gate) setOption(d *caddyfile.Dispenser, key, value string) error {
	paths := map[string]*string{
		"public_origin": &g.PublicOrigin, "trusted_peer": &g.TrustedPeer,
		"origin_ca": &g.OriginCA, "web_root": &g.WebRoot,
		"moonfin_root": &g.MoonfinRoot, "litefin_root": &g.LitefinRoot,
	}
	if target, ok := paths[key]; ok {
		*target = value
		return nil
	}
	switch key {
	case "cookie_ttl":
		i, err := strconv.Atoi(value)
		if err != nil {
			return d.Err("integer seconds required")
		}
		g.CookieTTL = &i
	case "max_body_mib":
		i, err := strconv.Atoi(value)
		if err != nil {
			return d.Err("integer MiB required")
		}
		g.MaxBodyMiB = i
	default:
		return d.Errf("unknown jellyfin_gate option: %s", key)
	}
	return nil
}

type runtimeConfig struct {
	origin, public *url.URL
	peer           netip.Addr
	port           string
	cookieTTL      time.Duration
	maxBody        int64
}

func (g *Gate) validatedConfig() (runtimeConfig, error) {
	var cfg runtimeConfig
	var err error
	if cfg.origin, err = privateOrigin(g.Upstream); err != nil {
		return cfg, err
	}
	if cfg.public, cfg.port, err = publicOrigin(g.PublicOrigin); err != nil {
		return cfg, err
	}
	if strings.EqualFold(cfg.origin.Host, cfg.public.Host) {
		return cfg, errors.New("gateway and Jellyfin origin must be distinct")
	}
	if cfg.peer, err = trustedPeer(g.TrustedPeer, cfg.public); err != nil {
		return cfg, err
	}
	cfg.cookieTTL, cfg.maxBody, err = resourceLimits(g.CookieTTL, g.MaxBodyMiB, cfg.public.Scheme)
	return cfg, err
}

func fixedURL(raw string) (*url.URL, error) {
	u, err := url.Parse(raw)
	if err != nil || u.Host == "" || u.User != nil || !(u.Scheme == "http" || u.Scheme == "https") || u.Path != "" || u.ForceQuery || u.RawQuery != "" || u.Fragment != "" || u.Scheme+"://"+u.Host != raw {
		return nil, errors.New("expected absolute HTTP(S) origin with no path, userinfo, query or fragment")
	}
	return u, nil
}

func privateOrigin(raw string) (*url.URL, error) {
	o, err := fixedURL(raw)
	if err != nil {
		return nil, err
	}
	op, err := netip.ParseAddrPort(o.Host)
	if err != nil || !op.Addr().Is4() || (!op.Addr().IsPrivate() && !op.Addr().IsLoopback()) || op.Port() == 0 {
		return nil, errors.New("Jellyfin origin must be fixed private IPv4:port")
	}
	return o, nil
}

var publicName = regexp.MustCompile(`^[a-z0-9](?:[a-z0-9.-]{0,251}[a-z0-9])?$`)

func publicOrigin(raw string) (*url.URL, string, error) {
	p, err := fixedURL(raw)
	if err != nil {
		return nil, "", err
	}
	if !publicName.MatchString(p.Hostname()) || strings.Contains(p.Hostname(), "..") {
		return nil, "", errors.New("invalid public hostname")
	}
	port := p.Port()
	if port == "" {
		port = "80"
		if p.Scheme == "https" {
			port = "443"
		}
	}
	n, err := strconv.Atoi(port)
	if err != nil || n < 1 || n > 65535 {
		return nil, "", errors.New("invalid external port")
	}
	return p, port, nil
}

func trustedPeer(raw string, public *url.URL) (netip.Addr, error) {
	if raw == "" {
		ip, err := netip.ParseAddr(public.Hostname())
		if err != nil || !ip.IsLoopback() {
			return netip.Addr{}, errors.New("public deployment requires trusted_peer; direct test mode is loopback-only")
		}
		return netip.Addr{}, nil
	}
	peer, err := netip.ParseAddr(strings.TrimSuffix(raw, "/32"))
	if err != nil || !peer.Is4() || !peer.IsValid() || peer.IsUnspecified() || peer.IsMulticast() || public.Scheme != "https" {
		return netip.Addr{}, errors.New("trusted_peer needs one exact IPv4 peer and public HTTPS")
	}
	return peer, nil
}

func resourceLimits(cookieTTL *int, maxBodyMiB int, scheme string) (time.Duration, int64, error) {
	ttl := 900
	if cookieTTL != nil {
		ttl = *cookieTTL
	}
	if ttl < 0 || ttl > 3600 {
		return 0, 0, errors.New("cookie_ttl must be 0..3600 seconds")
	}
	if scheme != "https" {
		ttl = 0
	}
	size := maxBodyMiB
	if size == 0 {
		size = 32
	}
	if size < 1 || size > 1024 {
		return 0, 0, errors.New("max_body_mib must be 1..1024")
	}
	return time.Duration(ttl) * time.Second, int64(size) << 20, nil
}

func originTransport(scheme, caFile string) (*http.Transport, error) {
	tlsConfig, err := originTLS(scheme, caFile)
	if err != nil {
		return nil, err
	}
	return &http.Transport{
		Proxy:                  nil,
		DialContext:            (&net.Dialer{Timeout: 4 * time.Second, KeepAlive: 30 * time.Second}).DialContext,
		DisableCompression:     true,
		MaxIdleConnsPerHost:    32,
		IdleConnTimeout:        90 * time.Second,
		TLSHandshakeTimeout:    4 * time.Second,
		ResponseHeaderTimeout:  2 * time.Minute,
		MaxResponseHeaderBytes: 1 << 20,
		TLSClientConfig:        tlsConfig,
	}, nil
}

func originTLS(scheme, caFile string) (*tls.Config, error) {
	if scheme != "https" {
		if caFile != "" {
			return nil, errors.New("origin_ca requires HTTPS")
		}
		return nil, nil
	}
	ca, err := os.ReadFile(caFile)
	if err != nil {
		return nil, fmt.Errorf("read origin CA: %w", err)
	}
	pool := x509.NewCertPool()
	if !pool.AppendCertsFromPEM(ca) {
		return nil, errors.New("invalid origin CA")
	}
	return &tls.Config{RootCAs: pool, MinVersion: tls.VersionTLS12}, nil
}
