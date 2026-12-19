"""The installer's questions. Every change the review offers waits for a yes; no answer is a no."""

import getpass
from collections.abc import Callable, Sequence
from typing import Protocol, TextIO


class Asker(Protocol):
    def confirm(self, question: str, *, automatic: bool = True) -> bool:
        """Yes or no. `automatic`: `--yes` answers it; otherwise only a person at the terminal can."""
        ...

    def choose(self, question: str, options: Sequence[str]) -> int:
        """The index of the option chosen; `--yes` takes the first."""
        ...

    def secret(self, prompt: str) -> str:
        """A value typed without being shown, nor kept anywhere."""
        ...


class ConsoleAsker:
    def __init__(
        self,
        out: TextIO,
        *,
        assume_yes: bool = False,
        read: Callable[[str], str] = input,
        read_hidden: Callable[[str], str] = getpass.getpass,
    ) -> None:
        self._out = out
        self._assume_yes = assume_yes
        self._read = read
        self._read_hidden = read_hidden

    def confirm(self, question: str, *, automatic: bool = True) -> bool:
        if self._assume_yes and automatic:
            self._out.write(f"{question} yes (--yes)\n")
            return True
        try:
            answer = self._read(f"{question} [y/N] ")
        except EOFError:
            self._out.write("no (no answer)\n")
            return False
        return answer.strip().lower() in {"y", "yes"}

    def choose(self, question: str, options: Sequence[str]) -> int:
        lines = "\n".join(f"  {number}. {option}" for number, option in enumerate(options, start=1))
        self._out.write(f"{question}\n{lines}\n")
        if self._assume_yes:
            self._out.write("1 (--yes)\n")
            return 0
        while True:
            try:
                answer = self._read(f"Choose 1 to {len(options)}: ").strip()
            except EOFError:
                return 0
            if answer.isdigit() and 1 <= int(answer) <= len(options):
                return int(answer) - 1

    def secret(self, prompt: str) -> str:
        try:
            return self._read_hidden(prompt).strip()
        except EOFError:
            return ""
