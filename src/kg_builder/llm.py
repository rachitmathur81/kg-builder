"""Connect to an LLM. This is the only module that knows about Anthropic and OpenAI."""

from collections.abc import Callable

from pydantic import BaseModel, Field, ValidationError

from kg_builder.config import OPENAI, Config

MAX_REPLY_TOKENS = 16_000
REPLY_TIMEOUT_SECONDS = 180

DECLINED = "the LLM declined to analyse this text."
CUT_OFF = "the LLM's answer was too long and was cut off. Use a smaller source."
WRONG_FORM = "the LLM's answer was not in the expected form. Try again."


class FoundRelationship(BaseModel):
    """One relationship as the LLM reports it, before it is checked."""

    start_name: str
    start_type: str
    relationship_type: str
    end_name: str
    end_type: str
    segment_number: int = Field(description="Number of the segment that holds the quote")
    quote: str = Field(description="Exact words copied from that segment")


class Reply(BaseModel):
    """The structure that the LLM must answer in."""

    relationships: list[FoundRelationship]


class LLMError(Exception):
    """The LLM gave no usable answer."""


# Takes a prompt and returns the reply. Tests pass in a fake one.
AskLLM = Callable[[str], Reply]


def connect(config: Config, instructions: str) -> AskLLM:
    """Return a function that sends a prompt to the configured LLM."""
    load = _load_openai if config.provider is OPENAI else _load_anthropic
    chat_model, errors = load(config)
    model = chat_model.with_structured_output(Reply, method="json_schema", include_raw=True)

    def ask(prompt: str) -> Reply:
        # Both libraries use the same names for their errors.
        try:
            result = model.invoke([("system", instructions), ("human", prompt)])
        except errors.AuthenticationError as error:
            raise LLMError(
                f"the API key was not accepted. Check {config.provider.key_name} in .env."
            ) from error
        except errors.NotFoundError as error:
            raise LLMError(
                f"the model {config.model} was not found. Check KG_MODEL in .env."
            ) from error
        except errors.RateLimitError as error:
            if getattr(error, "code", None) == "insufficient_quota":
                raise LLMError(
                    f"your {config.provider.name} account has no credit left."
                ) from error
            raise LLMError("the LLM is over its rate limit. Wait a minute and retry.") from error
        except errors.APIStatusError as error:
            raise LLMError(f"the LLM call failed: {error.message}") from error
        except errors.APIConnectionError as error:
            raise LLMError("the LLM could not be reached. Check your connection.") from error
        except ValidationError as error:
            raise LLMError(WRONG_FORM) from error
        # Only OpenAI has the next two. For Anthropic, () means "catch nothing".
        except getattr(errors, "LengthFinishReasonError", ()) as error:
            raise LLMError(CUT_OFF) from error
        except getattr(errors, "ContentFilterFinishReasonError", ()) as error:
            raise LLMError(DECLINED) from error
        return _read_reply(result)

    return ask


# Each library takes seconds to load, so only the one in use is imported.


def _load_anthropic(config: Config):
    import anthropic
    from langchain_anthropic import ChatAnthropic

    model = ChatAnthropic(
        model=config.model,
        api_key=config.api_key,
        max_tokens=MAX_REPLY_TOKENS,
        timeout=REPLY_TIMEOUT_SECONDS,
    )
    return model, anthropic


def _load_openai(config: Config):
    import openai
    from langchain_openai import ChatOpenAI

    model = ChatOpenAI(
        model=config.model,
        api_key=config.api_key,
        max_tokens=MAX_REPLY_TOKENS,
        timeout=REPLY_TIMEOUT_SECONDS,
        store=False,  # asks OpenAI not to keep the conversation for later use
    )
    return model, openai


def _read_reply(result: dict) -> Reply:
    reason = result["raw"].response_metadata.get("normalized_finish_reason")
    if reason in ("refusal", "content_filter"):
        raise LLMError(DECLINED)
    if reason == "length":
        raise LLMError(CUT_OFF)
    if result["parsed"] is None:
        raise LLMError(WRONG_FORM)
    return result["parsed"]
