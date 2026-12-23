import anthropic
import httpx2
import pytest
from langchain_core.messages import AIMessage

from kg_builder import extractor
from kg_builder.config import Config
from kg_builder.extractor import FoundRelationship, LLMError, Reply, connect, extract
from kg_builder.models import (
    Entity,
    Evidence,
    Location,
    Relationship,
    Segment,
    SourceError,
)

BATCH = [
    Segment("Ada founded Acme\nin 2016.", Location("report.pdf", "page", 1)),
    Segment("Acme is based in London.", Location("report.pdf", "page", 2)),
]


def found(**changes):
    values = {
        "start_name": "Ada",
        "start_type": "Person",
        "relationship_type": "FOUNDED",
        "end_name": "Acme",
        "end_type": "Company",
        "segment_number": 1,
        "quote": "Ada founded Acme in 2016.",
    }
    return FoundRelationship(**(values | changes))


class FakeLLM:
    """Gives a prepared answer and remembers the prompt."""

    def __init__(self, *relationships):
        self.reply = Reply(relationships=list(relationships))

    def __call__(self, prompt):
        self.prompt = prompt
        return self.reply


def test_supported_relationship_is_kept_with_its_location():
    result = extract(BATCH, FakeLLM(found()))

    assert result.dropped_count == 0
    assert result.relationships == (
        Relationship(
            start=Entity("Ada", "Person"),
            type="FOUNDED",
            end=Entity("Acme", "Company"),
            evidence=(Evidence("Ada founded Acme in 2016.", BATCH[0].location),),
        ),
    )


def test_invented_quote_is_dropped_and_counted():
    result = extract(BATCH, FakeLLM(found(), found(quote="Ada sold Acme.")))

    assert len(result.relationships) == 1
    assert result.dropped_count == 1


@pytest.mark.parametrize("wrong_number", [2, 0, -1, 99])
def test_wrong_segment_number_is_corrected(wrong_number):
    result = extract(BATCH, FakeLLM(found(segment_number=wrong_number)))

    assert result.relationships[0].evidence[0].location == BATCH[0].location


def test_reported_segment_wins_when_the_quote_is_in_several():
    batch = [Segment("Ada founded Acme.", Location("a.csv", "row", n)) for n in (2, 3)]

    result = extract(batch, FakeLLM(found(segment_number=2, quote="Ada founded Acme.")))

    assert result.relationships[0].evidence[0].location.number == 3


@pytest.mark.parametrize("field", ["start_name", "end_type", "relationship_type", "quote"])
def test_blank_answers_are_dropped(field):
    result = extract(BATCH, FakeLLM(found(**{field: "  "})))

    assert result.relationships == ()
    assert result.dropped_count == 1


def test_names_and_types_are_tidied():
    result = extract(
        BATCH, FakeLLM(found(start_name=" Ada \n King ", start_type="person", relationship_type="co-founded by"))
    )

    assert result.relationships[0].start == Entity("Ada King", "Person")
    assert result.relationships[0].type == "CO_FOUNDED_BY"


def test_prompt_numbers_the_segments():
    llm = FakeLLM()

    extract(BATCH, llm)

    assert '<segment number="1">\nAda founded Acme' in llm.prompt
    assert '<segment number="2">\nAcme is based' in llm.prompt
    assert "Reuse" not in llm.prompt


def test_prompt_offers_types_used_earlier():
    earlier = extract(BATCH, FakeLLM(found())).relationships
    llm = FakeLLM()

    extract(BATCH, llm, earlier)

    assert "Entity types: Company, Person" in llm.prompt
    assert "Relationship types: FOUNDED" in llm.prompt


def test_llm_failure_names_the_source():
    def failing_llm(prompt):
        raise LLMError("the LLM could not be reached.")

    with pytest.raises(SourceError, match="report.pdf: the LLM could not be reached"):
        extract(BATCH, failing_llm)


# The tests below cover connect(), with a stand-in for the LangChain model.


@pytest.fixture
def claude(monkeypatch):
    """Call claude(outcome) to choose what the model returns or raises."""

    def set_outcome(outcome):
        class FakeModel:
            def __init__(self, **settings):
                pass

            def with_structured_output(self, schema, **settings):
                return self

            def invoke(self, messages):
                if isinstance(outcome, Exception):
                    raise outcome
                return outcome

        monkeypatch.setattr(extractor, "ChatAnthropic", FakeModel)
        return connect(Config(api_key="not-a-real-key"))

    return set_outcome


def model_result(parsed, stop_reason="end_turn"):
    raw = AIMessage("", response_metadata={"stop_reason": stop_reason})
    return {"raw": raw, "parsed": parsed, "parsing_error": None}


def status_error(kind, status):
    response = httpx2.Response(status, request=httpx2.Request("POST", "https://example.com"))
    return kind("credit balance is too low", response=response, body=None)


def test_good_reply_is_returned(claude):
    reply = Reply(relationships=[found()])

    assert claude(model_result(reply))("prompt") == reply


@pytest.mark.parametrize(
    ("outcome", "message"),
    [
        (model_result(None, "refusal"), "declined"),
        (model_result(None, "max_tokens"), "cut off"),
        (model_result(None), "not in the expected form"),
        (status_error(anthropic.AuthenticationError, 401), "key was not accepted"),
        (status_error(anthropic.RateLimitError, 429), "rate limit"),
        (status_error(anthropic.BadRequestError, 400), "credit balance is too low"),
        (
            anthropic.APIConnectionError(request=httpx2.Request("POST", "https://example.com")),
            "could not be reached",
        ),
    ],
)
def test_problems_are_explained(claude, outcome, message):
    with pytest.raises(LLMError, match=message):
        claude(outcome)("prompt")
