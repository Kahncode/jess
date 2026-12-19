"""
`jess install`: review the server, offer to fix what it lacks, then install and start Jess (tech §1.9, §1.13, §1.14).

Decisions are separate from system calls: `server` reads the facts and `review`, `layout`, `fixes`, `ssh` and
`tailnet` turn them into `actions`, plain data that `--dry-run` lists and `apply` carries out through a `Machine`.
Only `system` touches the server, so most of the installer is tested with a fake machine, without Docker or root.
"""
