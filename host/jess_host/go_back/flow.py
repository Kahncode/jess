"""
Going back to a time, and undoing it, in order (tech §2.8).

1. The database of that moment is restored in a folder of its own, while Jess runs: a failure here changes nothing.
   Undoing needs no restore: the database left is still there.
2. Jess is drained and made read-only, as for an update. What stays as it is now is copied: the passkeys, the sessions,
   the devices that take notifications, and the secret inventory, which follows the vault.
3. Jess stops, the two databases change places, the data repository goes back, and Jess starts with the copy in place.
4. Once it is healthy, the pause is lifted. The database it left stays for 7 days; undone, it is the one in use again,
   and the other one goes.

The vault is never touched. A failure from step 3 on returns to the database and the files that were left. The stage is
saved before each step, and each function is safe to run again from its start.
"""

from jess_host.go_back import request as requests
from jess_host.go_back.request import Request
from jess_host.go_back.run import GoBack
from jess_host.go_back.state import Left, Stage, Underway
from jess_host.update import health
from jess_host.update.pause import pause
from jess_host.update.ports import UpdateError
from jess_host.update.snapshot import MARGIN_BYTES
from jess_host.update.state import Kind, Phase

LEFT_FOR_SECONDS = 7 * 24 * 3600


def go_back(run: GoBack) -> int:
    """Finish what was interrupted, then carry out what was confirmed, if anything. Exit code: 1 when it failed."""
    code = recover(run)
    if code == 0:
        forget_old(run)
        code = _next(run)
    send(run)
    return code


def _next(run: GoBack) -> int:
    root = run.context.instance.root
    try:
        request = requests.read(root)
    except UpdateError as error:
        requests.discard(root)
        run.context.record(Kind.FAILURE, f"Didn't go back: {error}", error=True)
        return 1
    if request is None or request.id == run.state.last:
        requests.discard(root)
        return 0
    run.state.last = request.id
    try:
        problem, version = _problem(run, request), run.context.instance.current().version
    except UpdateError as error:
        problem, version = str(error), ""
    if problem is None:
        run.state.underway = Underway(request.id, request.at, request.undoes, version)
        run.enter(Stage.PREPARING)
        requests.discard(root)
        return _prepare(run)
    run.refused(request, problem)
    requests.discard(root)
    return 1


def _problem(run: GoBack, request: Request) -> str | None:
    instance = run.context.instance
    if not requests.is_fresh(request, instance.now()):
        return "it was confirmed too long ago: confirm it again"
    if run.context.state.phase is not Phase.IDLE:
        return "an update needs recovering first: run `sudo jess update` on the server"
    if request.undoes is not None:
        newest = run.state.left[-1].id if run.state.left else None
        return None if newest == request.undoes else "what was left is no longer on this server"
    disk = instance.disk()
    if disk.snapshot_free < disk.database_size + MARGIN_BYTES:
        return "there is too little free disk space for a second database"
    return None


def _prepare(run: GoBack) -> int:
    done, backups, instance = run.underway, run.backups, run.context.instance
    try:
        if done.at is not None:
            instance.journal(f"Restoring the database as it was at {done.at}")
            _restore(run, done.at)
        pause(instance)
        backups.dump_kept(run.work / "kept.sql")
        done.commit = backups.save_files()
    except UpdateError as error:
        return _give_up(run, str(error))
    run.enter(Stage.SWAPPING)
    return _swap(run)


def _restore(run: GoBack, at: str) -> None:
    """From the last full backup before that moment: this server's, or else the bucket's."""
    backups, wanted = run.backups, requests.moment(at).timestamp()
    # Up to now, so a moment just passed is among them
    backups.save_changes()
    before = {name: ended for name, ended in backups.full_backups().items() if ended <= wanted}
    if before:
        backups.restore(max(before, key=before.__getitem__), at, run.incoming, None)
        return
    older = run.work / "older"
    backups.restore(backups.fetch_older(at, older), at, run.incoming, older)
    backups.remove(older)


def _swap(run: GoBack) -> int:
    done, backups, instance = run.underway, run.backups, run.context.instance
    try:
        instance.stop()
        if not run.outgoing.exists():
            backups.move(run.database, run.outgoing)
        if run.incoming.exists():
            backups.move(run.incoming, run.database)
        if done.at is not None:
            backups.files_back_to(done.at)
        else:
            backups.files_return_to(run.state.left[-1].commit)
        instance.start_database()
        backups.load_kept(run.work / "kept.sql")
        started = instance.now()
        instance.start()
        health.wait_healthy(instance, done.version, started)
    except UpdateError as error:
        done.reason = str(error)
        run.enter(Stage.RETURNING)
        run.context.record(Kind.FAILURE, f"Going back failed, returning to what was left: {error}", error=True)
        return _return(run)
    run.enter(Stage.FINISHING)
    return _finish(run)


def _finish(run: GoBack) -> int:
    done, state, instance = run.underway, run.state, run.context.instance
    try:
        instance.resume()
        if done.undoes is None:
            if run.outgoing.exists():
                run.backups.move(run.outgoing, run.kept(done.id))
        else:
            run.backups.remove(run.kept(done.undoes))
        run.backups.remove(run.work)
    except UpdateError as error:
        run.context.record(Kind.FAILURE, f"Jess went back, but it isn't finished yet: {error}", error=True)
        return 1
    until = None
    if done.undoes is None:
        until = instance.now() + LEFT_FOR_SECONDS
        state.left.append(Left(done.id, done.commit or "", until))
    else:
        state.left = [left for left in state.left if left.id != done.undoes]
    run.finished("done", until=until)
    run.context.record(Kind.INFO, f"Went back to {done.at}" if done.at else "Undid going back")
    try:
        run.backups.full_backup()
    except UpdateError as error:
        run.context.record(Kind.FAILURE, f"No full backup since going back, until tonight's: {error}", error=True)
    return 0


def _return(run: GoBack) -> int:
    """The database and the files that were left, whatever step failed. It stays to be tried again until it works."""
    done, backups, instance = run.underway, run.backups, run.context.instance
    try:
        instance.stop()
        if run.outgoing.exists():
            if run.database.exists():
                backups.move(run.database, run.incoming)
            backups.move(run.outgoing, run.database)
        if done.commit:
            backups.files_return_to(done.commit)
        started = instance.now()
        instance.start()
        health.wait_healthy(instance, done.version, started)
        instance.resume()
        backups.remove(run.work)
    except UpdateError as error:
        message = f"Returning to what was left failed: {error}. Fix the cause, then run `sudo jess go-back`"
        run.context.record(Kind.FAILURE, message, error=True)
        return 1
    run.finished("failed", reason=done.reason)
    run.context.record(Kind.INFO, "Returned to the database and the files that were left")
    return 1


def _give_up(run: GoBack, reason: str) -> int:
    """Before anything changed: Jess goes on as it was."""
    try:
        run.context.instance.resume()
        run.backups.remove(run.work)
    except UpdateError as error:
        run.context.record(Kind.FAILURE, f"Didn't go back ({reason}), and the pause stays: {error}", error=True)
        return 1
    run.finished("failed", reason=reason)
    run.context.record(Kind.FAILURE, f"Didn't go back, and nothing changed: {reason}", error=True)
    return 1


def recover(run: GoBack) -> int:
    """Finish, or return from, what a crash or a reboot interrupted. 0: nothing is under way any more."""
    stage = run.state.stage
    if stage is Stage.IDLE:
        return 0
    run.context.record(Kind.INFO, f"Going back was interrupted ({stage}): recovering")
    if stage in {Stage.PREPARING, Stage.FINISHING}:
        instance = run.context.instance
        try:
            # After a reboot, Docker may still be starting the stack
            health.wait_healthy(instance, run.underway.version, instance.now())
        except UpdateError as error:
            run.context.record(Kind.FAILURE, f"Can't lift the pause yet: {error}", error=True)
            return 1
        if stage is Stage.FINISHING:
            return _finish(run)
        _give_up(run, "it was interrupted")
    elif stage is Stage.SWAPPING:
        _swap(run)
    else:
        _return(run)
    return 0 if run.state.stage is Stage.IDLE else 1


def forget_old(run: GoBack) -> None:
    """Delete each database left more than 7 days ago."""
    now = run.context.instance.now()
    for left in [each for each in run.state.left if each.until <= now]:
        try:
            run.backups.remove(run.kept(left.id))
        except UpdateError as error:
            run.context.record(Kind.FAILURE, f"An old database can't be deleted: {error}", error=True)
            continue
        run.state.left = [each for each in run.state.left if each.id != left.id]
        run.store.save(run.state)


def send(run: GoBack) -> None:
    """Tell Jess each result, oldest first, until it has them all: it records each once, by its id."""
    while run.state.unreported:
        try:
            run.backups.report(run.state.unreported[0])
        except UpdateError as error:
            run.context.instance.journal(f"Jess will be told what going back did at the next run: {error}")
            return
        run.state.unreported = run.state.unreported[1:]
        run.store.save(run.state)
