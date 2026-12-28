"""What a module needs beside the library itself, written out in its `NEEDS`."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Needs:
    # Of the public Python index, such as "openpyxl>=3.1"
    packages: tuple[str, ...] = ()
    # Jess's own, by name
    tools: tuple[str, ...] = ()
    hosts: tuple[str, ...] = ()
    # The services whose key it uses
    keys: tuple[str, ...] = ()
