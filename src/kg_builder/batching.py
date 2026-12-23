"""Group small segments so that one LLM call covers several of them."""

from collections.abc import Iterable

from kg_builder.models import Segment

BATCH_CHARACTERS = 6_000


def make_batches(
    segments: Iterable[Segment], max_characters: int = BATCH_CHARACTERS
) -> list[list[Segment]]:
    """Group segments in order, starting a new batch when the next one won't fit.

    Segments are never cut, so one that is over the limit gets its own batch.
    """
    batches: list[list[Segment]] = []
    size = 0
    for segment in segments:
        length = len(segment.text)
        if not batches or size + length > max_characters:
            batches.append([])
            size = 0
        batches[-1].append(segment)
        size += length
    return batches
