# Start iron-proxy with what it takes from its environment alone. They are read from files here, so the container's own
# environment, which Docker shows, holds none.
# `egress-home` runs it too, with JESS_HOME_ROUTE=yes: its requests then go out from your home (tech §5.5).
set -eu
credential="$(cat /run/secrets/egress_token)"
export IRON_TENANCY_CONTROL_PLANE_TOKEN="$credential"
IRON_TENANT_PUBLIC_KEYS="$(cat /run/jess/egress-keys/run-tokens.pub)"
export IRON_TENANT_PUBLIC_KEYS
# What each run reached, reported within a second
export OTEL_EXPORTER_OTLP_LOGS_ENDPOINT="http://secrets:8082/egress-proxy/reports"
export OTEL_EXPORTER_OTLP_LOGS_HEADERS="Authorization=Bearer%20$credential"
config=/etc/jess/egress/config.yaml
if [ "${JESS_HOME_ROUTE:-}" = yes ]; then
  # Everything goes to `home-exit`, whose own address is the only one taken off the list. With a next proxy, the list is
  # checked on that proxy's address, never on the page's: what keeps a page out of your tailnet and your home is the
  # access rule you gave Tailscale, which Jess tries before it uses this route
  sed -e '/^ *- "192\.0\.2\.0\/24"/d' \
    -e 's|^proxy:$|proxy:\n  upstream_proxy: {http_proxy: "http://192.0.2.3:1055", https_proxy: "http://192.0.2.3:1055"}|' \
    "$config" > /tmp/egress-home.yaml
  config=/tmp/egress-home.yaml
  grep -q '^  upstream_proxy: ' "$config"
fi
exec iron-proxy -config "$config"
