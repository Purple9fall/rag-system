"""Preserve provider tool-call metadata across LlamaIndex chat round trips.

Gemini's OpenAI-compatible API requires opaque thought signatures on continuation.
LlamaIndex 0.14 converts tool calls into blocks that omit provider extras when sent
back. Retain the SDK's original tool-call objects through the legacy serializer.
Signatures stay in in-memory chat only; they are not persisted as run events.
"""
import asyncio

from llama_index.core.base.llms.types import ToolCallBlock
from llama_index.llms.openai_like import OpenAILike
from openai import APITimeoutError


def preserve_tool_metadata(messages):
    converted = []
    for message in messages:
        if message.additional_kwargs.get("tool_calls") and any(isinstance(b, ToolCallBlock) for b in message.blocks):
            message = message.model_copy(deep=True)
            message.blocks = [b for b in message.blocks if not isinstance(b, ToolCallBlock)]
        converted.append(message)
    return converted


class AgentLLM(OpenAILike):
    async def achat(self, messages, **kwargs):
        try:
            # SDK socket timeouts measure individual reads; also bound the entire call.
            return await asyncio.wait_for(
                super().achat(preserve_tool_metadata(messages), **kwargs), timeout=self.timeout)
        except (APITimeoutError, asyncio.TimeoutError) as exc:
            raise TimeoutError(f"LLM API did not respond within the configured {self.timeout}s total request deadline "
                               f"(model={self.model}); no automatic retry was made.") from exc

    def chat(self, messages, **kwargs):
        try:
            return super().chat(preserve_tool_metadata(messages), **kwargs)
        except APITimeoutError as exc:
            raise TimeoutError(f"LLM API did not respond within the configured {self.timeout}s request timeout "
                               f"(model={self.model}); no automatic retry was made.") from exc

