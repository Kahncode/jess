# Tailscale, for Jess's pages to go out from a computer at your home (tech §5.5). It joins your tailnet as a device that
# nobody can call, and takes what `egress-home` sends it to the computer you chose.
#
# `secrets` alone tells it what to do, by files in a folder in memory that the two share: `key`, to join with, and
# `choice`, a computer's address. It answers there: `status.json`, what Tailscale says; `answered`, while the computer
# answers; `problem`, why the key didn't work.
#
# The door, where `egress-home` calls, is open only while the computer answers. Behind it, Tailscale's proxy goes out from
# this server, to any address, whenever it has no computer to go through: before you chose one, once you no longer allow
# it, and for a moment at each start.
set -eu
umask 077
desk=/run/jess/home-exit
door=192.0.2.3
socket=/tmp/tailscaled.sock
status=/tmp/status.json
gate=

say() { echo "home-exit: $*"; }

ask() { timeout 10 tailscale --socket="$socket" "$@"; }

# Its indented JSON, read by line: the image has no jq, and a name can't hold a line's start
outside() { grep -q '^  "BackendState": "NeedsLogin"' "$status"; }
running() { grep -q '^  "BackendState": "Running"' "$status"; }
tagged() { sed -n '/^  "Self": {/,/^  }/p' "$status" | grep -q '^ *"tag:jess-exit",\{0,1\}$'; }
through() { grep -A 1 '^      "ExitNode": true' "$status" | grep -q '"ExitNodeOption": true'; }
chosen() { sed -n '/^  "ExitNodeStatus": {/,/^  }/s/^ *"\([0-9.]*\)\/32",\{0,1\}$/\1/p' "$status" | head -n 1; }

close_door() {
  rm -f "${desk:?}/answered"
  [ -n "$gate" ] || return 0
  kill "$gate" 2>/dev/null || true
  # Gone before the next one takes its port
  wait "$gate" || true
  gate=
}

# Until it takes a connection, for a few seconds at most, and no longer than its `nc` runs
listens() {
  timeout 5 sh -c 'until nc -z "$1" 1055 2>/dev/null; do kill -0 "$2" 2>/dev/null || exit 1; sleep 0.1; done' \
    listens "$door" "$gate"
}

# `secrets` says that the route is on as soon as `answered` is there: a request may come at once
open_door() {
  if [ -z "$gate" ] || ! kill -0 "$gate" 2>/dev/null; then
    nc -lk -p 1055 -s "$door" -e nc 127.0.0.1 1056 &
    gate=$!
    if ! listens; then
      close_door
      say "the door didn't open"
      return 0
    fi
  fi
  touch "$desk/answered"
}

# What Tailscale says now. A device without its tag could reach all that yours can: it leaves
look() {
  if ! ask status --json > "$status"; then
    : > "$status"
    close_door
    return 0
  fi
  if running && ! tagged; then
    close_door
    say "this device has no tag:jess-exit, so it leaves your tailnet"
    ask logout || true
    echo key_untagged > "$desk/problem"
    ask status --json > "$status" || : > "$status"
  elif running; then
    rm -f "${desk:?}/problem"
  fi
  through || close_door
  { cp "$status" "$desk/.status.json" && mv "$desk/.status.json" "$desk/status.json"; } || say "its folder is full"
}

# Its own word that the computer is online stays true for a while after it went to sleep: only an answer counts
try() {
  address="$(chosen)"
  if running && through && [ -n "$address" ] \
    && ask ping --c=1 --until-direct=false --timeout=2s "$address" > /dev/null 2>&1; then
    open_door
  else
    close_door
  fi
}

# Out of the tailnet it is in, if any: Tailscale would take no other key. Kept in, it starts again as a new device
leave() {
  look
  ! outside || return 0
  close_door
  ask logout || true
  look
  running || return 0
  say "Tailscale can't leave your tailnet, so this device is forgotten"
  kill "$daemon" 2>/dev/null || true
  wait "$daemon" || true
  find /var/lib/tailscale -mindepth 1 -delete
  stop 1
}

# Each file is deleted once used, unless another was written meanwhile
join() {
  cp "$desk/key" /tmp/key || return 0
  rm -f "${desk:?}/problem"
  leave
  # What it says of a key it refuses could name the key
  if ! timeout 90 tailscale --socket="$socket" up --auth-key=file:/tmp/key --reset --shields-up \
    --hostname=jess-exit --exit-node-allow-lan-access=false --accept-routes=false --timeout=60s > /dev/null 2>&1; then
    say "Tailscale didn't let this device in with its key"
    echo key_refused > "$desk/problem"
  fi
  look
  if cmp -s /tmp/key "$desk/key"; then rm -f /tmp/key "${desk:?}/key"; else rm -f /tmp/key; fi
}

choose() {
  close_door
  cp "$desk/choice" /tmp/choice || return 0
  ask set --exit-node="$(cat /tmp/choice)" || say "the computer you chose can't be used"
  look
  if cmp -s /tmp/choice "$desk/choice"; then rm -f /tmp/choice "${desk:?}/choice"; else rm -f /tmp/choice; fi
  try
}

stop() {
  trap - TERM INT
  close_door
  rm -f "${desk:?}/status.json"
  kill "$daemon" 2>/dev/null || true
  wait "$daemon" || true
  exit "$1"
}

rm -f "${desk:?}/answered" "${desk:?}/status.json"
tailscaled --tun=userspace-networking --statedir=/var/lib/tailscale --socket="$socket" \
  --outbound-http-proxy-listen=127.0.0.1:1056 &
daemon=$!
trap 'stop 0' TERM INT
# A key tried before it answers would be taken for a wrong one
until ask status --json > /dev/null 2>&1; do
  kill -0 "$daemon" 2>/dev/null || stop 1
  sleep 1
done
turn=0
while kill -0 "$daemon" 2>/dev/null; do
  [ ! -e "$desk/key" ] || join
  [ ! -e "$desk/choice" ] || choose
  [ $((turn % 2)) != 0 ] || look
  [ $((turn % 15)) != 0 ] || try
  turn=$((turn + 1))
  sleep 1
done
say "Tailscale stopped"
stop 1
