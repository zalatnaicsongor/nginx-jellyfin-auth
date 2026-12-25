// Build the standard Caddy server with the Jellyfin identity gate linked in.
package main

import (
	caddycmd "github.com/caddyserver/caddy/v2/cmd"
	_ "github.com/caddyserver/caddy/v2/modules/standard"
	_ "github.com/zalatnaicsongor/nginx-jellyfin-auth/caddy"
)

func main() { caddycmd.Main() }
