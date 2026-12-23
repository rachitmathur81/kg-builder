from email.message import Message
from io import BytesIO
from urllib.error import HTTPError, URLError

import pytest
from pypdf import PageObject, PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from kg_builder import loaders
from kg_builder.loaders import (
    CHUNK_CHARACTERS,
    MAX_CHARACTERS,
    MAX_PDF_PAGES,
    load_csv,
    load_pdf,
    load_source,
    load_text,
    load_url,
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


def test_broken_characters_in_a_pdf_are_replaced(tmp_path, monkeypatch):
    # "\ud835" is half a character; the pair "\ud83d\ude00" is a whole one in two halves.
    monkeypatch.setattr(PageObject, "extract_text", lambda page: "a\ud835b \ud83d\ude00")

    text = load_pdf(write_pdf(tmp_path, ["Hello"]))[0].text

    assert text == "a\ufffdb \U0001f600"
    text.encode("utf-8")  # would raise an error if anything were still broken


def test_missing_pdf_is_reported(tmp_path):
    with pytest.raises(SourceError, match="missing.pdf: file not found"):
        load_pdf(tmp_path / "missing.pdf")


URL = "https://example.com/news"
ARTICLE = "Ada founded Acme in London, and the company now builds engines. " * 10
PAGE = f"""<html><head><title>News</title></head><body>
<nav><a href="/">Home</a> <a href="/shop">Shop menu</a></nav>
<article><h1>Acme news</h1><p>{ARTICLE}</p></article>
<footer>Cookie settings</footer></body></html>"""


class FakeResponse(BytesIO):
    """Stands in for the reply from a web server."""

    def __init__(self, body, content_type="text/html; charset=utf-8"):
        super().__init__(body)
        self.headers = Message()
        self.headers["Content-Type"] = content_type


@pytest.fixture
def web(monkeypatch):
    """Replace the internet: call web(reply) to choose what the site answers."""
    requested = []

    def set_reply(reply):
        def fake_urlopen(request, timeout):
            requested.append(request.full_url)
            if isinstance(reply, Exception):
                raise reply
            return reply

        monkeypatch.setattr(loaders, "urlopen", fake_urlopen)
        return requested

    return set_reply


def test_web_page_keeps_only_the_main_content(web):
    web(FakeResponse(PAGE.encode()))

    segments = load_url(URL)

    text = " ".join(segment.text for segment in segments)
    assert "Ada founded Acme in London" in text
    assert "Shop menu" not in text
    assert "Cookie settings" not in text
    assert segments[0].location == Location(URL, "chunk", 1)


def test_web_address_with_accents_is_encoded(web):
    requested = web(FakeResponse(PAGE.encode()))

    load_url("https://example.com/Zürich?q=a%20b")

    assert requested == ["https://example.com/Z%C3%BCrich?q=a%20b"]


def test_web_page_without_text_is_reported(web):
    web(FakeResponse(b"<html><body><script>start()</script></body></html>"))

    with pytest.raises(SourceError, match="no readable text found"):
        load_url(URL)


def test_web_page_over_the_limit_is_rejected(web):
    paragraphs = "".join(f"<p>Paragraph {n}. {ARTICLE}</p>" for n in range(120))
    web(FakeResponse(f"<html><body><article>{paragraphs}</article></body></html>".encode()))

    with pytest.raises(SourceError, match="over the limit of 60,000"):
        load_url(URL)


def test_very_large_download_is_stopped(web, monkeypatch):
    monkeypatch.setattr(loaders, "MAX_DOWNLOAD_BYTES", 100)
    web(FakeResponse(PAGE.encode()))

    with pytest.raises(SourceError, match="too large to download"):
        load_url(URL)


def test_link_that_is_not_a_web_page_is_reported(web):
    web(FakeResponse(b"%PDF-1.7", content_type="application/pdf"))

    with pytest.raises(SourceError, match=r"is not a web page \(application/pdf\)"):
        load_url(URL)


def test_error_from_the_site_is_reported(web):
    web(HTTPError(URL, 404, "Not Found", Message(), None))

    with pytest.raises(SourceError, match="error 404"):
        load_url(URL)


@pytest.mark.parametrize("error", [URLError("no such host"), TimeoutError()])
def test_unreachable_site_is_reported(web, error):
    web(error)

    with pytest.raises(SourceError, match="could not be reached"):
        load_url(URL)


def test_load_source_picks_the_loader_by_file_type(tmp_path):
    text = tmp_path / "NOTES.TXT"
    text.write_text("Hello", encoding="utf-8")

    assert load_source(str(text))[0].location.unit == "chunk"
    assert load_source(str(write_csv(tmp_path, "name\nAda\n")))[0].location.unit == "row"
    assert load_source(str(write_pdf(tmp_path, ["Hello"])))[0].location.unit == "page"


def test_load_source_recognises_web_addresses(web):
    web(FakeResponse(PAGE.encode()))

    assert load_source(f"  {URL} ")[0].location.source == URL


@pytest.mark.parametrize("source", ["photo.png", "www.example.com", "ftp://x.org/a", "", "README"])
def test_load_source_rejects_other_types(source):
    with pytest.raises(SourceError, match="not supported"):
        load_source(source)
