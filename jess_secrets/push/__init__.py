"""
Notifications to your devices (tech §3.12, D155): Web Push, each encrypted for its device and signed with one key.

- `key`: the VAPID key, made here the first time it is needed and kept in the vault.
- `encryption`: a payload only one device can read (RFC 8291).
- `sending`: posting it, to the browsers' push services alone.
- `probe`: the rules above, tried for `jess doctor --security`.
"""
