import pytest
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from kg_builder.loaders import (
    CHUNK_CHARACTERS,
    MAX_CHARACTERS,
    MAX_PDF_PAGES,
    load_csv,
    load_pdf,
    load_text,
)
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


def write_csv(tmp_path, content):
    path = tmp_path / "people.csv"
    path.write_text(content, encoding="utf-8")
    return path


def test_each_csv_row_becomes_a_segment(tmp_path):
    path = write_csv(tmp_path, "name,employer\nAda,Acme\nZoë,Tern\n")

    segments = load_csv(path)

    assert [segment.text for segment in segments] == [
        "name: Ada; employer: Acme",
        "name: Zoë; employer: Tern",
    ]
    assert segments[0].location == Location("people.csv", "row", 2)
    assert segments[1].location == Location("people.csv", "row", 3)


def test_csv_blank_rows_are_skipped_but_still_counted(tmp_path):
    path = write_csv(tmp_path, "name,employer\n\n,\nAda,Acme\n")

    segments = load_csv(path)

    assert len(segments) == 1
    assert segments[0].location.number == 4


def test_csv_empty_cells_are_left_out(tmp_path):
    path = write_csv(tmp_path, "name,employer,city\nAda,,London\n")

    assert load_csv(path)[0].text == "name: Ada; city: London"


def test_csv_values_may_contain_commas_and_line_breaks(tmp_path):
    path = write_csv(tmp_path, 'name,note\nAda,"first, second\nthird"\nBob,hi\n')

    segments = load_csv(path)

    assert segments[0].text == "name: Ada; note: first, second\nthird"
    assert segments[1].location.number == 3


def test_csv_value_without_a_column_name_is_kept(tmp_path):
    path = write_csv(tmp_path, "name,\nAda,Acme,London\n")

    assert load_csv(path)[0].text == "name: Ada; column 2: Acme; column 3: London"


@pytest.mark.parametrize("content", ["", "name,employer\n", "name,employer\n,\n"])
def test_csv_without_data_rows_is_reported(tmp_path, content):
    path = write_csv(tmp_path, content)

    with pytest.raises(SourceError, match="people.csv: has no data rows"):
        load_csv(path)


def test_csv_with_an_unclosed_quote_is_reported(tmp_path):
    path = write_csv(tmp_path, 'name,employer\nAda,"Acme\nBob,Tern\n')

    with pytest.raises(SourceError, match="people.csv: not a valid CSV file"):
        load_csv(path)


def test_csv_over_the_limit_is_rejected(tmp_path):
    path = write_csv(tmp_path, "note\n" + "some words\n" * 6_000)

    with pytest.raises(SourceError, match="over the limit of 60,000"):
        load_csv(path)


def write_pdf(tmp_path, page_texts, password=None):
    """Make a small PDF with one line of text per page; "" gives a blank page."""
    writer = PdfWriter()
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    for text in page_texts:
        page = writer.add_blank_page(width=300, height=300)
        if text:
            fonts = DictionaryObject({NameObject("/F1"): font})
            page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): fonts})
            content = DecodedStreamObject()
            content.set_data(f"BT /F1 12 Tf 20 200 Td ({text}) Tj ET".encode("ascii"))
            page[NameObject("/Contents")] = writer._add_object(content)
    if password:
        writer.encrypt(password, algorithm="RC4-128")
    path = tmp_path / "report.pdf"
    writer.write(path)
    return path


def test_each_pdf_page_becomes_a_segment(tmp_path):
    path = write_pdf(tmp_path, ["Ada founded Acme.", "Acme is in London."])

    segments = load_pdf(path)

    assert [segment.text.strip() for segment in segments] == [
        "Ada founded Acme.",
        "Acme is in London.",
    ]
    assert segments[0].location == Location("report.pdf", "page", 1)
    assert segments[1].location == Location("report.pdf", "page", 2)


def test_pdf_blank_pages_are_skipped_but_still_counted(tmp_path):
    segments = load_pdf(write_pdf(tmp_path, ["", "Ada founded Acme."]))

    assert [segment.location.number for segment in segments] == [2]


def test_pdf_without_text_is_reported_as_scanned(tmp_path):
    with pytest.raises(SourceError, match="report.pdf: has no selectable text"):
        load_pdf(write_pdf(tmp_path, ["", ""]))


def test_pdf_at_the_page_limit_is_accepted(tmp_path):
    assert len(load_pdf(write_pdf(tmp_path, ["Hello"] * MAX_PDF_PAGES))) == 20


def test_pdf_over_the_page_limit_is_rejected(tmp_path):
    path = write_pdf(tmp_path, ["Hello"] * (MAX_PDF_PAGES + 1))

    with pytest.raises(SourceError, match="21 pages is over the limit of 20"):
        load_pdf(path)


def test_pdf_with_a_password_is_reported(tmp_path):
    path = write_pdf(tmp_path, ["Secret"], password="test-only")

    with pytest.raises(SourceError, match="report.pdf: is protected"):
        load_pdf(path)


@pytest.mark.parametrize("content", [b"", b"this is not a PDF"])
def test_damaged_pdf_is_reported(tmp_path, content):
    path = tmp_path / "broken.pdf"
    path.write_bytes(content)

    with pytest.raises(SourceError, match="broken.pdf: could not be read as a PDF"):
        load_pdf(path)


def test_missing_pdf_is_reported(tmp_path):
    with pytest.raises(SourceError, match="missing.pdf: file not found"):
        load_pdf(tmp_path / "missing.pdf")
