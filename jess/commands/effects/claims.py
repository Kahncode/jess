"""An effect as `secrets` is told of it (tech §1.5), from what its own code declares."""

from jess.commands.effects.actions import Effect, EffectRef, TargetState
from shared.effect_contract import Claim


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
        file=declared.file,
        tool=declared.tool,
        recipients=tuple(sorted({each.address for each in declared.recipients})),
        reaches_others=declared.reaches_others,
        undoable=declared.undoable,
        tainted=tainted,
        answers_you=answers_you,
    )
