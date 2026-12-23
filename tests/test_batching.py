from kg_builder.batching import BATCH_CHARACTERS, make_batches
from kg_builder.models import Location, Segment


def make_segments(*lengths):
    return [
        Segment("a" * length, Location("data.csv", "row", number))
        for number, length in enumerate(lengths, start=1)
    ]


def batch_lengths(batches):
    return [[len(segment.text) for segment in batch] for batch in batches]


def test_no_segments_gives_no_batches():
    assert make_batches([]) == []


def test_small_segments_share_a_batch():
    assert len(make_batches(make_segments(*[50] * 38))) == 1


def test_batch_may_be_exactly_full():
    batches = make_batches(make_segments(4, 6, 1), max_characters=10)

    assert batch_lengths(batches) == [[4, 6], [1]]


def test_segment_that_does_not_fit_starts_a_new_batch():
    batches = make_batches(make_segments(4, 7, 3), max_characters=10)

    assert batch_lengths(batches) == [[4], [7, 3]]


def test_segment_over_the_limit_gets_its_own_batch():
    batches = make_batches(make_segments(2, 25, 3), max_characters=10)

    assert batch_lengths(batches) == [[2], [25], [3]]


def test_nothing_is_lost_or_reordered():
    segments = make_segments(*[700, 2_000, 15, 6_500, 1_200] * 10)

    batches = make_batches(segments)

    assert [segment for batch in batches for segment in batch] == segments
    for batch in batches:
        size = sum(len(segment.text) for segment in batch)
        assert size <= BATCH_CHARACTERS or len(batch) == 1
