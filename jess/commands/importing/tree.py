"""
What is in a dump, as a tree whose folders, files and tables each have a short name (tech §4.8).

The run that groups it answers with those names alone, so code can tell which pieces it means, and whether any is missing.
"""

from collections.abc import Collection, Iterator, Sequence
from dataclasses import dataclass, field
from uuid import UUID

from jess.db.import_models import ImportPiece

# Over it, only the folders and a few files of each are shown: the rest is looked at with a tool
_MOST_LINES = 600
_FILES_SHOWN = 5
PAGE = 200
# Of a table with no more rows than this, each has a short name of its own: "T7.3" is its third
ROWS_NAMED = 40


@dataclass
class Node:
    ref: str
    # As it is in the dump; of a table, its file's
    path: str
    table: str | None = None
    is_folder: bool = False
    under: list[Node] = field(default_factory=list)
    # Its own, of a file or a table
    pieces: list[ImportPiece] = field(default_factory=list)

    @property
    def is_table(self) -> bool:
        return bool(self.pieces) and self.pieces[0].row_number is not None

    def row_refs(self) -> dict[str, ImportPiece]:
        """The short name of each row, when it has few enough."""
        if not self.is_table or len(self.pieces) > ROWS_NAMED:
            return {}
        return {f"{self.ref}.{at}": each for at, each in enumerate(self.pieces, start=1)}

    def every(self) -> Iterator[ImportPiece]:
        yield from self.pieces
        for each in self.under:
            yield from each.every()

    def line(self) -> str:
        if self.is_folder:
            return f"{self.ref}: {self.path}, a folder with {_count(sum(1 for _ in self.every()), 'thing')}"
        if self.is_table:
            name = f', the list "{self.table}"' if self.table else ""
            return f"{self.ref}: {self.path}{name}, a table of {_count(len(self.pieces), 'row')}"
        unread = "" if self.pieces[0].readable else ", which has no text I can read"
        return f"{self.ref}: {self.path}{unread}"


def _count(number: int, word: str) -> str:
    return f"1 {word}" if number == 1 else f"{number} {word}s"


class Tree:
    """`pieces`: those to group, in the order of the dump."""

    def __init__(self, pieces: Sequence[ImportPiece]) -> None:
        self.root = Node("D0", "/", is_folder=True)
        self.nodes: dict[str, Node] = {"D0": self.root}
        folders: dict[str, Node] = {"": self.root}
        leaves: dict[tuple[str, int, str | None, bool], Node] = {}
        for piece in pieces:
            is_row = piece.row_number is not None
            key = (piece.path, piece.file, piece.table_name, is_row)
            if key not in leaves:
                letter = "T" if is_row else "F"
                leaves[key] = self._new(letter, piece.path, table=piece.table_name)
                self._folder(piece.path.rpartition("/")[0], folders).under.append(leaves[key])
            leaves[key].pieces.append(piece)

    def _new(self, letter: str, path: str, *, table: str | None = None, is_folder: bool = False) -> Node:
        node = Node(f"{letter}{len(self.nodes)}", path, table, is_folder)
        self.nodes[node.ref] = node
        return node

    def _folder(self, path: str, folders: dict[str, Node]) -> Node:
        if (there := folders.get(path)) is None:
            there = folders[path] = self._new("D", f"{path}/", is_folder=True)
            self._folder(path.rpartition("/")[0], folders).under.append(there)
        return there

    def knows(self, ref: str) -> bool:
        table = self.nodes.get(ref.partition(".")[0])
        return ref in self.nodes or (table is not None and ref in table.row_refs())

    @property
    def tables(self) -> list[Node]:
        return [each for each in self.nodes.values() if each.is_table]

    def readme(self) -> Node | None:
        """The one nearest to the top."""
        found = [each for each in self.nodes.values() if _is_readme(each)]
        return min(found, key=lambda each: each.path.count("/"), default=None)

    def lines(self) -> list[str]:
        shown = list(_walk(self.root, None))
        return shown if len(shown) <= _MOST_LINES else list(_walk(self.root, _FILES_SHOWN))[:_MOST_LINES]

    def listed(self, ref: str, after: int) -> list[str]:
        return [each.line() for each in self.nodes[ref].under[after : after + PAGE]]

    def chosen(self, *groups: Sequence[str]) -> list[list[ImportPiece]]:
        """The pieces of each group of names: a name nearer to a piece wins over one of a folder around it."""
        group_of = {ref: number for number, refs in enumerate(groups) for ref in refs}
        found: list[list[ImportPiece]] = [[] for _ in groups]

        def give(node: Node, around: int | None) -> None:
            mine = group_of.get(node.ref, around)
            rows = node.row_refs()
            for ref, piece in rows.items():
                if (own := group_of.get(ref, mine)) is not None:
                    found[own].append(piece)
            if mine is not None and not rows:
                found[mine] += node.pieces
            for each in node.under:
                give(each, mine)

        give(self.root, None)
        return found

    def missing(self, refs: Collection[str]) -> list[Node]:
        """What none of these names covers, each as the highest folder that is wholly left."""

        def left(node: Node) -> tuple[bool, list[Node]]:
            if node.ref in refs:
                return False, []
            if named := [ref for ref in node.row_refs() if ref in refs]:
                return False, [] if len(named) == len(node.pieces) else [node]
            below = [left(each) for each in node.under]
            if all(whole for whole, _ in below):
                return True, [node]
            return False, [each for _, some in below for each in some]

        return [each for each in left(self.root)[1] if next(each.every(), None) is not None]


def _is_readme(node: Node) -> bool:
    name = node.path.rpartition("/")[2].casefold()
    return bool(node.pieces) and not node.is_table and name.startswith("readme") and node.pieces[0].readable


def _walk(node: Node, files: int | None, depth: int = 0) -> Iterator[str]:
    """`files`: how many of each folder are shown; None: all of them."""
    folders = [each for each in node.under if each.is_folder]
    others = [each for each in node.under if not each.is_folder]
    # A table is always shown: each is told what its columns mean
    shown = others if files is None else [*others[:files], *(each for each in others[files:] if each.is_table)]
    for each in shown:
        yield "  " * depth + each.line()
    if len(shown) < len(others):
        yield "  " * depth + f"and {len(others) - len(shown)} more in {node.ref}"
    for each in folders:
        yield "  " * depth + each.line()
        yield from _walk(each, files, depth + 1)


def ids(pieces: Sequence[ImportPiece]) -> tuple[UUID, ...]:
    return tuple(each.id for each in pieces)
