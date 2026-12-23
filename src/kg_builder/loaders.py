"""Turn a source into segments of text that remember where they came from."""

import csv
import io
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen

import trafilatura
from langchain_text_splitters import RecursiveCharacterTextSplitter
from pypdf import PdfReader
from pypdf.errors import DependencyError, FileNotDecryptedError

from kg_builder.models import Location, Segment, SourceError

MAX_PDF_PAGES = 20
MAX_CHARACTERS = 60_000  # about 20 pages
CHUNK_CHARACTERS = 2_000
MAX_DOWNLOAD_BYTES = 10_000_000
DOWNLOAD_TIMEOUT_SECONDS = 20

# Where to split, best place first: paragraph, line, sentence, word, anywhere.
SEPARATORS = ["\n\n", "\n", ". ", " ", ""]


def load_source(source: str) -> list[Segment]:
    """Load a file path or web address with the loader that fits it."""
    source = source.strip()
    if source.lower().startswith(("http://", "https://")):
        return load_url(source)
    path = Path(source)
    loader = FILE_LOADERS.get(path.suffix.lower())
    if loader is None:
        raise SourceError(
            f"{source}: this type is not supported. Use a {', '.join(FILE_LOADERS)} file, "
            "or a web address that starts with http:// or https://."
        )
    return loader(path)


def load_text(path: Path) -> list[Segment]:
    """Load a .txt or .md file as numbered chunks."""
    text = _read_utf8(path)
    _check_size(text, path.name)
    return _split_into_chunks(text, path.name)


def load_csv(path: Path) -> list[Segment]:
    """Load a .csv file with a header row as one segment per data row.

    Rows are numbered as a spreadsheet shows them, so the header is row 1.
    """
    rows = _parse_csv(_read_utf8(path), path.name)
    header = rows[0] if rows else []
    segments = []
    for number, row in enumerate(rows[1:], start=2):
        text = _row_to_text(header, row)
        if text:
            segments.append(Segment(text, Location(path.name, "row", number)))
    if not segments:
        raise SourceError(
            f"{path.name}: has no data rows. "
            "It needs a header row and at least one row below it."
        )
    _check_size("\n".join(segment.text for segment in segments), path.name)
    return segments


def load_pdf(path: Path) -> list[Segment]:
    """Load a .pdf file as one segment per page that has text."""
    pages = _read_pdf_pages(_read_bytes(path), path.name)
    segments = [
        Segment(text, Location(path.name, "page", number))
        for number, text in enumerate(pages, start=1)
        if text.strip()
    ]
    if not segments:
        raise SourceError(
            f"{path.name}: has no selectable text. Scanned PDFs are not supported. "
            "Try a version with selectable text."
        )
    return segments


def load_url(url: str) -> list[Segment]:
    """Load the main content of a web page as numbered chunks."""
    text = trafilatura.extract(_download(url), include_comments=False)
    if not text:
        raise SourceError(
            f"{url}: no readable text found. The page may need JavaScript or a sign-in."
        )
    _check_size(text, url)
    return _split_into_chunks(text, url)


# Which loader handles which file type.
FILE_LOADERS = {
    ".txt": load_text,
    ".md": load_text,
    ".csv": load_csv,
    ".pdf": load_pdf,
}


def _read_bytes(path: Path) -> bytes:
    if not path.is_file():
        raise SourceError(f"{path.name}: file not found. Check the path.")
    try:
        return path.read_bytes()
    except OSError as error:
        raise SourceError(
            f"{path.name}: could not be opened. Check that you have permission to read it."
        ) from error


def _read_utf8(path: Path) -> str:
    try:
        # utf-8-sig also accepts the invisible marker some Windows apps add.
        text = _read_bytes(path).decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise SourceError(
            f"{path.name}: not readable as UTF-8 text. Save it as UTF-8 and try again."
        ) from error
    # Windows and old Mac line endings become plain ones.
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _check_size(text: str, source: str) -> None:
    if not text.strip():
        raise SourceError(f"{source}: contains no text. Choose another source.")
    if len(text) > MAX_CHARACTERS:
        raise SourceError(
            f"{source}: {len(text):,} characters is over the limit of "
            f"{MAX_CHARACTERS:,}. Use a smaller source, or split this one."
        )


def _split_into_chunks(text: str, source: str) -> list[Segment]:
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=CHUNK_CHARACTERS,
        chunk_overlap=0,
        separators=SEPARATORS,
        keep_separator="end",  # a full stop stays with its own sentence
    )
    return [
        Segment(text=chunk, location=Location(source, "chunk", number))
        for number, chunk in enumerate(splitter.split_text(text), start=1)
    ]


def _read_pdf_pages(data: bytes, source: str) -> list[str]:
    try:
        reader = PdfReader(io.BytesIO(data))
        count = len(reader.pages)
        if count > MAX_PDF_PAGES:
            raise SourceError(
                f"{source}: {count} pages is over the limit of {MAX_PDF_PAGES}. "
                "Use a smaller source, or split this one."
            )
        return [_repair(page.extract_text()) for page in reader.pages]
    except SourceError:
        raise
    except (FileNotDecryptedError, DependencyError) as error:
        raise SourceError(
            f"{source}: is protected or encrypted. Save an unprotected copy and try again."
        ) from error
    except Exception as error:
        # Damaged PDFs make pypdf fail in many ways, so this catch is broad on purpose.
        raise SourceError(
            f"{source}: could not be read as a PDF. The file may be damaged."
        ) from error


def _repair(text: str) -> str:
    """Replace half characters, which some PDFs contain and which cannot be saved or sent."""
    return text.encode("utf-16", "surrogatepass").decode("utf-16", "replace")


def _download(url: str) -> bytes:
    """Fetch a web page. This is the only function that uses the internet."""
    # Addresses may contain letters such as ü, which must be encoded first.
    address = quote(url, safe="%/:=&?~#+!$,;'@()*[]")
    request = Request(address, headers={"User-Agent": "Mozilla/5.0 (compatible; kg-builder)"})
    try:
        with urlopen(request, timeout=DOWNLOAD_TIMEOUT_SECONDS) as response:
            content_type = response.headers.get_content_type()
            if content_type not in ("text/html", "application/xhtml+xml"):
                raise SourceError(
                    f"{url}: is not a web page ({content_type}). "
                    "If it is a document, download it and add the file."
                )
            data = response.read(MAX_DOWNLOAD_BYTES + 1)
    except HTTPError as error:
        raise SourceError(
            f"{url}: the site answered with error {error.code}. "
            "Check the address, and that the page opens without signing in."
        ) from error
    except (OSError, HTTPException, ValueError) as error:
        raise SourceError(
            f"{url}: could not be reached. Check the address and your connection."
        ) from error
    if len(data) > MAX_DOWNLOAD_BYTES:
        raise SourceError(f"{url}: the page is too large to download. Choose another source.")
    return data


def _parse_csv(text: str, source: str) -> list[list[str]]:
    try:
        # strict reports damaged quoting instead of guessing what was meant.
        return list(csv.reader(io.StringIO(text, newline=""), strict=True))
    except csv.Error as error:
        raise SourceError(
            f"{source}: not a valid CSV file ({error}). "
            "Check for missing or extra quote marks."
        ) from error


def _row_to_text(header: list[str], row: list[str]) -> str:
    """Pair each value with its column name, leaving out empty cells."""
    pairs = []
    for index, value in enumerate(row):
        if not value.strip():
            continue
        name = header[index].strip() if index < len(header) else ""
        pairs.append(f"{name or f'column {index + 1}'}: {value.strip()}")
    return "; ".join(pairs)
