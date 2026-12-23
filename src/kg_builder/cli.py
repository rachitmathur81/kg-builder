"""The command line: kg-builder [<source> ...]. Without a source it opens the web page."""

import argparse
import logging
import sys
import warnings
from collections.abc import Sequence

from kg_builder import web
from kg_builder.config import Config, ConfigError, load_config
from kg_builder.models import RunResult

OK = 0
FAILED = 1
STOPPED = 130  # the usual exit code after Ctrl+C


def main(arguments: Sequence[str] | None = None) -> int:
    """Run the command and return its exit code: 0 only if everything worked."""
    _prepare_output()
    sources = _make_parser().parse_args(arguments).sources
    if not sources:
        web.serve()
        return OK
    try:
        return _build(sources, load_config())
    except ConfigError as error:
        print(error, file=sys.stderr)
    except OSError as error:
        print(f"The results could not be saved: {error}", file=sys.stderr)
    except KeyboardInterrupt:
        print("Stopped before finishing.", file=sys.stderr)
        return STOPPED
    return FAILED


def _build(sources: Sequence[str], config: Config) -> int:
    print(f"Starting. The text of your sources is sent to {config.provider.name}.", flush=True)
    # Imported here because these modules take seconds to load, and help and
    # settings errors should appear at once.
    from kg_builder.extractor import INSTRUCTIONS
    from kg_builder.llm import connect
    from kg_builder.pipeline import Progress, run

    def show(progress: Progress) -> None:
        print(f"[{progress.fraction:4.0%}] {progress.source}: {progress.message}", flush=True)

    result = run(sources, connect(config, INSTRUCTIONS), report=show)
    print()
    print(_summary(result))
    return OK if result.output_folder and not result.failed_sources else FAILED


def _summary(result: RunResult) -> str:
    lines = [f"Sources used:   {len(result.sources_used)}"]
    if result.failed_sources:
        lines.append(f"Sources failed: {len(result.failed_sources)}")
        lines += [f"  - {failure.reason}" for failure in result.failed_sources]
    lines.append(f"Entities:       {result.entity_count}")
    lines.append(f"Relationships:  {result.relationship_count}")
    if result.dropped_count:
        lines.append(f"Dropped:        {result.dropped_count} (no matching quote in the source)")
    lines.append("")
    if result.output_folder:
        folder = result.output_folder.resolve()
        lines.append(f"Results: {folder}")
        lines += [f"  {file.name}" for file in sorted(folder.iterdir())]
    else:
        lines.append("No relationships were found, so no files were written.")
    return "\n".join(lines)


def _make_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="kg-builder",
        description="Turn documents and web pages into a knowledge graph.",
        epilog="The text of your sources is sent to the company whose model you use, "
        "Anthropic or OpenAI. "
        "Do not use confidential documents without permission.",
    )
    parser.add_argument(
        "sources",
        nargs="*",
        metavar="source",
        help="a .txt, .md, .csv or .pdf file, or a web address; leave it out to open the web page",
    )
    return parser


def _prepare_output() -> None:
    """Keep library messages away from the user, and never fail on unusual characters."""
    warnings.filterwarnings("ignore", message="SOCKS support")
    for library in ("pypdf", "trafilatura"):
        logging.getLogger(library).setLevel(logging.CRITICAL)
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(errors="replace")
