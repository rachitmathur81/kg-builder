from datetime import datetime

import pytest
import rdflib
from rdflib import RDF

from kg_builder.extractor import FoundRelationship, LLMError, Reply
from kg_builder.pipeline import _new_folder, run

FACTS = {
    "Ada founded Acme.": ("Ada", "Person", "FOUNDED", "Acme", "Company"),
    "ACME is based in London.": ("ACME", "Company", "BASED_IN", "London", "Place"),
    "name: Bob; employer: Acme": ("Bob", "Person", "WORKS_FOR", "Acme", "Company"),
}


class FakeLLM:
    """Reports the facts above that appear in the prompt, and remembers every prompt."""

    def __init__(self, invent=False, fail_on=None):
        self.prompts = []
        self.invent = invent
        self.fail_on = fail_on

    def __call__(self, prompt):
        self.prompts.append(prompt)
        if self.fail_on and self.fail_on in prompt:
            raise LLMError("the LLM could not be reached.")
        facts = {quote: fact for quote, fact in FACTS.items() if quote in prompt}
        if self.invent:
            facts["Ada sold Acme."] = ("Ada", "Person", "SOLD", "Acme", "Company")
        return Reply(
            relationships=[
                FoundRelationship(
                    start_name=start,
                    start_type=start_type,
                    relationship_type=type_,
                    end_name=end,
                    end_type=end_type,
                    segment_number=1,
                    quote=quote,
                )
                for quote, (start, start_type, type_, end, end_type) in facts.items()
            ]
        )


@pytest.fixture
def make(tmp_path):
    """Create a source file and return its path as the user would type it."""

    def make_file(name, content):
        path = tmp_path / name
        path.write_text(content, encoding="utf-8")
        return str(path)

    return make_file


@pytest.fixture
def output(tmp_path):
    return tmp_path / "output"


def test_several_sources_give_one_merged_graph(make, output):
    sources = [
        make("a.txt", "Ada founded Acme."),
        make("b.md", "ACME is based in London."),
        make("c.csv", "name,employer\nBob,Acme\n"),
    ]

    result = run(sources, FakeLLM(), output)

    assert result.sources_used == tuple(sources)
    assert result.failed_sources == ()
    assert result.entity_count == 4  # Ada, Acme, London, Bob
    assert result.relationship_count == 3


def test_both_files_are_written_and_agree(make, output):
    result = run([make("a.txt", "Ada founded Acme.\nACME is based in London.")], FakeLLM(), output)

    assert result.output_folder.parent == output
    assert "a.txt, chunk 1" in (result.output_folder / "graph.html").read_text(encoding="utf-8")
    rdf = rdflib.Graph().parse(result.output_folder / "ontology.ttl")
    assert len(list(rdf.subjects(RDF.type, RDF.Statement))) == result.relationship_count == 2


def test_bad_source_is_reported_and_the_others_still_run(make, output):
    good = make("a.txt", "Ada founded Acme.")

    result = run(["missing.txt", good, "photo.png"], FakeLLM(), output)

    assert result.sources_used == (good,)
    assert [failure.source for failure in result.failed_sources] == ["missing.txt", "photo.png"]
    assert "file not found" in result.failed_sources[0].reason
    assert (result.output_folder / "graph.html").exists()


def test_source_that_fails_halfway_adds_nothing(make, output):
    paragraphs = ["Ada founded Acme.", *["Filler words here. " * 100] * 4, "BROKEN"]
    half = make("half.txt", "\n\n".join(paragraphs))
    good = make("b.txt", "ACME is based in London.")
    llm = FakeLLM(fail_on="BROKEN")

    result = run([half, good], llm, output)

    assert len(llm.prompts) == 3  # two parts of half.txt, then b.txt
    assert result.failed_sources[0].source == half
    assert result.relationship_count == 1


def test_invented_quotes_are_counted(make, output):
    result = run([make("a.txt", "Ada founded Acme.")], FakeLLM(invent=True), output)

    assert result.relationship_count == 1
    assert result.dropped_count == 1


def test_nothing_is_written_without_relationships(make, output):
    result = run([make("a.txt", "Nothing to see here.")], FakeLLM(), output)

    assert result.output_folder is None
    assert result.relationship_count == 0
    assert not output.exists()


def test_types_are_carried_over_to_the_next_source(make, output):
    llm = FakeLLM()

    run([make("a.txt", "Ada founded Acme."), make("b.txt", "Other text.")], llm, output)

    assert "Relationship types: FOUNDED" in llm.prompts[1]


def test_repeated_source_is_processed_once(make, output):
    source = make("a.txt", "Ada founded Acme.")
    llm = FakeLLM()

    run([source, f" {source} "], llm, output)

    assert len(llm.prompts) == 1


def test_progress_goes_from_start_to_finish(make, output):
    source = make("a.txt", "Ada founded Acme.")
    steps = []

    run([source, "missing.txt"], FakeLLM(), output, steps.append)

    assert [(step.source, step.message, step.fraction) for step in steps] == [
        (source, "Reading", 0),
        (source, "Finding relationships, part 1 of 1", 0),
        (source, "Done", 0.5),
        ("missing.txt", "Reading", 0.5),
        ("missing.txt", "Failed", 1),
    ]


def test_earlier_results_are_never_overwritten(output):
    now = datetime(2026, 12, 24, 9, 30, 5)

    names = [_new_folder(output, now).name for _ in range(3)]

    assert names == ["2026-12-24_09-30-05", "2026-12-24_09-30-05_2", "2026-12-24_09-30-05_3"]
