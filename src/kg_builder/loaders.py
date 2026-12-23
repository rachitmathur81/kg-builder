"""Turn a source into segments of text that remember where they came from."""

from pathlib import Path

from langchain_text_splitters import RecursiveCharacterTextSplitter

from kg_builder.models import Location, Segment, SourceError

MAX_CHARACTERS = 60_000  # about 20 pages
CHUNK_CHARACTERS = 2_000

# Where to split, best place first: paragraph, line, sentence, word, anywhere.
SEPARATORS = ["\n\n", "\n", ". ", " ", ""]


def load_text(path: Path) -> list[Segment]:
    """Load a .txt or .md file as numbered chunks."""
    text = _read_utf8(path)
    _check_size(text, path.name)
    return _split_into_chunks(text, path.name)


def _read_utf8(path: Path) -> str:
    if not path.is_file():
        raise SourceError(f"{path.name}: file not found. Check the path.")
    try:
        # utf-8-sig also accepts the invisible marker some Windows apps add.
        return path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as error:
        raise SourceError(
            f"{path.name}: not readable as UTF-8 text. Save it as UTF-8 and try again."
        ) from error
    except OSError as error:
        raise SourceError(
            f"{path.name}: could not be opened. Check that you have permission to read it."
        ) from error


def _check_size(text: str, source: str) -> None:
    if not text.strip():
        raise SourceError(f"{source}: contains no text. Choose another source.")
    if len(text) > MAX_CHARACTERS:
        raise SourceError(
            f"{source}: {len(text):,} characters is over the limit of "
            f"{MAX_CHARACTERS:,}. Split it into smaller sources."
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
