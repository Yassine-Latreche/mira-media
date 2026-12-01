#!/bin/sh
# Register a free Cloudflare WARP account once (state kept in a volume) and
# serve it as a SOCKS5 proxy for the bot container.
set -eu

STATE_DIR=/var/lib/wgcf
PROXY_CONF=/etc/wireproxy/wireproxy.conf
SOCKS_ADDR=${SOCKS_ADDR:-0.0.0.0:1081}

mkdir -p "$STATE_DIR"
cd "$STATE_DIR"
if [ ! -s wgcf-account.toml ]; then
  echo "registering a new WARP account"
  wgcf register --accept-tos
fi
if [ ! -s wgcf-profile.conf ]; then
  wgcf generate
fi

mkdir -p "$(dirname "$PROXY_CONF")"
{
  echo "WGConfig = $STATE_DIR/wgcf-profile.conf"
  echo
  echo "[Socks5]"
  echo "BindAddress = $SOCKS_ADDR"
  echo
  echo "[Resolve]"
  echo "ResolveStrategy = ipv4"
} > "$PROXY_CONF"

echo "wireproxy: WARP -> socks5 on $SOCKS_ADDR"
exec wireproxy -c "$PROXY_CONF"
