# Start iron-proxy with what it takes from its environment alone. They are read from files here, so the container's own
# environment, which Docker shows, holds none.
set -eu
credential="$(cat /run/secrets/egress_token)"
export IRON_TENANCY_CONTROL_PLANE_TOKEN="$credential"
IRON_TENANT_PUBLIC_KEYS="$(cat /run/jess/egress-keys/run-tokens.pub)"
export IRON_TENANT_PUBLIC_KEYS
# What each run reached, reported within a second
export OTEL_EXPORTER_OTLP_LOGS_ENDPOINT="http://secrets:8082/egress-proxy/reports"
export OTEL_EXPORTER_OTLP_LOGS_HEADERS="Authorization=Bearer%20$credential"
exec iron-proxy -config /etc/jess/egress/config.yaml
