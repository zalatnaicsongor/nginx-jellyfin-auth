FROM golang:1.26.12-bookworm@sha256:d82c8c8dab5c865232fec0667bc1d1e7796800739ec1cac0c9ba88dd744adeb0 AS build
WORKDIR /src
COPY go.mod go.sum ./
RUN go mod download && go mod verify
COPY . .
RUN make build

# A static executable, no shell and no package manager. Supply certificates
# explicitly and mount private config/assets read-only; see the example.
FROM scratch
COPY --from=build /src/bin/caddy /usr/bin/caddy
USER 65532:65532
ENV XDG_DATA_HOME=/data XDG_CONFIG_HOME=/config
ENTRYPOINT ["/usr/bin/caddy"]
CMD ["run","--config","/etc/caddy/Caddyfile","--adapter","caddyfile"]
