"""What a module needs beside the library itself, written out in its `NEEDS`."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Needs:
    # Of the public Python index, such as "openpyxl>=3.1"
    packages: tuple[str, ...] = ()
    # Jess's own, by name: functions of `library.jess`
    tools: tuple[str, ...] = ()
    # What it reaches: "api.example.com", or "*" for any address, without a tool. With one, those the user allows
    hosts: tuple[str, ...] = ()
    # The name of the saved key it uses, one at most, at its own hosts
    keys: tuple[str, ...] = ()
