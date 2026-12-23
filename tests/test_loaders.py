import pytest

from kg_builder.loaders import CHUNK_CHARACTERS, MAX_CHARACTERS, load_text
from kg_builder.models import Location, SourceError


def without_spacing(text):
    return "".join(text.split())


@pytest.mark.parametrize("name", ["notes.txt", "notes.md"])
def test_short_file_becomes_one_segment(tmp_path, name):
    path = tmp_path / name
    path.write_text("Zoë founded Acme.", encoding="utf-8")

    segments = load_text(path)

    assert len(segments) == 1
    assert segments[0].text == "Zoë founded Acme."
    assert segments[0].location == Location(name, "chunk", 1)


def test_long_file_is_split_without_losing_text(tmp_path):
    text = "\n\n".join(f"Paragraph {n}. " + "Some words here. " * 30 for n in range(20))
    path = tmp_path / "long.txt"
    path.write_text(text, encoding="utf-8")

    segments = load_text(path)

    assert len(segments) > 1
    assert all(len(segment.text) <= CHUNK_CHARACTERS for segment in segments)
    numbers = [segment.location.number for segment in segments]
    assert numbers == list(range(1, len(segments) + 1))
    joined = "".join(segment.text for segment in segments)
    assert without_spacing(joined) == without_spacing(text)


def test_long_paragraph_is_split_between_sentences(tmp_path):
    path = tmp_path / "long.txt"
    path.write_text("Ada worked with Charles. " * 200, encoding="utf-8")

    segments = load_text(path)

    assert len(segments) > 1
    for segment in segments:
        assert segment.text.startswith("Ada")
        assert segment.text.endswith("Charles.")


def test_windows_utf8_marker_is_not_part_of_the_text(tmp_path):
    path = tmp_path / "notepad.txt"
    path.write_text("Hello", encoding="utf-8-sig")

    assert load_text(path)[0].text == "Hello"


def test_missing_file_is_reported(tmp_path):
    with pytest.raises(SourceError, match="missing.txt: file not found"):
        load_text(tmp_path / "missing.txt")


@pytest.mark.parametrize("content", ["", "  \n\n  "])
def test_empty_file_is_reported(tmp_path, content):
    path = tmp_path / "empty.txt"
    path.write_text(content, encoding="utf-8")

    with pytest.raises(SourceError, match="empty.txt: contains no text"):
        load_text(path)


def test_file_that_is_not_utf8_is_reported(tmp_path):
    path = tmp_path / "old.txt"
    path.write_bytes("café".encode("latin-1"))

    with pytest.raises(SourceError, match="old.txt: not readable as UTF-8"):
        load_text(path)


def test_file_at_the_limit_is_accepted(tmp_path):
    path = tmp_path / "limit.txt"
    path.write_text("a" * MAX_CHARACTERS, encoding="utf-8")

    assert load_text(path)


def test_file_over_the_limit_is_rejected_with_both_sizes(tmp_path):
    path = tmp_path / "big.txt"
    path.write_text("a" * (MAX_CHARACTERS + 1), encoding="utf-8")

    with pytest.raises(SourceError, match="60,001 characters.*60,000"):
        load_text(path)
