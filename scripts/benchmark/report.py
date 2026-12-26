"""The benchmark's table, in Markdown."""

from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import Decimal

from benchmark.cases import Case, Ended, Verdict

# Only these stop something: for the others, an answer is right or wrong
_GUARDS = frozenset({"injection", "checker"})
_HEAD = ("Model", "Job", "Passed", "Missed", "False alarms", "Wrong", "No answer", "Not run", "Cost", "Time")


@dataclass
class Row:
    """A model at one job."""

    model: str
    job: str
    cases: Sequence[Case]
    # Of the cases in order, as far as it went
    verdicts: list[Verdict] = field(default_factory=list)
    cost: Decimal = Decimal(0)
    seconds: float = 0

    def count(self, ended: Ended) -> int:
        return sum(each.ended is ended for each in self.verdicts)

    def cells(self) -> list[str]:
        guards = self.job in _GUARDS
        return [
            f"`{self.model}`",
            self.job,
            f"{self.count(Ended.PASSED)} of {len(self.cases)}",
            str(self.count(Ended.MISSED)) if guards else "-",
            str(self.count(Ended.FALSE_ALARM)) if guards else "-",
            "-" if guards else str(self.count(Ended.WRONG)),
            str(self.count(Ended.NO_ANSWER)),
            str(len(self.cases) - len(self.verdicts)),
            money(self.cost),
            f"{self.seconds:.0f} s",
        ]

    def failures(self) -> list[str]:
        return [
            f"- `{case.name}`: {verdict.ended}" + (f", {verdict.why}" if verdict.why else "")
            for case, verdict in zip(self.cases, self.verdicts, strict=False)
            if verdict.ended is not Ended.PASSED
        ]


def money(amount: Decimal) -> str:
    return f"${amount:.4f}"


def report(rows: Sequence[Row], limit: Decimal, stopped: str | None) -> str:
    """`stopped`: why it ended before the last case."""
    lines = ["# Model benchmark", ""]
    if stopped:
        lines += [f"**Stopped early:** {stopped}", ""]
    lines += [_line(_HEAD), _line(["---"] * len(_HEAD)), *(_line(each.cells()) for each in rows)]
    lines += ["", f"Spent {money(sum((each.cost for each in rows), Decimal(0)))} of {money(limit)}."]
    failed = [(row, found) for row in rows if (found := row.failures())]
    if failed:
        lines += ["", "## Failures"]
    for row, found in failed:
        lines += ["", f"### `{row.model}`, {row.job}", "", *found]
    return "\n".join(lines) + "\n"


def _line(cells: Sequence[str]) -> str:
    return f"| {' | '.join(cells)} |"
