"""
`secrets`: the container that holds every credential, in an encrypted vault (tech §1.2, §6.1).

It runs from Jess's image (`python -m jess secrets`) but never imports `jess`, and `jess` reaches it only over HTTP, on
the `secrets` network, with its service credential (`jess_secrets.api`). Nothing else mounts `vault/` or the master
key (deploy/compose.yaml).

Why it is a container of its own, and not part of `jess` (tech §1.2, point 3):

- `jess` parses outside content (MIME, PDFs, HTML), so a parser bug there is a realistic way in. A process that
  breaks in that way gets the service credential, which stores and uses secrets, never the values or the key.
- The passkey check that stops a compromised `jess` from granting itself more trust (tech §1.5) only means something
  when another process makes it.
- Placeholder swapping for sandbox code (tech §1.4) needs a credential holder outside the sandbox anyway.

The modules: `crypto` (the encryption and what each value is bound to), `key_file` (the master key's checks),
`vault` (the store in `vault/`), `events` (what happened to each secret, until `jess` recorded it), `fields` (secure
fields: a value's one-time way in), `kit` (the recovery kit and its check code), `rotation` (a new master key),
`fresh` (a new vault in the place of one that can't be opened), `store` (the vault's file and its rows), `broker`
(requests sent with a secret), `s3`, `bucket`, `bucket_test` and `off_site` (the backup bucket: its calls, its secret,
its setup's test and the copy to it), `heartbeat` (the pings to the heartbeat service, and their addresses), `errors`, `api` (the service), `main` (its
commands). What it says to `jess` and back is typed in `shared.secrets_contract`.
"""
