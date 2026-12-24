"""
Confirming that Jess goes back to a time, or undoes it (tech §2.8, D76).

A question holds a challenge for one change, for five minutes and one answer; they live in memory, so a restart forgets
them and the page asks again. An answer that holds is written as an `Approved` in the vault's folder, where the host
updater, and it alone, takes it from.
"""

import json
import os
import secrets
import tempfile
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID, uuid7

from fastapi import FastAPI, status
from webauthn import generate_authentication_options, options_to_json
from webauthn.helpers.structs import PublicKeyCredentialDescriptor, UserVerificationRequirement

from jess_secrets import passkeys
from jess_secrets.errors import VaultError
from jess_secrets.passkeys import PasskeyRefusedError
from jess_secrets.settings import RelyingParty
from jess_secrets.vault import Vault
from shared.approval_contract import (
    APPROVED_FILE,
    Approved,
    AskApproval,
    Change,
    NewPasskey,
    PasskeyAnswer,
    Question,
    Trusted,
)

VALID_FOR = timedelta(minutes=5)
_MAX_OPEN = 20


class NoPasskeyError(VaultError):
    """None of the passkeys Jess has may confirm: `jess setup-code` on the server makes one that can."""


@dataclass(frozen=True)
class _Asked:
    change: Change
    challenge: bytes
    allowed: list[bytes]
    until: datetime


class Approvals:
    def __init__(
        self, vault: Vault, rp: RelyingParty | None, clock: Callable[[], datetime] = lambda: datetime.now(UTC)
    ) -> None:
        """`rp`: None without Jess's address, when nothing can be confirmed."""
        self._vault = vault
        self._rp = rp
        self._clock = clock
        self._asked: dict[UUID, _Asked] = {}
        self._lock = threading.Lock()

    def trust(self, new: NewPasskey) -> bool:
        self._vault.check_open()
        return passkeys.trust(self._vault.path, new, self._clock())

    def ask(self, asked: AskApproval) -> Question:
        self._vault.check_open()
        allowed = passkeys.trusted(self._vault.path, asked.user, asked.passkeys)
        if self._rp is None or not allowed:
            raise NoPasskeyError
        now, question_id, challenge = self._clock(), uuid7(), secrets.token_bytes(32)
        options = generate_authentication_options(
            rp_id=self._rp.id,
            challenge=challenge,
            timeout=int(VALID_FOR.total_seconds() * 1000),
            allow_credentials=[PublicKeyCredentialDescriptor(id=each) for each in allowed],
            user_verification=UserVerificationRequirement.REQUIRED,
        )
        with self._lock:
            kept = [(key, each) for key, each in self._asked.items() if each.until > now]
            self._asked = dict(kept[-(_MAX_OPEN - 1) :])
            self._asked[question_id] = _Asked(asked.change, challenge, allowed, now + VALID_FOR)
        return Question(id=question_id, options=json.loads(options_to_json(options)))

    def answer(self, question_id: UUID, credential: dict[str, Any]) -> None:
        """Approve the change asked about, if the passkey's answer holds. A question takes one answer, right or wrong."""
        self._vault.check_open()
        with self._lock:
            asked = self._asked.pop(question_id, None)
        now = self._clock()
        if asked is None or self._rp is None or asked.until <= now:
            raise PasskeyRefusedError
        passkeys.check_answer(
            self._vault.path, self._rp, challenge=asked.challenge, allowed=asked.allowed, credential=credential
        )
        approved = Approved(id=question_id, change=asked.change, approved_at=now)
        _write(self._vault.path.with_name(APPROVED_FILE), approved.model_dump_json())


def add_approvals(app: FastAPI, approvals: Approvals) -> None:
    """Going back to a time is confirmed here, not in `jess`, and carried out by the host (D76)."""

    @app.post("/passkeys")
    def trust(body: NewPasskey) -> Trusted:
        """A passkey was created. It may confirm only if the server asked for one."""
        return Trusted(trusted=approvals.trust(body))

    @app.post("/approvals", status_code=status.HTTP_201_CREATED)
    def ask(body: AskApproval) -> Question:
        return approvals.ask(body)

    @app.post("/approvals/{question_id}", status_code=status.HTTP_204_NO_CONTENT)
    def answer(question_id: UUID, body: PasskeyAnswer) -> None:
        approvals.answer(question_id, body.credential)


def _write(path: Path, content: str) -> None:
    """Whole or not at all: the updater reads it as soon as it is there."""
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
