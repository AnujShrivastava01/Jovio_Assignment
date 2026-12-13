"""Model construction and a reliable structured-output helper.

All LLM access goes through `structured()` and `tool_model()`, which keeps the
nodes provider-agnostic and lets the tests swap in fakes.
"""

from __future__ import annotations

import logging
from functools import lru_cache
from typing import TypeVar

from langchain.chat_models import init_chat_model
from langchain_core.exceptions import OutputParserException
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import BaseMessage, HumanMessage
from pydantic import BaseModel, ValidationError

from .config import settings

log = logging.getLogger(__name__)
T = TypeVar("T", bound=BaseModel)


class LLMError(RuntimeError):
    pass


@lru_cache(maxsize=8)
def _chat_model(model: str, effort: str | None = None) -> BaseChatModel:
    kwargs = {"max_tokens": 16000, "timeout": 300, "max_retries": 2}
    if settings.llm_provider == "anthropic":
        # Stream responses so long outputs don't hit the HTTP timeout.
        kwargs["streaming"] = True
        if effort:
            kwargs["reasoning_effort"] = effort  # low = less thinking, faster and cheaper
    return init_chat_model(model, model_provider=settings.llm_provider, **kwargs)


def _structured_runnable(model: str, schema: type[BaseModel], effort: str | None = None):
    llm = _chat_model(model, effort)
    # Anthropic: use the native structured-output feature rather than forced tool
    # calling (forced tool_choice is rejected by the newest Claude models).
    if settings.llm_provider == "anthropic":
        return llm.with_structured_output(schema, method="json_schema")
    return llm.with_structured_output(schema)


def structured(schema: type[T], messages: list[BaseMessage], retries: int = 2,
               effort: str | None = None) -> T:
    """Invoke the model constrained to `schema`.

    `effort` ("low", "medium", "high") sets how much the model reasons first;
    simple extraction uses "low".

    Retries on malformed / invalid output (feeding the validation error back to
    the model), then falls back to LLM_FALLBACK_MODEL if one is configured.
    """
    models = [settings.llm_model] + (
        [settings.llm_fallback_model] if settings.llm_fallback_model else []
    )
    last_err: Exception | None = None
    for model in models:
        convo = list(messages)
        for attempt in range(retries + 1):
            try:
                result = _structured_runnable(model, schema, effort).invoke(convo)
                if isinstance(result, dict):  # some providers return dicts
                    result = schema.model_validate(result)
                if result is None:
                    raise OutputParserException("model returned no structured output")
                return result
            except (ValidationError, OutputParserException, ValueError) as e:
                last_err = e
                log.warning("structured output failed (%s, attempt %d): %s", model, attempt + 1, e)
                convo = list(messages) + [
                    HumanMessage(
                        f"Your previous output was invalid: {str(e)[:500]}. "
                        f"Return output that matches the {schema.__name__} schema exactly."
                    )
                ]
            except Exception as e:  # provider/API error: move to the fallback model
                last_err = e
                log.warning("model %s errored: %s", model, e)
                break
    raise LLMError(f"Could not get valid {schema.__name__} from the model: {last_err}")


def tool_model(tools: list) -> BaseChatModel:
    """Chat model with the jobs tool bound; the model decides how to call it."""
    llm = _chat_model(settings.llm_model).bind_tools(tools)
    if settings.llm_fallback_model:
        llm = llm.with_fallbacks([_chat_model(settings.llm_fallback_model).bind_tools(tools)])
    return llm
