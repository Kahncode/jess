"""
What `secrets` knows of Google (tech §1.5, §5.1): signing in, the tokens, and which requests may use one.

- `permissions`: what each permission is called at Google.
- `oauth`: Google's sign-in address, the exchange of a code and the refresh of a token.
- `sign_ins`: a sign-in from its start to its token in the vault.
- `access`: access tokens, refreshed before they end, in memory alone.
- `allowlist`: the only reads the broker sends with one.
- `writes`: the only writes, and what is checked at Google before each.
- `mail`: the only requests to Gmail, reads and writes.
- `drive`: the only requests to Drive. `drive_limits`: what of it `jess` may reach. `drive_writes`: the only changes.
- `drive_probe`: those rules, tried.
- `send_probe`: whether a token could send mail.
- `jess_calendar`: which calendar is Jess's own.

What the answers mean is the adapter's, in `jess` (`jess.providers.google`).
"""
