"""The vault's folder and its master key's file: the `jess` user's alone, the key a regular file (tech §1.14, §6.1)."""

import shlex
import stat
from pathlib import Path

from jess_host.doctor.core import Result, Status, check
from jess_host.doctor.facts import Context, PathInfo

VAULT = "vault"
KEY_FILE = "config/vault-key/master.key"
_VAULT_MODE = 0o700
_KEY_MODE = 0o400
_SHARED = 0o077


@check("vault-folder", group="security")
def vault_folder(context: Context) -> list[Result]:
    uid, gid = context.jess_ids()
    path = context.root / VAULT
    info = context.host.path_info(path)
    if info is None or not info.is_dir:
        fix = f"sudo install -d -o {uid} -g {gid} -m {_VAULT_MODE:o} {shlex.quote(str(path))}"
        return [Result("vault-folder", Status.FAILURE, f"{path} is missing or isn't a folder.", fix)]
    return [_owner_only("vault-folder", path, info, (uid, gid), _VAULT_MODE)]


@check("vault-key", group="security")
def vault_key(context: Context) -> list[Result]:
    ids = context.jess_ids()
    path = context.root / KEY_FILE
    info = context.host.path_info(path)
    if info is None:
        fix = "Put back the key from your recovery kit, or start an empty vault with `sudo jess new-vault`."
        return [Result("vault-key", Status.FAILURE, f"{path} is missing: the vault can't be opened.", fix)]
    if info.is_link or not stat.S_ISREG(info.mode):
        fix = f"Put the key itself in {path}, as a regular file."
        return [Result("vault-key", Status.FAILURE, f"{path} isn't a regular file.", fix)]
    return [_owner_only("vault-key", path, info, ids, _KEY_MODE)]


def _owner_only(result_id: str, path: Path, info: PathInfo, ids: tuple[int, int], expected: int) -> Result:
    """`expected`: the mode to set. More for the owner is fine, anything for the group or others isn't."""
    uid, gid = ids
    mode = stat.S_IMODE(info.mode)
    problems: list[str] = []
    if info.uid != uid:
        problems.append(f"it belongs to UID {info.uid}, not {uid}")
    if mode & expected != expected:
        problems.append("its owner can't use it")
    if mode & _SHARED:
        problems.append("its group or other users can access it")
    if not problems:
        return Result(result_id, Status.PASS, f"{path} is open to UID {uid} alone, mode {mode:o}.")
    quoted = shlex.quote(str(path))
    return Result(
        result_id,
        Status.FAILURE,
        f"{path} (mode {mode:o}): {'; '.join(problems)}.",
        f"sudo chown {uid}:{gid} {quoted} && sudo chmod {expected:o} {quoted}",
    )
