// Package jellyfingate adds a terminal Caddy HTTP handler for trusted households.
// Authentication is local middleware; Caddy's native reverse_proxy streams media.
package jellyfingate

import (
	"net/http"
	"net/netip"
	"net/url"
	"time"

	"github.com/caddyserver/caddy/v2"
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

func (g *Gate) Provision(ctx caddy.Context) error {
	cfg, err := g.validatedConfig()
	if err != nil {
		return err
	}
	s, err := g.newRuntime(cfg)
	if err != nil {
		return err
	}
	s.proxy = &reverseproxy.Handler{
		Upstreams:     reverseproxy.UpstreamPool{&reverseproxy.Upstream{Dial: cfg.origin.Host}},
		Transport:     s,
		FlushInterval: -1,
	}
	if err := s.proxy.Provision(ctx); err != nil {
		s.assets.close()
		return err
	}
	g.state = s
	return nil
}

func (g *Gate) newRuntime(cfg runtimeConfig) (*runtimeState, error) {
	transport, err := originTransport(cfg.origin.Scheme, g.OriginCA)
	if err != nil {
		return nil, err
	}
	clients, err := g.loadAssets()
	if err != nil {
		return nil, err
	}
	return &runtimeState{
		origin: cfg.origin, public: cfg.public, peer: cfg.peer, port: cfg.port,
		transport: transport,
		oracle:    &http.Client{Timeout: 4 * time.Second, Transport: transport, CheckRedirect: refuseRedirect},
		sessions:  sessions{values: map[string]browserSession{}, ttl: cfg.cookieTTL},
		assets:    clients,
		limit:     admissionLimit{perIP: map[string]int{}},
		maxBody:   cfg.maxBody,
	}, nil
}

func refuseRedirect(*http.Request, []*http.Request) error {
	return http.ErrUseLastResponse
}

func (g *Gate) Cleanup() error {
	if s := g.state; s != nil {
		s.transport.CloseIdleConnections()
		s.assets.close()
		return s.proxy.Cleanup()
	}
	return nil
}

var _ caddy.Provisioner = (*Gate)(nil)
var _ caddy.CleanerUpper = (*Gate)(nil)
var _ caddyhttp.MiddlewareHandler = (*Gate)(nil)
