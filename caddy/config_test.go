package jellyfingate

import (
	"testing"
	"time"

	"github.com/caddyserver/caddy/v2/caddyconfig/caddyfile"
)

func TestValidatedConfig(t *testing.T) {
	for _, tc := range []struct {
		name, origin, public, peer string
		valid                      bool
	}{
		{"connector", "http://192.168.1.1:8096", "https://jellyfin.example", "192.168.1.2/32", true},
		{"direct TLS", "http://127.0.0.1:8096", "https://127.0.0.1:8443", "", true},
		{"direct HTTP", "http://127.0.0.1:8096", "http://127.0.0.1:8443", "", true},
		{"connector without TLS", "http://127.0.0.1:8096", "http://jellyfin.example", "192.168.1.2", false},
		{"public without connector", "http://127.0.0.1:8096", "https://jellyfin.example", "", false},
		{"public upstream", "http://1.1.1.1:8096", "https://jellyfin.example", "192.168.1.2", false},
		{"origin path", "http://127.0.0.1:8096/web", "https://jellyfin.example", "192.168.1.2", false},
		{"broad peer subnet", "http://127.0.0.1:8096", "https://jellyfin.example", "192.168.1.0/24", false},
		{"same authority", "http://127.0.0.1:8096", "https://127.0.0.1:8096", "", false},
	} {
		t.Run(tc.name, func(t *testing.T) {
			g := Gate{Upstream: tc.origin, PublicOrigin: tc.public, TrustedPeer: tc.peer}
			cfg, err := g.validatedConfig()
			if (err == nil) != tc.valid {
				t.Fatal("unexpected configuration acceptance")
			}
			if tc.valid && cfg.maxBody != 32<<20 {
				t.Fatal("upload default changed")
			}
		})
	}
}

func TestResourceDefaults(t *testing.T) {
	ttl, body, err := resourceLimits(nil, 0, "https")
	if err != nil || ttl != 900*time.Second || body != 32<<20 {
		t.Fatal("unexpected defaults")
	}
	disabled := 0
	ttl, body, err = resourceLimits(&disabled, 1, "https")
	if err != nil || ttl != 0 || body != 1<<20 {
		t.Fatal("explicit limits")
	}
	ttl, _, err = resourceLimits(nil, 0, "http")
	if err != nil || ttl != 0 {
		t.Fatal("HTTP must disable cookies")
	}
	invalid := 3601
	if _, _, err = resourceLimits(&invalid, 32, "https"); err == nil {
		t.Fatal("oversized TTL")
	}
	if _, _, err = resourceLimits(nil, 1025, "https"); err == nil {
		t.Fatal("oversized upload limit")
	}
}

func TestCaddyfileOptions(t *testing.T) {
	const text = `jellyfin_gate http://127.0.0.1:8096 {
  public_origin https://jellyfin.example
  trusted_peer 127.0.0.1
  cookie_ttl 0
  max_body_mib 64
 }`
	g := new(Gate)
	if err := g.UnmarshalCaddyfile(caddyfile.NewTestDispenser(text)); err != nil {
		t.Fatal(err)
	}
	cfg, err := g.validatedConfig()
	if err != nil || cfg.cookieTTL != 0 || cfg.maxBody != 64<<20 {
		t.Fatal("valid option did not map")
	}
	for _, input := range []string{"cookie_ttl nonsense", "unknown_option value", "cookie_ttl 5\n cookie_ttl 5"} {
		d := caddyfile.NewTestDispenser("jellyfin_gate http://127.0.0.1:8096 {\n " + input + "\n }")
		if new(Gate).UnmarshalCaddyfile(d) == nil {
			t.Error("invalid Caddyfile accepted")
		}
	}
}
