GO ?= go
export CGO_ENABLED=0
export GOTOOLCHAIN=local
.PHONY: build test check
build:
	@mkdir -p bin
	$(GO) build -mod=readonly -trimpath -buildvcs=false -ldflags="-s -w -buildid=" -o bin/caddy ./cmd/caddy
test:
	$(GO) test -mod=readonly ./...
check:
	test -z "$$(gofmt -l *.go cmd/caddy/*.go)"
	$(GO) vet -mod=readonly ./...
