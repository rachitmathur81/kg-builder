import anthropic
import httpx2
import langchain_anthropic
import langchain_openai
import openai
import pytest
from langchain_core.messages import AIMessage

from kg_builder.config import Config
from kg_builder.llm import FoundRelationship, LLMError, Reply, connect

REQUEST = httpx2.Request("POST", "https://example.com")
REPLY = Reply(
    relationships=[
        FoundRelationship(
            start_name="Ada",
            start_type="Person",
            relationship_type="FOUNDED",
            end_name="Acme",
            end_type="Company",
            segment_number=1,
            quote="Ada founded Acme.",
        )
    ]
)


class FakeModel:
    """Stands in for both LangChain models. Set outcome to what it returns or raises."""

    def __init__(self, **settings):
        self.settings = settings
        FakeModel.latest = self

    def with_structured_output(self, schema, **settings):
        return self

    def invoke(self, messages):
        self.messages = messages
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome


@pytest.fixture(params=[(anthropic, "claude-test"), (openai, "gpt-test")], ids=["claude", "gpt"])
def provider(request, monkeypatch):
    """Run the test once for each provider, giving its error module and a model name."""
    monkeypatch.setattr(langchain_anthropic, "ChatAnthropic", FakeModel)
    monkeypatch.setattr(langchain_openai, "ChatOpenAI", FakeModel)
    return request.param


def ask(model, outcome):
    ask_llm = connect(Config(api_key="not-a-real-key", model=model), "Be exact.")
    FakeModel.latest.outcome = outcome
    return ask_llm("prompt")


def result(parsed, reason="stop"):
    raw = AIMessage("", response_metadata={"normalized_finish_reason": reason})
    return {"raw": raw, "parsed": parsed, "parsing_error": None}


def test_prompt_is_sent_and_reply_returned(provider):
    _, model = provider

    assert ask(model, result(REPLY)) == REPLY
    assert FakeModel.latest.settings["model"] == model
    assert FakeModel.latest.messages == [("system", "Be exact."), ("human", "prompt")]


@pytest.mark.parametrize(
    ("outcome", "message"),
    [
        (result(None, "refusal"), "declined"),
        (result(None, "content_filter"), "declined"),
        (result(None, "length"), "cut off"),
        (result(None), "not in the expected form"),
    ],
)
def test_unusable_replies_are_explained(provider, outcome, message):
    with pytest.raises(LLMError, match=message):
        ask(provider[1], outcome)


@pytest.mark.parametrize(
    ("error", "status", "message"),
    [
        ("AuthenticationError", 401, "key was not accepted. Check (ANTHROPIC|OPENAI)_API_KEY"),
        ("NotFoundError", 404, "the model (claude|gpt)-test was not found"),
        ("RateLimitError", 429, "rate limit"),
        ("BadRequestError", 400, "the LLM call failed: details"),
    ],
)
def test_failed_calls_are_explained(provider, error, status, message):
    errors, model = provider
    response = httpx2.Response(status, request=REQUEST)

    with pytest.raises(LLMError, match=message):
        ask(model, getattr(errors, error)("details", response=response, body=None))


def test_lost_connection_is_explained(provider):
    errors, model = provider

    with pytest.raises(LLMError, match="could not be reached"):
        ask(model, errors.APIConnectionError(request=REQUEST))


def test_openai_account_without_credit_is_explained(provider):
    response = httpx2.Response(429, request=REQUEST)
    error = openai.RateLimitError("details", response=response, body={"code": "insufficient_quota"})

    with pytest.raises(LLMError, match="OpenAI account has no credit left"):
        ask_openai = connect(Config(api_key="not-a-real-key", model="gpt-test"), "")
        FakeModel.latest.outcome = error
        ask_openai("prompt")


def test_openai_is_asked_not_to_store_the_text(provider):
    connect(Config(api_key="not-a-real-key", model="gpt-test"), "")

    assert FakeModel.latest.settings["store"] is False
