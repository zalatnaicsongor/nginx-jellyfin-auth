package jellyfingate

import (
	"net/http"
	"net/url"
	"regexp"
	"strings"
)

const uuidPattern = `(?:[a-f0-9]{32}|[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12})`

var uuid = regexp.MustCompile(`(?i)^` + uuidPattern + `$`)
var itemArt = regexp.MustCompile(`(?i)^/items/` + uuidPattern + `/images/(?:primary|art|backdrop|banner|logo|thumb|disc|box|boxrear|screenshot|menu|chapter|profile)(?:/[0-9]{1,8})?$`)
var userArt = regexp.MustCompile(`(?i)^/users/` + uuidPattern + `/images/(?:primary|profile)(?:/0)?$`)
var quickSecret = regexp.MustCompile(`(?i)^[0-9a-f]{64}$`)
var apiPath = regexp.MustCompile(`^/[a-zA-Z0-9._~+@/-]*$`)

func readMethod(m string) bool { return m == http.MethodGet || m == http.MethodHead }
func canonical(r *http.Request) string {
	p := r.URL.Path
	if p != r.URL.EscapedPath() || len(p) > 2048 || !apiPath.MatchString(p) || !clean(p) {
		return ""
	}
	return strings.ToLower(p)
}
func clean(p string) bool {
	if strings.Contains(p, "//") || strings.Contains(p, "\\") || hasControl(p) {
		return false
	}
	for seg := range strings.SplitSeq(p, "/") {
		if seg == "." || seg == ".." {
			return false
		}
	}
	return true
}
func imageKey(k string) bool {
	switch k {
	case "apikey", "width", "height", "maxwidth", "maxheight", "fillwidth", "fillheight", "quality", "blur", "unplayedcount", "imageindex", "percentplayed", "tag", "backgroundcolor", "foregroundlayer", "format":
		return true
	}
	return false
}
func publicRoute(m, p string, q url.Values) bool {
	for key := range q {
		if key != "apikey" && !(p == "/branding/splashscreen" && imageKey(key)) && !(p == "/quickconnect/connect" && key == "secret") {
			return false
		}
	}
	if m == http.MethodPost {
		switch p {
		case "/users/authenticatebyname", "/users/authenticatewithquickconnect", "/quickconnect/initiate", "/system/ping":
			return true
		}
	}
	if m != http.MethodGet {
		return false
	}
	switch p {
	case "/system/info/public", "/system/ping", "/getutctime", "/users/public", "/quickconnect/enabled", "/branding/configuration", "/branding/css", "/branding/css.css", "/branding/splashscreen":
		return true
	case "/quickconnect/connect":
		return len(q["secret"]) == 1 && quickSecret.MatchString(q.Get("secret"))
	}
	return false
}
func artwork(m, p string, q url.Values) bool {
	if !readMethod(m) {
		return false
	}
	for k, vs := range q {
		if len(vs) != 1 || !imageKey(k) {
			return false
		}
	}
	return p == "/userimage" || itemArt.MatchString(p) || userArt.MatchString(p)
}
