"""Pluggable LLM client abstraction with Gemini, Claude, and OpenAI implementations."""

from __future__ import annotations

import base64
import json
import logging
from abc import ABC, abstractmethod
from typing import Any

from pydantic import BaseModel

from agent.config import BrainConfig, get_api_key

logger = logging.getLogger(__name__)


class LLMClient(ABC):
    """Abstract base class for LLM providers."""

    @abstractmethod
    async def generate(
        self,
        system_prompt: str,
        messages: list[dict[str, Any]],
        images: list[bytes] | None = None,
    ) -> str:
        """Generate a text response."""
        ...

    @abstractmethod
    async def generate_structured(
        self,
        system_prompt: str,
        messages: list[dict[str, Any]],
        response_model: type[BaseModel],
        images: list[bytes] | None = None,
    ) -> BaseModel:
        """Generate a structured response matching a Pydantic model."""
        ...

    @abstractmethod
    def estimate_cost(self, input_tokens: int, output_tokens: int) -> float:
        """Estimate API cost in USD."""
        ...


class GeminiClient(LLMClient):
    """Google Gemini API client."""

    def __init__(self, config: BrainConfig):
        self._config = config
        self._client = None
        self._total_cost = 0.0

    def _get_client(self):
        if self._client is None:
            from google import genai

            if self._config.llm.project_id:
                # Use Vertex AI with Application Default Credentials
                self._client = genai.Client(
                    vertexai=True,
                    project=self._config.llm.project_id,
                    location=self._config.llm.location,
                )
            else:
                api_key = get_api_key(account="gemini-api-key")
                if not api_key:
                    raise RuntimeError(
                        "Gemini API key not found. Store it with:\n"
                        "  security add-generic-password -s computer-control-agent "
                        "-a gemini-api-key -w 'YOUR_KEY'"
                    )
                self._client = genai.Client(api_key=api_key)
        return self._client

    async def generate(
        self,
        system_prompt: str,
        messages: list[dict[str, Any]],
        images: list[bytes] | None = None,
    ) -> str:
        client = self._get_client()
        from google.genai import types

        contents = self._build_contents(messages, images)

        response = client.models.generate_content(
            model=self._config.llm.model,
            contents=contents,
            config=types.GenerateContentConfig(
                system_instruction=system_prompt,
                temperature=self._config.llm.temperature,
                max_output_tokens=self._config.llm.max_tokens,
            ),
        )
        return response.text or ""

    async def generate_structured(
        self,
        system_prompt: str,
        messages: list[dict[str, Any]],
        response_model: type[BaseModel],
        images: list[bytes] | None = None,
    ) -> BaseModel:
        client = self._get_client()
        from google.genai import types

        contents = self._build_contents(messages, images)

        try:
            response = client.models.generate_content(
                model=self._config.llm.model,
                contents=contents,
                config=types.GenerateContentConfig(
                    system_instruction=system_prompt,
                    temperature=self._config.llm.temperature,
                    max_output_tokens=self._config.llm.max_tokens,
                    response_mime_type="application/json",
                    response_schema=response_model,
                ),
            )
            return response_model.model_validate_json(response.text)
        except Exception:
            # Fallback: raw generation + manual JSON parsing
            logger.warning("Structured output failed, falling back to raw JSON parsing")
            raw = await self.generate(
                system_prompt + "\n\nRespond ONLY with valid JSON matching the schema.",
                messages,
                images,
            )
            return response_model.model_validate_json(raw)

    def estimate_cost(self, input_tokens: int, output_tokens: int) -> float:
        # Gemini 2.5 Pro approximate pricing
        return (input_tokens * 1.25 + output_tokens * 10.0) / 1_000_000

    def _build_contents(self, messages: list[dict], images: list[bytes] | None) -> list:
        from google.genai import types

        contents = []
        for msg in messages:
            parts = [types.Part.from_text(text=msg["content"])]
            contents.append(types.Content(role=msg.get("role", "user"), parts=parts))

        # Attach images to the last user message
        if images and contents:
            for img_bytes in images:
                contents[-1].parts.append(
                    types.Part.from_bytes(data=img_bytes, mime_type="image/png")
                )

        return contents


class ClaudeClient(LLMClient):
    """Anthropic Claude API client."""

    def __init__(self, config: BrainConfig):
        self._config = config
        self._client = None

    def _get_client(self):
        if self._client is None:
            import anthropic

            api_key = get_api_key(account="anthropic-api-key")
            if not api_key:
                raise RuntimeError("Anthropic API key not found in Keychain.")
            self._client = anthropic.Anthropic(api_key=api_key)
        return self._client

    async def generate(
        self,
        system_prompt: str,
        messages: list[dict[str, Any]],
        images: list[bytes] | None = None,
    ) -> str:
        client = self._get_client()
        api_messages = self._build_messages(messages, images)

        response = client.messages.create(
            model=self._config.llm.model,
            max_tokens=self._config.llm.max_tokens,
            system=system_prompt,
            messages=api_messages,
        )
        return response.content[0].text if response.content else ""

    async def generate_structured(
        self,
        system_prompt: str,
        messages: list[dict[str, Any]],
        response_model: type[BaseModel],
        images: list[bytes] | None = None,
    ) -> BaseModel:
        raw = await self.generate(
            system_prompt + "\n\nRespond ONLY with valid JSON.",
            messages,
            images,
        )
        # Extract JSON from response
        text = raw.strip()
        if text.startswith("```"):
            lines = text.split("\n")
            text = "\n".join(lines[1:-1])
        return response_model.model_validate_json(text)

    def estimate_cost(self, input_tokens: int, output_tokens: int) -> float:
        return (input_tokens * 3.0 + output_tokens * 15.0) / 1_000_000

    def _build_messages(self, messages: list[dict], images: list[bytes] | None) -> list[dict]:
        api_messages = []
        for msg in messages:
            content: list[dict] = [{"type": "text", "text": msg["content"]}]
            api_messages.append({"role": msg.get("role", "user"), "content": content})

        # Attach images to last user message
        if images and api_messages:
            for img_bytes in images:
                b64 = base64.b64encode(img_bytes).decode()
                api_messages[-1]["content"].insert(0, {
                    "type": "image",
                    "source": {"type": "base64", "media_type": "image/png", "data": b64},
                })

        return api_messages


class OpenAIClient(LLMClient):
    """OpenAI GPT-4o API client."""

    def __init__(self, config: BrainConfig):
        self._config = config
        self._client = None

    def _get_client(self):
        if self._client is None:
            from openai import OpenAI

            api_key = get_api_key(account="openai-api-key")
            if not api_key:
                raise RuntimeError("OpenAI API key not found in Keychain.")
            self._client = OpenAI(api_key=api_key)
        return self._client

    async def generate(
        self,
        system_prompt: str,
        messages: list[dict[str, Any]],
        images: list[bytes] | None = None,
    ) -> str:
        client = self._get_client()
        api_messages = [{"role": "system", "content": system_prompt}]
        api_messages.extend(self._build_messages(messages, images))

        response = client.chat.completions.create(
            model=self._config.llm.model,
            messages=api_messages,
            max_tokens=self._config.llm.max_tokens,
            temperature=self._config.llm.temperature,
        )
        return response.choices[0].message.content or ""

    async def generate_structured(
        self,
        system_prompt: str,
        messages: list[dict[str, Any]],
        response_model: type[BaseModel],
        images: list[bytes] | None = None,
    ) -> BaseModel:
        client = self._get_client()
        api_messages = [{"role": "system", "content": system_prompt}]
        api_messages.extend(self._build_messages(messages, images))

        response = client.chat.completions.create(
            model=self._config.llm.model,
            messages=api_messages,
            max_tokens=self._config.llm.max_tokens,
            temperature=self._config.llm.temperature,
            response_format={"type": "json_object"},
        )
        raw = response.choices[0].message.content or "{}"
        return response_model.model_validate_json(raw)

    def estimate_cost(self, input_tokens: int, output_tokens: int) -> float:
        return (input_tokens * 2.5 + output_tokens * 10.0) / 1_000_000

    def _build_messages(self, messages: list[dict], images: list[bytes] | None) -> list[dict]:
        api_messages = []
        for msg in messages:
            api_messages.append({"role": msg.get("role", "user"), "content": msg["content"]})

        # Attach images to last user message as data URIs
        if images and api_messages:
            content = [{"type": "text", "text": api_messages[-1]["content"]}]
            for img_bytes in images:
                b64 = base64.b64encode(img_bytes).decode()
                content.append({
                    "type": "image_url",
                    "image_url": {"url": f"data:image/png;base64,{b64}"},
                })
            api_messages[-1]["content"] = content

        return api_messages


def create_llm_client(config: BrainConfig) -> LLMClient:
    """Factory function to create the appropriate LLM client."""
    provider = config.llm.provider.lower()
    if provider == "gemini":
        return GeminiClient(config)
    elif provider in ("claude", "anthropic"):
        return ClaudeClient(config)
    elif provider in ("openai", "gpt"):
        return OpenAIClient(config)
    else:
        raise ValueError(f"Unknown LLM provider: {provider}")
