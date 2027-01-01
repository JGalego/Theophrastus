"""Language models behind a common interface. Every provider can run entirely offline."""

import re
from abc import ABC, abstractmethod
from collections.abc import Iterator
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


class UnfinishedError(ModelError):
    """The model was still writing when its answer reached the limit."""

    def __init__(self) -> None:
        super().__init__("The model did not finish its answer.")


class Model(ABC):
    def __init__(self, settings: Settings, client: httpx.AsyncClient) -> None:
        self.name = settings.model_name
        self._settings = settings
        self._client = client
        # Small models can repeat themselves without end. The prompt needs the rest.
        self._limit = settings.model_context // 4

    async def code(self, prompt: str) -> str:
        """Returns the first fenced block of the answer, or the whole answer if it has none."""
        answer = _REASONING.sub("", await self._chat([_user(prompt)], None))
        block = _FENCE.search(answer)
        return (block[1] if block else answer).strip()

    async def answer[T: BaseModel](self, prompt: str, form: type[T]) -> T:
        """Returns an answer that fits `form`, giving the model one chance to correct itself."""
        schema = form.model_json_schema()
        outline = "\n".join(_outline(schema, schema.get("$defs", {})))
        request = f"{prompt}\n\n# Answer\n\nReply with a JSON object.\n\n{outline}"
        messages = [_user(request)]
        problem = ""
        for _ in range(2):
            try:
                text = _REASONING.sub("", await self._chat(messages, schema)).strip()
                block = _FENCE.search(text)
                return form.model_validate_json(block[1] if block else text)
            except UnfinishedError as error:
                problem = str(error)
                # Chat templates expect the turns to alternate, so the request is asked anew.
                messages = [_user(f"{request}\n\nAnswer in few words.")]
                continue
            except ValidationError as error:
                problem = str(error)
            messages += [
                {"role": "assistant", "content": text},
                _user(f"The answer does not fit the requested form. {problem}\nAnswer again."),
            ]
        raise ModelError(f"{self.name} did not answer in the requested form. {problem}")

    async def problem(self) -> str:
        """Explains why the model cannot be used, or returns an empty string."""
        try:
            names = await self._available()
        except (httpx.HTTPError, LookupError, ValueError) as error:
            detail = str(error) or type(error).__name__
            return f"The model server at {self._settings.model_url} is unreachable. {detail}"
        if self.name in names or f"{self.name}:latest" in names:
            return ""
        return f"The model server does not offer {self.name}."

    async def _get(self, path: str, headers: dict[str, str]) -> Json:
        address = self._settings.model_url.rstrip("/") + path
        reply = await self._client.get(address, headers=headers, timeout=5)
        result: Json = reply.raise_for_status().json()
        return result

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
        try:
            result: Json = reply.json()
        except ValueError as error:
            raise ModelError(f"The model server at {address} did not answer in JSON.") from error
        return result

    @abstractmethod
    async def _available(self) -> set[str]: ...

    @abstractmethod
    async def _chat(self, messages: list[Message], schema: Json | None) -> str: ...


class Ollama(Model):
    async def _available(self) -> set[str]:
        return {entry["name"] for entry in (await self._get("/api/tags", {}))["models"]}

    async def _chat(self, messages: list[Message], schema: Json | None) -> str:
        body: Json = {
            "model": self.name,
            "messages": messages,
            "stream": False,
            "options": {
                "num_ctx": self._settings.model_context,
                "num_predict": self._limit,
                "temperature": 0,
            },
        }
        if schema is not None:
            body["format"] = schema
        if self._settings.model_thinking is not None:
            body["think"] = self._settings.model_thinking
        reply = await self._post("/api/chat", body, {})
        if reply.get("done_reason") == "length":
            raise UnfinishedError
        return str(reply["message"]["content"])


class OpenAICompatible(Model):
    """Any server with a chat completions endpoint, such as vLLM, llama.cpp or LM Studio."""

    async def _available(self) -> set[str]:
        return {entry["id"] for entry in (await self._get("/models", self._headers))["data"]}

    @property
    def _headers(self) -> dict[str, str]:
        key = self._settings.model_api_key.get_secret_value()
        return {"Authorization": f"Bearer {key}"} if key else {}

    async def _chat(self, messages: list[Message], schema: Json | None) -> str:
        body: Json = {
            "model": self.name,
            "messages": messages,
            "max_tokens": self._limit,
            "temperature": 0,
        }
        if schema is not None:
            body["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": "answer", "schema": schema},
            }
        choice = (await self._post("/chat/completions", body, self._headers))["choices"][0]
        if choice.get("finish_reason") == "length":
            raise UnfinishedError
        return str(choice["message"]["content"] or "")


def create_model(settings: Settings, client: httpx.AsyncClient) -> Model:
    provider = Ollama if settings.model_provider == "ollama" else OpenAICompatible
    return provider(settings, client)


def _outline(form: Json, definitions: Json, indent: str = "") -> Iterator[str]:
    """Describes the fields of a form, because most servers use a schema only as a grammar."""
    for name, field in form["properties"].items():
        content = field.get("items", field)
        nested = definitions.get(content.get("$ref", "").rpartition("/")[2], content)
        parts = [field.get("description", ""), "List" if field.get("type") == "array" else ""]
        if "enum" in nested:
            parts.append(f"One of: {', '.join(nested['enum'])}")
        yield f"{indent}- `{name}`: {'. '.join(filter(None, parts)) or nested['type']}"
        if "properties" in nested:
            yield from _outline(nested, definitions, f"{indent}  ")


def _user(content: str) -> Message:
    return {"role": "user", "content": content}
