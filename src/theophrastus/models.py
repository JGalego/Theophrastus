"""Language models behind one small interface. Both providers can run entirely offline."""

import re
from abc import ABC, abstractmethod
from typing import Any

import httpx
from pydantic import BaseModel, ValidationError

from theophrastus.settings import Settings

_FENCE = re.compile(r"^```[^\n]*\n(.*?)^```", re.DOTALL | re.MULTILINE)
_REASONING = re.compile(r"<think>.*?</think>", re.DOTALL)

type Json = dict[str, Any]
type Message = dict[str, str]


class ModelError(Exception):
    """The model is unreachable or did not answer in the requested form."""


class Model(ABC):
    def __init__(self, settings: Settings, client: httpx.AsyncClient) -> None:
        self.name = settings.model_name
        self._settings = settings
        self._client = client

    async def code(self, prompt: str) -> str:
        """Returns the first fenced block of the answer, or the whole answer if it has none."""
        answer = _REASONING.sub("", await self._chat([_user(prompt)], None))
        block = _FENCE.search(answer)
        return (block[1] if block else answer).strip()

    async def answer[T: BaseModel](self, prompt: str, form: type[T]) -> T:
        """Returns an answer that fits `form`, giving the model one chance to correct itself."""
        schema = form.model_json_schema()
        messages = [_user(prompt)]
        problem = ""
        for _ in range(2):
            text = _REASONING.sub("", await self._chat(messages, schema)).strip()
            try:
                return form.model_validate_json(text)
            except ValidationError as error:
                problem = str(error)
            messages += [
                {"role": "assistant", "content": text},
                _user(f"The answer does not fit the requested form. {problem}\nAnswer again."),
            ]
        raise ModelError(f"{self.name} did not answer in the requested form. {problem}")

    async def _post(self, path: str, body: Json, headers: dict[str, str]) -> Json:
        address = self._settings.model_url.rstrip("/") + path
        try:
            reply = await self._client.post(
                address, json=body, headers=headers, timeout=self._settings.model_timeout
            )
        except httpx.HTTPError as error:
            detail = str(error) or type(error).__name__
            raise ModelError(f"The model server at {address} is unreachable. {detail}") from error
        if reply.is_error:
            raise ModelError(f"The model server answered {reply.status_code}. {reply.text[:500]}")
        result: Json = reply.json()
        return result

    @abstractmethod
    async def _chat(self, messages: list[Message], schema: Json | None) -> str: ...


class Ollama(Model):
    async def _chat(self, messages: list[Message], schema: Json | None) -> str:
        body: Json = {
            "model": self.name,
            "messages": messages,
            "stream": False,
            "options": {"num_ctx": self._settings.model_context, "temperature": 0},
        }
        if schema is not None:
            body["format"] = schema
        if self._settings.model_thinking is not None:
            body["think"] = self._settings.model_thinking
        reply = await self._post("/api/chat", body, {})
        return str(reply["message"]["content"])


class OpenAICompatible(Model):
    """Any server with a chat completions endpoint, such as vLLM, llama.cpp or LM Studio."""

    async def _chat(self, messages: list[Message], schema: Json | None) -> str:
        body: Json = {"model": self.name, "messages": messages, "temperature": 0}
        if schema is not None:
            body["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": "answer", "schema": schema},
            }
        key = self._settings.model_api_key.get_secret_value()
        headers = {"Authorization": f"Bearer {key}"} if key else {}
        reply = await self._post("/chat/completions", body, headers)
        return str(reply["choices"][0]["message"]["content"] or "")


def create_model(settings: Settings, client: httpx.AsyncClient) -> Model:
    provider = Ollama if settings.model_provider == "ollama" else OpenAICompatible
    return provider(settings, client)


def _user(content: str) -> Message:
    return {"role": "user", "content": content}
