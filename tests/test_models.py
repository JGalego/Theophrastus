import json
from collections.abc import Callable
from typing import Any

import httpx
import pytest
from pydantic import BaseModel

from theophrastus.agent.answers import Plan
from theophrastus.models import Call, ModelError, UnfinishedError, create_model, recording
from theophrastus.settings import Settings

pytestmark = pytest.mark.anyio

OLLAMA = Settings(model_provider="ollama", model_name="small", model_url="http://models")
OPENAI = Settings.model_validate(
    {
        "model_provider": "openai",
        "model_name": "small",
        "model_url": "http://models/v1/",
        "model_api_key": "secret",
    }
)


class Size(BaseModel):
    metres: int


def client(reply: Callable[[httpx.Request], httpx.Response]) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(reply))


def ollama(content: str) -> httpx.Response:
    return httpx.Response(200, json={"message": {"content": content}})


async def test_ollama_receives_the_context_size_and_the_answer_schema() -> None:
    seen: list[dict[str, Any]] = []

    def reply(request: httpx.Request) -> httpx.Response:
        assert request.url == "http://models/api/chat"
        seen.append(json.loads(request.content))
        return ollama('{"metres": 3}')

    answer = await create_model(OLLAMA, client(reply)).answer("How long?", Size)
    assert answer == Size(metres=3)
    assert seen[0]["options"]["num_ctx"] == OLLAMA.model_context
    assert seen[0]["format"] == Size.model_json_schema()


async def test_the_prompt_describes_the_fields_of_the_answer() -> None:
    def reply(request: httpx.Request) -> httpx.Response:
        prompt = json.loads(request.content)["messages"][0]["content"]
        assert "- `understanding`: Two or three sentences on what the code does" in prompt
        assert "  - `title`: At most eight words" in prompt
        assert "One of: correctness" in prompt
        plan = {"understanding": "Adds.", "properties": [], "questions": [], "exclusions": []}
        return ollama(json.dumps(plan))

    assert (await create_model(OLLAMA, client(reply)).answer("Plan", Plan)).understanding == "Adds."


async def test_openai_compatible_servers_receive_the_key() -> None:
    def reply(request: httpx.Request) -> httpx.Response:
        assert request.url == "http://models/v1/chat/completions"
        assert request.headers["authorization"] == "Bearer secret"
        content = "<think>Hm.</think>\n```c\nint x;\n```"
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})

    assert await create_model(OPENAI, client(reply)).code("Write") == "int x;"


async def test_a_malformed_answer_is_returned_to_the_model_once() -> None:
    answers = ["three metres", '{"metres": 3}']

    def reply(request: httpx.Request) -> httpx.Response:
        if len(answers) == 1:
            assert "does not fit" in json.loads(request.content)["messages"][-1]["content"]
        return ollama(answers.pop(0))

    assert (await create_model(OLLAMA, client(reply)).answer("How long?", Size)).metres == 3


async def test_an_endless_answer_is_cut_off() -> None:
    endless = {"message": {"content": "and so on"}, "done_reason": "length"}
    answers = [endless, {"message": {"content": '{"metres": 3}'}}, endless]

    def reply(request: httpx.Request) -> httpx.Response:
        limit = json.loads(request.content)["options"]["num_predict"]
        assert 0 < limit < OLLAMA.model_context
        return httpx.Response(200, json=answers.pop(0))

    model = create_model(OLLAMA, client(reply))
    assert (await model.answer("How long?", Size)).metres == 3
    with pytest.raises(UnfinishedError):
        await model.code("Write")


async def test_a_second_malformed_answer_is_an_error() -> None:
    with pytest.raises(ModelError, match="requested form"):
        await create_model(OLLAMA, client(lambda _: ollama("no"))).answer("How long?", Size)


async def test_explains_what_is_wrong_with_the_model_server() -> None:
    def offline(_: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    def other(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"models": [{"name": "large:latest"}]})

    assert "unreachable" in await create_model(OLLAMA, client(offline)).problem()
    assert "does not offer small" in await create_model(OLLAMA, client(other)).problem()
    with pytest.raises(ModelError, match="unreachable"):
        await create_model(OLLAMA, client(offline)).code("Write")


async def test_records_the_thinking_and_the_reply_of_every_call() -> None:
    def reply(_: httpx.Request) -> httpx.Response:
        message = {"content": "Blue.", "thinking": "Which colour is the sky?"}
        return httpx.Response(200, json={"message": message})

    calls: list[Call] = []
    with recording(calls.append):
        assert await create_model(OLLAMA, client(reply)).reply("Colour?") == "Blue."
    call = calls[-1]
    assert [earlier.done for earlier in calls] == [False, False, True]
    assert (call.prompt, call.thinking, call.reply) == (
        "Colour?",
        "Which colour is the sky?",
        "Blue.",
    )


async def test_records_what_an_unfinished_answer_had_written() -> None:
    def reply(_: httpx.Request) -> httpx.Response:
        body = {"message": {"content": "<think>Hmm</think>The sky"}, "done_reason": "length"}
        return httpx.Response(200, json=body)

    calls: list[Call] = []
    with recording(calls.append), pytest.raises(UnfinishedError):
        await create_model(OLLAMA, client(reply)).reply("Colour?")
    assert calls[-1].thinking == "Hmm"
    assert calls[-1].reply == "The sky\n\nThe model did not finish its answer."


def streamed(lines: list[str], content_type: str) -> httpx.Response:
    body = "".join(f"{line}\n" for line in lines).encode()
    return httpx.Response(200, content=body, headers={"content-type": content_type})


async def test_reads_an_answer_that_ollama_streams() -> None:
    parts = [
        {"message": {"content": "", "thinking": "The "}},
        {"message": {"content": "", "thinking": "sky."}},
        {"message": {"content": "Blue."}, "done": True, "done_reason": "stop", "eval_count": 9},
    ]

    def reply(request: httpx.Request) -> httpx.Response:
        assert json.loads(request.content)["stream"] is True
        return streamed([json.dumps(part) for part in parts], "application/x-ndjson")

    calls: list[Call] = []
    with recording(calls.append):
        assert await create_model(OLLAMA, client(reply)).reply("Colour?") == "Blue."
    assert (calls[-1].thinking, calls[-1].reply, calls[-1].tokens) == ("The sky.", "Blue.", 9)
    assert calls[-1].limit == OLLAMA.model_context // 4
    # What had arrived by then was already reported while the model was writing.
    assert (calls[1].thinking, calls[1].done) == ("The", False)


async def test_reads_server_sent_events_of_an_openai_compatible_server() -> None:
    deltas = [{"reasoning_content": "Hm."}, {"content": "Blue"}, {"content": "."}]

    def reply(_: httpx.Request) -> httpx.Response:
        events = [f"data: {json.dumps({'choices': [{'delta': delta}]})}" for delta in deltas]
        return streamed([": ping", *events, "data: [DONE]"], "text/event-stream")

    calls: list[Call] = []
    with recording(calls.append):
        assert await create_model(OPENAI, client(reply)).reply("Colour?") == "Blue."
    assert (calls[-1].thinking, calls[-1].reply, calls[-1].tokens) == ("Hm.", "Blue.", 3)


async def test_an_error_in_the_middle_of_a_stream_is_reported() -> None:
    def reply(_: httpx.Request) -> httpx.Response:
        lines = ['{"message": {"content": "Bl"}}', '{"error": "out of memory"}']
        return streamed(lines, "application/x-ndjson")

    calls: list[Call] = []
    with recording(calls.append), pytest.raises(ModelError, match="out of memory"):
        await create_model(OLLAMA, client(reply)).reply("Colour?")
    assert calls[-1].reply.startswith("Bl")
