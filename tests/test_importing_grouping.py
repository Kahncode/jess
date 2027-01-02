"""How the parts of an import are cut, without a dump or a model (tech §4.8)."""

import uuid

from jess.commands.importing.becoming import PartKind
from jess.commands.importing.grouping import WORK_BYTES, Grouped, PartSaid, left_out_of, parts_of
from jess.commands.importing.tree import Tree
from jess.db.import_models import ImportPiece


def piece(number: int, path: str, media_type: str) -> ImportPiece:
    return ImportPiece(id=uuid.uuid7(), file=number, path=path, media_type=media_type, readable=True)


def test_scripts_are_read_so_they_count_and_stay_with_their_job() -> None:
    note = piece(1, "notes/a.md", "text/plain")
    scripts = [piece(at, f"work/{at}.py", "text/x-python") for at in (2, 3)]
    tree = Tree([note, *scripts])
    refs = {each.path: ref for ref, each in tree.nodes.items()}
    said = Grouped(
        page="",
        parts=[
            PartSaid(kind=PartKind.NOTES, title="Notes", of=[refs["notes/"]]),
            PartSaid(kind=PartKind.WORK, title="Work", of=[refs["work/"]]),
        ],
    )
    # The note links to the first script, and both are more than one run reads
    above = {scripts[0].id: note.id}
    found = parts_of(tree, said, lambda _: WORK_BYTES - 1, above)
    assert [(each.kind, each.piece_ids) for each in found] == [
        (PartKind.NOTES, (note.id,)),
        (PartKind.WORK, (scripts[0].id,)),
        (PartKind.WORK, (scripts[1].id,)),
    ]
    assert left_out_of(tree, said, above) == []
