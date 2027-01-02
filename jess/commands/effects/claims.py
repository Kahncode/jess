"""An effect as `secrets` is told of it (tech §1.5), from what its own code declares."""

from jess.commands.effects.actions import Effect, EffectRef, TargetState
from jess.db.effect_models import ApprovalGrant
from shared.effect_contract import Claim, Grant
from shared.tool_use import ToolUse


def claim_of(effect: Effect, target: TargetState | None, *, tainted: bool, answers_you: bool) -> Claim:
    """The effect as `secrets` is told of it, and as the decision reads it."""
    declared, version = effect.declare(target), target.version if target else None
    return Claim(
        action=effect.rule_action(),
        space=declared.space_id,
        target=declared.target,
        version=version,
        digest=EffectRef.of(effect).digest(declared.target, version),
        event=declared.event,
        mail=declared.mail,
        send=declared.send,
        reply=declared.reply,
        file=declared.file,
        tool=declared.tool,
        recipients=tuple(sorted({each.address for each in declared.recipients})),
        reaches_others=declared.reaches_others,
        undoable=declared.undoable,
        tainted=tainted,
        answers_you=answers_you,
    )


def grant_of(row: ApprovalGrant, claim: Claim, uses: tuple[ToolUse, ...] = ()) -> Grant:
    """Your yes to it, as `secrets` is told of it. `uses`: of an effect that is many uses of a tool (`Declared.uses`)."""
    return Grant(
        id=row.id,
        user=row.user_id,
        connection=row.connection,
        action=row.action,
        digest=row.digest,
        target=row.target,
        version=row.target_version,
        event=claim.event,
        mail=claim.mail,
        send=claim.send,
        reply=claim.reply,
        file=claim.file,
        tool=claim.tool,
        uses=uses,
        expires_at=row.expires_at,
    )
