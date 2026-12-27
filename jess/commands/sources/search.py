"""
Searching what sources say (tech §2.9): PostgreSQL's full text, over their passages, in several languages.

Nothing says which language a file is in, or the question: both are read in each of `LANGUAGES`, and as they are. The
passages with every word come first, then those with some, so a question finds what answers it.
"""

from dataclasses import dataclass

from sqlalchemy import Text, cast, func, literal, or_, select
from sqlalchemy.dialects.postgresql import REGCONFIG, TSQUERY
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.sources.views import (
    SourceFile,
    SourceKind,
    SourcePassage,
    SourceState,
    as_file,
    as_passage,
    thread_links,
)
from jess.db.source_models import LANGUAGES, SourceRow, SourceSegment

_SIMPLE = cast(literal("simple"), REGCONFIG)


@dataclass(frozen=True)
class Found:
    passages: list[SourcePassage]
    # Those whose name has the words: also what Jess can't read, or hasn't yet
    files: list[SourceFile]


async def search_sources(session: AsyncSession, words: str, limit: int) -> Found:
    words = words.replace("\0", "")
    queries = [func.plainto_tsquery(cast(literal(each), REGCONFIG), words) for each in LANGUAGES]
    every = or_(*(SourceSegment.search.op("@@")(each) for each in queries))
    joined = queries[0]
    for each in queries[1:]:
        joined = joined.op("||")(each)
    some = cast(func.replace(cast(joined, Text), " & ", " | "), TSQUERY)
    passages = (
        select(SourceRow.name, SourceSegment)
        .join(SourceRow, SourceRow.id == SourceSegment.source_id)
        .where(SourceRow.state == SourceState.READY, SourceSegment.search.op("@@")(some))
        .order_by(every.desc(), func.ts_rank_cd(SourceSegment.search, some).desc(), SourceSegment.id)
        .limit(limit)
    )
    # "rates-2026_final.pdf" is one word to PostgreSQL
    name = func.to_tsvector(_SIMPLE, func.regexp_replace(SourceRow.name, "[^[:alnum:]]+", " ", "g"))
    files = (
        select(SourceRow)
        .where(name.op("@@")(some), SourceRow.kind != SourceKind.THREAD)
        .order_by(SourceRow.id.desc())
        .limit(limit)
    )
    rows = (await session.execute(passages)).all()
    links = await thread_links(session, {each.SourceSegment.source_id for each in rows})
    return Found(
        [as_passage(each.name, each.SourceSegment, links.get(each.SourceSegment.source_id)) for each in rows],
        [as_file(each) for each in (await session.execute(files)).scalars()],
    )
