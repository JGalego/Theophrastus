"""Language models behind a common interface. Every provider can run entirely offline."""

import asyncio
import json
import re
import time
from abc import ABC, abstractmethod
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from itertools import count
from typing import Any

import httpx
from pydantic import BaseModel, ValidationError

from theophrastus.settings import Settings

_FENCE = re.compile(r"^```[^\n]*\n(.*?)^```", re.DOTALL | re.MULTILINE)
_REASONING = re.compile(r"<think>(.*?)</think>", re.DOTALL)
# For what is shown of an answer, which can stop in the middle of the reasoning.
_THOUGHT = re.compile(r"<think>(.*?)(?:</think>|\Z)", re.DOTALL)
_KEYS = count(1)
_REPORT_EVERY = 0.3

type Json = dict[str, Any]
type Message = dict[str, str]


@dataclass(frozen=True)
class Call:
    """One exchange with a model, kept so that a person can read all of it."""

    prompt: str
    thinking: str
    reply: str
    seconds: float
    tokens: int = 0
    limit: int = 0
    done: bool = True
    """Unset while the model is still writing, and more of this call is to come."""
    key: int = 0
    """Tells apart the calls that are reported more than once."""


type Recorder = Callable[[Call], None]
_RECORDER: ContextVar[Recorder | None] = ContextVar("recorder", default=None)


@contextmanager
def recording(recorder: Recorder) -> Iterator[None]:
    """Hands every call made inside to `recorder`, while it is written and when it ends."""
    token = _RECORDER.set(recorder)
    try:
        yield
    finally:
        _RECORDER.reset(token)


class ModelError(Exception):
    """The model is unreachable or did not answer in the requested form."""


class UnfinishedError(ModelError):
    """The model was still writing when its answer reached the limit."""

    def __init__(self) -> None:
        super().__init__("The model did not finish its answer.")


class Heard:
    """What a model has said during one call, as far as it has arrived."""

    def __init__(self, report: Callable[[], None]) -> None:
        self.tokens = 0
        self._thought: list[str] = []
        self._said: list[str] = []
        self._report = report
        self._reported = 0.0

    def add(self, thought: object, said: object) -> None:
        if not thought and not said:
            return
        self._thought.append(str(thought or ""))
        self._said.append(str(said or ""))
        # Servers send one token at a time.
        self.tokens += 1
        if time.monotonic() - self._reported >= _REPORT_EVERY:
            self._reported = time.monotonic()
            self._report()

    @property
    def text(self) -> str:
        return _with_reasoning("".join(self._thought), "".join(self._said))


class Model(ABC):
    def __init__(self, settings: Settings, client: httpx.AsyncClient) -> None:
        self.name = settings.model_name
        self.provider = settings.model_provider
        self.context = settings.model_context
        self.unready = ""
        """Why it cannot be used at all, if that is already known."""
        self._settings = settings
        self._client = client
        # Small models can repeat themselves without end. The prompt needs the rest.
        self._limit = settings.model_context // 4

    async def code(self, prompt: str) -> str:
        """Returns the first fenced block of the answer, or the whole answer if it has none."""
        answer = await self._say([_user(prompt)], None)
        block = _FENCE.search(answer)
        return (block[1] if block else answer).strip()

    async def reply(self, prompt: str) -> str:
        """Returns an answer in prose."""
        return (await self._say([_user(prompt)], None)).strip()

    async def _say(self, messages: list[Message], schema: Json | None) -> str:
        """Asks the model, records the call and returns the answer without the reasoning."""
        recorder = _RECORDER.get()
        prompt = "\n\n".join(message["content"] for message in messages)
        key, started, failure = next(_KEYS), time.monotonic(), ""

        def report(done: bool = False) -> None:
            if not recorder:
                return
            raw = heard.text
            thinking = "\n".join(part.strip() for part in _THOUGHT.findall(raw))
            reply = "\n\n".join(filter(None, [_THOUGHT.sub("", raw).strip(), failure]))
            seconds = time.monotonic() - started
            call = Call(prompt, thinking, reply, seconds, heard.tokens, self._limit, done, key)
            recorder(call)

        heard = Heard(report)
        # The prompt can be read while the model is still reading it.
        report()
        try:
            if self.unready:
                raise ModelError(self.unready)
            await self._chat(messages, schema, heard)
        except asyncio.CancelledError:
            failure = "Stopped before the model finished."
            raise
        except ModelError as error:
            failure = str(error)
            raise
        finally:
            report(done=True)
        return _REASONING.sub("", heard.text)

    async def answer[T: BaseModel](self, prompt: str, form: type[T]) -> T:
        """Returns an answer that fits `form`, giving the model one chance to correct itself."""
        schema = form.model_json_schema()
        outline = "\n".join(_outline(schema, schema.get("$defs", {})))
        request = f"{prompt}\n\n# Answer\n\nReply with a JSON object.\n\n{outline}"
        messages = [_user(request)]
        problem = ""
        for _ in range(2):
            try:
                text = (await self._say(messages, schema)).strip()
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
        if self.unready:
            return self.unready
        try:
            names = await self._available()
        except (httpx.HTTPError, LookupError, ValueError) as error:
            refused = isinstance(error, httpx.HTTPStatusError) and error.response.status_code
            if refused in {401, 403}:
                return f"The model server at {self._settings.model_url} rejected the API key."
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

    async def _stream(
        self, path: str, body: Json, headers: dict[str, str], take: Callable[[Json], None]
    ) -> None:
        """Passes on the parts of an answer as they arrive, or all of it if the server waits."""
        address = self._settings.model_url.rstrip("/") + path
        limit = self._settings.model_timeout
        request = self._client.stream("POST", address, json=body, headers=headers, timeout=limit)
        try:
            async with asyncio.timeout(limit), request as reply:
                if reply.is_error:
                    detail = (await reply.aread()).decode(errors="replace")[:500]
                    raise ModelError(f"The model server answered {reply.status_code}. {detail}")
                if reply.headers.get("content-type", "").startswith("application/json"):
                    take(_part(await reply.aread(), address))
                    return
                async for line in reply.aiter_lines():
                    # Lines of server-sent events, or of JSON as they are.
                    data = line.removeprefix("data:").strip()
                    if data and data != "[DONE]" and not data.startswith((":", "event:")):
                        take(_part(data, address))
        except TimeoutError as error:
            raise ModelError(f"The model did not answer within {limit} seconds.") from error
        except httpx.HTTPError as error:
            detail = str(error) or type(error).__name__
            raise ModelError(f"The model server at {address} is unreachable. {detail}") from error

    @abstractmethod
    async def _available(self) -> set[str]: ...

    @abstractmethod
    async def _chat(self, messages: list[Message], schema: Json | None, heard: Heard) -> None:
        """Passes the answer to `heard` as it is written."""


class Ollama(Model):
    async def _available(self) -> set[str]:
        return {entry["name"] for entry in (await self._get("/api/tags", {}))["models"]}

    async def _chat(self, messages: list[Message], schema: Json | None, heard: Heard) -> None:
        body: Json = {
            "model": self.name,
            "messages": messages,
            "stream": True,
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

        def take(part: Json) -> None:
            message = part.get("message") or {}
            heard.add(message.get("thinking"), message.get("content"))
            heard.tokens = part.get("eval_count", heard.tokens)
            if part.get("done_reason") == "length":
                raise UnfinishedError

        await self._stream("/api/chat", body, {}, take)


class OpenAICompatible(Model):
    """Any server with a chat completions endpoint, such as vLLM, llama.cpp or LM Studio."""

    async def _available(self) -> set[str]:
        return {entry["id"] for entry in (await self._get("/models", self._headers))["data"]}

    @property
    def _headers(self) -> dict[str, str]:
        key = self._settings.model_api_key.get_secret_value()
        return {"Authorization": f"Bearer {key}"} if key else {}

    async def _chat(self, messages: list[Message], schema: Json | None, heard: Heard) -> None:
        body: Json = {
            "model": self.name,
            "messages": messages,
            "stream": True,
            "max_tokens": self._limit,
            "temperature": 0,
        }
        if schema is not None:
            body["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": "answer", "schema": schema},
            }

        def take(part: Json) -> None:
            for choice in part.get("choices", [])[:1]:
                message = choice.get("delta") or choice.get("message") or {}
                reasoning = message.get("reasoning_content") or message.get("reasoning")
                heard.add(reasoning, message.get("content"))
                if choice.get("finish_reason") == "length":
                    raise UnfinishedError

        await self._stream("/chat/completions", body, self._headers, take)


def _part(data: str | bytes, address: str) -> Json:
    try:
        part: Json = json.loads(data)
    except ValueError as error:
        raise ModelError(f"The model server at {address} did not answer in JSON.") from error
    if error_message := part.get("error"):
        raise ModelError(f"The model server reported an error. {error_message}")
    return part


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


def _with_reasoning(reasoning: object, content: str) -> str:
    """Puts reasoning that a server returns separately where some models write it themselves."""
    return f"<think>{reasoning}</think>{content}" if reasoning else content


def _user(content: str) -> Message:
    return {"role": "user", "content": content}
