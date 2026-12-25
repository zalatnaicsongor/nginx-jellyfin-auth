package jellyfingate

import (
	"context"
	"net/http"
	"net/url"
)

// The authorization result carries the checked authority only within the
// request context, until the final origin transport. No cached decision.
type decision struct {
	ip     string
	cred   credentials
	cookie cookieUpdate
}

type admission struct {
	method, path string
	query        url.Values
	cred         credentials
	public       bool
}

type verifyUser func(context.Context, string, string) (string, int)

func classify(r *http.Request) (admission, int) {
	q, err := parseQuery(r.URL.RawQuery)
	if err != nil {
		return admission{}, http.StatusBadRequest
	}
	path := canonical(r)
	public := publicRoute(r.Method, path, q)
	cred, err := parseCredentials(r.Header, q, r.URL.RawQuery, public)
	if err != nil {
		return admission{}, http.StatusForbidden
	}
	return admission{method: r.Method, path: path, query: q, cred: cred, public: public}, 0
}

func (s *runtimeState) authorize(r *http.Request, ip string) (decision, int) {
	a, status := classify(r)
	if status != 0 {
		return decision{}, status
	}
	browser := s.browserContext(r.Header)
	if a.public {
		return decision{ip: ip, cred: a.cred, cookie: browser.afterPublic(a.path)}, 0
	}
	return a.verify(r.Context(), ip, browser, s.identify)
}

// Private admissions have exactly one identity lookup, including artwork
// authenticated by a scoped cookie. A failed explicit token never falls back.
func (a admission) verify(ctx context.Context, ip string, browser browserContext, identify verifyUser) (decision, int) {
	d := decision{ip: ip, cred: a.cred}
	if d.cred.token == "" {
		return a.verifyArtwork(ctx, d, browser, identify)
	}
	id, status := identify(ctx, d.cred.token, ip)
	if status != 0 {
		return d, status
	}
	d.cookie = browser.afterExplicit(a.method, a.path, d.cred.token, id)
	return d, 0
}

func (a admission) verifyArtwork(ctx context.Context, d decision, browser browserContext, identify verifyUser) (decision, int) {
	if !browser.sameOrigin || !browser.known || !artwork(a.method, a.path, a.query) {
		return d, http.StatusUnauthorized
	}
	token := browser.session.token
	id, status := identify(ctx, token, d.ip)
	if status != 0 {
		return d, status
	}
	if id != browser.session.userID {
		return d, http.StatusUnauthorized
	}
	d.cred.authorization = tokenAuthorization(token)
	return d, 0
}
