"""
Approving that Jess goes back to a time, or undoes it (tech §2.8, D175).

`jess` asks for it once a passkey confirmed the change. It is written as an `Approved` in the vault's folder, where the
host updater, and it alone, takes it from.
"""

import os
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from fastapi import FastAPI, status

from jess_secrets.vault import Vault
from shared.approval_contract import APPROVED_FILE, Approve, Approved


def add_approvals(app: FastAPI, vault: Vault) -> None:
    @app.post("/approvals", status_code=status.HTTP_204_NO_CONTENT)
    def approve(body: Approve) -> None:
        vault.check_open()
        approved = Approved(id=body.id, change=body.change, approved_at=datetime.now(UTC))
        write_whole(vault.path.with_name(APPROVED_FILE), approved.model_dump_json())


def write_whole(path: Path, content: str) -> None:
    """Whole or not at all, for you alone: its reader takes it as soon as it is there."""
    descriptor, name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as file:
            file.write(content)
            file.flush()
            os.fsync(file.fileno())
        Path(name).replace(path)
    except BaseException:
        Path(name).unlink(missing_ok=True)
        raise
