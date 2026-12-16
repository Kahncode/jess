# Budget — parked ideas (not specced)

Status: **parked** until the budget is discussed properly. The compute budget is built as currently specced [features §21], [tech §2.5, §4.7] in M6; these ideas may move some extras into M6 once discussed ([00-implementation-plan.md](../../plan/00-implementation-plan.md), Stretch).

Collected during the code-review brainstorm of 15/12/26:
- A per-task check-in ("this has cost €2, continue?").
- A per-run ceiling the run can't raise.
- Sub-runs drawing from their parent's budget.
- A budget stop that keeps the partial result.

Already listed in the features spec as "not now": cost estimates on routine creation, per-task spend check-ins, an anomaly breaker [features §21].
