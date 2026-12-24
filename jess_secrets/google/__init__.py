"""
What `secrets` knows of Google (tech §1.5, §5.1): signing in, the tokens, and which requests may use one.

- `permissions`: what each permission is called at Google.
- `oauth`: Google's sign-in address, the exchange of a code and the refresh of a token.
- `sign_ins`: a sign-in from its start to its token in the vault.
- `access`: access tokens, refreshed before they end, in memory alone.
- `allowlist`: the only requests the broker sends with one.

What the answers mean is the adapter's, in `jess` (`jess.providers.google`).
"""
