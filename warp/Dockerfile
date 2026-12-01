# Cloudflare WARP -> local SOCKS5. Gives YouTube a clean Cloudflare egress
# IP so yt-dlp stops seeing "Sign in to confirm you're not a bot" from the
# server's datacenter address. Userspace WireGuard: no NET_ADMIN, no TUN.
ARG GO_VERSION=1.27
FROM golang:${GO_VERSION}-alpine AS build
ARG WGCF_VERSION=v2.3.1
ARG WIREPROXY_VERSION=v1.1.3
ENV CGO_ENABLED=0 GOBIN=/out
RUN go install -trimpath -ldflags="-s -w" "github.com/ViRb3/wgcf/v2@${WGCF_VERSION}" \
 && go install -trimpath -ldflags="-s -w" "github.com/windtf/wireproxy/cmd/wireproxy@${WIREPROXY_VERSION}"

FROM alpine:3.21
RUN apk add --no-cache ca-certificates curl
COPY --from=build /out/wgcf /out/wireproxy /usr/local/bin/
COPY --chmod=755 entrypoint.sh /entrypoint.sh
ENV SOCKS_ADDR=0.0.0.0:1081
HEALTHCHECK --interval=60s --timeout=20s --start-period=45s --retries=3 \
  CMD curl -fsS -o /dev/null --max-time 15 --proxy "socks5h://127.0.0.1:1081" https://www.cloudflare.com/cdn-cgi/trace || exit 1
ENTRYPOINT ["/entrypoint.sh"]
