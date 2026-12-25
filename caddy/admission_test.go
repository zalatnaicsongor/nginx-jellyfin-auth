package jellyfingate

import (
	"context"
	"net/http"
	"net/http/httptest"
	"testing"
)

func TestClassify(t *testing.T) {
	for _, tc := range []struct {
		name, path, auth string
		public           bool
		status           int
	}{
		{"public", "/System/Info/Public", "", true, 0},
		{"protected", "/System/Info", "", false, 0},
		{"encoded public path", "/System%2FInfo/Public", "", false, 0},
		{"ambiguous key", "/Items?ApiKey=" + tokenA + "&APIKEY=" + tokenA, "", false, 400},
		{"malformed header", "/Items", "Bearer " + tokenA, false, 403},
		{"public placeholder", "/System/Info/Public?ApiKey=null", "", true, 0},
	} {
		t.Run(tc.name, func(t *testing.T) {
			r := httptest.NewRequest(http.MethodGet, tc.path, nil)
			if tc.auth != "" {
				r.Header.Set("Authorization", tc.auth)
			}
			a, status := classify(r)
			if a.public != tc.public || status != tc.status {
				t.Fatalf("public %v status %d", a.public, status)
			}
		})
	}
}

const admittedUser = "00112233445566778899aabbccddeeff"

func TestPrivateAdmission(t *testing.T) {
	for _, tc := range []struct {
		name, path, method, explicit        string
		same, known                         bool
		oracleUser                          string
		oracleStatus, wantStatus, wantCalls int
		wantToken                           string
	}{
		{"explicit", "/Items", "GET", tokenA, false, false, admittedUser, 0, 0, 1, tokenA},
		{"invalid explicit never uses cookie", "/UserImage", "GET", tokenB, true, true, "", 401, 401, 1, tokenB},
		{"cookie artwork", "/UserImage", "GET", "", true, true, admittedUser, 0, 0, 1, tokenA},
		{"cookie user mismatch", "/UserImage", "GET", "", true, true, "other-user", 0, 401, 1, tokenA},
		{"cookie oracle failure", "/UserImage", "HEAD", "", true, true, "", 503, 503, 1, tokenA},
		{"cookie not state-changing", "/UserImage", "POST", "", true, true, admittedUser, 0, 401, 0, ""},
		{"cookie not generic API", "/Items", "GET", "", true, true, admittedUser, 0, 401, 0, ""},
		{"cookie not cross-site", "/UserImage", "GET", "", false, true, admittedUser, 0, 401, 0, ""},
		{"cookie not anonymous", "/UserImage", "GET", "", true, false, admittedUser, 0, 401, 0, ""},
	} {
		t.Run(tc.name, func(t *testing.T) {
			r := httptest.NewRequest(tc.method, tc.path, nil)
			if tc.explicit != "" {
				r.Header.Set("Authorization", tokenAuthorization(tc.explicit))
			}
			a, status := classify(r)
			if status != 0 {
				t.Fatal("classify", status)
			}
			browser := browserContext{sameOrigin: tc.same, known: tc.known, session: browserSession{token: tokenA, userID: admittedUser}}
			calls := 0
			verify := func(_ context.Context, token, ip string) (string, int) {
				calls++
				if token != tc.wantToken || ip != "192.0.2.3" {
					t.Error("wrong credential or address")
				}
				return tc.oracleUser, tc.oracleStatus
			}
			d, status := a.verify(t.Context(), "192.0.2.3", browser, verify)
			if status != tc.wantStatus || calls != tc.wantCalls {
				t.Fatalf("status %d calls %d", status, calls)
			}
			if status == 0 && d.cred.authorization != tokenAuthorization(tc.wantToken) {
				t.Fatal("wrong canonical authority")
			}
		})
	}
}

func TestBrowserUpdatePlans(t *testing.T) {
	b := browserContext{sameOrigin: true, key: "opaque", known: true, session: browserSession{token: tokenA, userID: admittedUser}}
	for _, tc := range []struct {
		name, method, path, token, user string
		same                            bool
		want                            cookieUpdate
	}{
		{"unchanged", "GET", "/Users/Me", tokenA, admittedUser, true, cookieUpdate{}},
		{"switch token", "GET", "/Users/Me", tokenB, admittedUser, true, cookieUpdate{drop: "opaque", token: tokenB, user: admittedUser}},
		{"switch on write", "POST", "/Items", tokenB, admittedUser, true, cookieUpdate{drop: "opaque"}},
		{"logout", "POST", "/sessions/logout", tokenA, admittedUser, true, cookieUpdate{drop: "opaque"}},
		{"cross-site", "GET", "/Users/Me", tokenB, admittedUser, false, cookieUpdate{}},
	} {
		t.Run(tc.name, func(t *testing.T) {
			ctx := b
			ctx.sameOrigin = tc.same
			got := ctx.afterExplicit(tc.method, tc.path, tc.token, tc.user)
			if got != tc.want {
				t.Errorf("unexpected cookie plan")
			}
		})
	}
	if b.afterPublic("/users/authenticatebyname").drop != "opaque" {
		t.Fatal("login does not clear old cookie")
	}
	if b.afterPublic("/system/info/public") != (cookieUpdate{}) {
		t.Fatal("bootstrap touched cookie")
	}
}
