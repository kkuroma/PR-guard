"""
Calls the OpenAI-compatible endpoint and counts what each call costs

Reasoning text is kept for the trace but never sent back to the model
"""

import datetime
import time
from dataclasses import dataclass

import openai
from openai import AsyncOpenAI

from pr_guard.settings import ModelSettings


class EmptyStream(openai.OpenAIError):
    """The endpoint closed a stream without sending anything, which the runner treats as an outage"""


@dataclass
class Usage:
    """Token and call counts for one agent role in one review"""

    prompt_tokens: int = 0
    completion_tokens: int = 0
    cached_tokens: int = 0
    calls: int = 0
    tool_calls: int = 0


@dataclass(frozen=True)
class Reply:
    """One assistant turn, split into what goes back to the model and what only the trace keeps"""

    message: dict
    reasoning: str
    finish_reason: str
    call: dict


class LLM:
    """A chat client bound to one endpoint, model and sampling setting"""

    def __init__(self, settings: ModelSettings) -> None:
        self.settings = settings
        self.client = AsyncOpenAI(base_url=settings.base_url, api_key=settings.api_key, max_retries=2, timeout=900)

    async def chat(
        self,
        messages: list[dict],
        tools: list[dict],
        seed: int,
        usage: Usage,
        thinking: bool = True,
        force_tool: bool = False,
    ) -> Reply:
        """
        Runs one streamed chat completion and adds its cost to a usage counter

        Streaming keeps proxies such as Cloudflare from cutting long generations at their idle timeout

        Args:
            messages: Conversation so far in OpenAI format.
            tools: Tool schemas the model may call, empty for none.
            seed: Sampling seed passed to the endpoint.
            usage: Counter updated in place.
            thinking: False asks the chat template to skip the reasoning block.
            force_tool: True requires the reply to be a tool call.

        Returns:
            The assistant turn, reassembled from the stream.

        Raises:
            EmptyStream: When the stream ends without a single chunk.
        """
        kwargs: dict = {
            "model": self.settings.model_id,
            "messages": messages,
            "temperature": self.settings.temperature,
            "max_tokens": self.settings.max_tokens,
            "seed": seed,
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        if tools:
            kwargs["tools"] = tools
            if force_tool:
                kwargs["tool_choice"] = "required"
        if not thinking:
            kwargs["extra_body"] = {"chat_template_kwargs": {"enable_thinking": False}}
        started = datetime.datetime.now(datetime.UTC).isoformat(timespec="milliseconds")
        clock = time.monotonic()
        content: list[str] = []
        reasoning: list[str] = []
        calls: dict[int, dict] = {}
        finish = ""
        first_token = None
        meta: dict = {"usage": {}, "timings": {}, "id": "", "model": "", "chunks": 0}
        stream = await self.client.chat.completions.create(**kwargs)
        async for chunk in stream:
            meta["chunks"] += 1
            meta["id"] = meta["id"] or chunk.id
            meta["model"] = meta["model"] or chunk.model
            extra = chunk.model_extra or {}
            if extra.get("timings"):
                meta["timings"] = extra["timings"]
            if chunk.usage:
                meta["usage"] = chunk.usage.model_dump()
            for choice in chunk.choices:
                delta = choice.delta
                if first_token is None:
                    first_token = round(time.monotonic() - clock, 3)
                if delta.content:
                    content.append(delta.content)
                dx = delta.model_extra or {}
                thought = dx.get("reasoning_content") or dx.get("reasoning")
                if thought:
                    reasoning.append(str(thought))
                for tc in delta.tool_calls or []:
                    slot = calls.setdefault(
                        tc.index, {"id": "", "type": "function", "function": {"name": "", "arguments": ""}}
                    )
                    if tc.id:
                        slot["id"] = tc.id
                    if tc.function and tc.function.name:
                        slot["function"]["name"] += tc.function.name
                    if tc.function and tc.function.arguments:
                        slot["function"]["arguments"] += tc.function.arguments
                if choice.finish_reason:
                    finish = choice.finish_reason
        if not meta["chunks"]:
            raise EmptyStream("endpoint returned an empty stream")
        latency = round(time.monotonic() - clock, 3)
        spent = meta["usage"] or {}
        usage.calls += 1
        usage.prompt_tokens += spent.get("prompt_tokens") or 0
        usage.completion_tokens += spent.get("completion_tokens") or 0
        usage.cached_tokens += (spent.get("prompt_tokens_details") or {}).get("cached_tokens") or 0
        tool_calls = [calls[i] for i in sorted(calls)]
        usage.tool_calls += len(tool_calls)
        message: dict = {"role": "assistant", "content": "".join(content)}
        if tool_calls:
            message["tool_calls"] = tool_calls
        skip = ("messages", "tools", "stream", "stream_options", "extra_body")
        params = {k: v for k, v in kwargs.items() if k not in skip} | {"thinking": thinking}
        call = {
            "started": started,
            "latency_seconds": latency,
            "first_token_seconds": first_token,
            "request": {**params, "n_messages": len(messages), "tools": [t["function"]["name"] for t in tools]},
            "response": {**meta, "finish_reason": finish, "message": message},
        }
        return Reply(message, "".join(reasoning), finish, call)
