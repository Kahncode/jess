"""The shared folders: owned by the `jess` user and group, setgid, and closed to other users (tech §1.14)."""

import shlex
import stat

from jess_host.doctor.core import Result, Status, check
from jess_host.doctor.facts import Context, FactUnavailableError

SHARED_FOLDERS = ("data", "backups", "workspaces")
# setgid, so new files get the folder's group; read, write and enter for the owner and the group; nothing for others
MODE = 0o2770
_OWNER_AND_GROUP = 0o770
_OTHERS = 0o007


@check("shared-folders", group="security")
def shared_folders(context: Context) -> list[Result]:
    uid, gid = _owner(context)
    return [_check_folder(context, name, uid, gid) for name in SHARED_FOLDERS]


def _owner(context: Context) -> tuple[int, int]:
    env = context.env_file()
    try:
        return int(env["JESS_UID"]), int(env["JESS_GID"])
    except (KeyError, ValueError) as error:
        msg = f"{context.config / '.env'} has no valid JESS_UID and JESS_GID"
        raise FactUnavailableError(msg) from error


def _check_folder(context: Context, name: str, uid: int, gid: int) -> Result:
    path = context.root / name
    result_id = f"shared-folders:{name}"
    quoted = shlex.quote(str(path))
    info = context.host.path_info(path)
    if info is None or not info.is_dir:
        return Result(
            result_id,
            Status.FAILURE,
            f"{path} is missing or isn't a folder.",
            f"sudo install -d -o {uid} -g {gid} -m {MODE:o} {quoted}",
        )
    mode = stat.S_IMODE(info.mode)
    problems: list[str] = []
    if info.uid != uid:
        problems.append(f"it belongs to UID {info.uid}, not {uid}")
    if info.gid != gid:
        problems.append(f"its group is GID {info.gid}, not {gid}")
    if not mode & stat.S_ISGID:
        problems.append("it has no setgid bit, so new files don't get its group")
    if mode & _OWNER_AND_GROUP != _OWNER_AND_GROUP:
        problems.append("its owner or group can't read, write and enter it")
    if mode & _OTHERS:
        problems.append("other users can access it")
    if not problems:
        return Result(result_id, Status.PASS, f"{path} belongs to {uid}:{gid}, mode {mode:o}.")
    return Result(
        result_id,
        Status.FAILURE,
        f"{path} (mode {mode:o}): {'; '.join(problems)}.",
        f"sudo chown {uid}:{gid} {quoted} && sudo chmod {MODE:o} {quoted}",
    )
