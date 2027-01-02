"""The models a person can choose from.

There is always the one that the environment variables describe. A file in the data directory can
name more. Whoever runs the server writes it. A browser only ever sends the name of an entry, so it
cannot point the server at an address of its own or learn a key.
"""

import os
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field, SecretStr, model_validator

from theophrastus.models import Model, create_model
from theophrastus.settings import Settings

FILE = "models.toml"
_OLLAMA = "http://localhost:11434"
# Setting any of these asks for that model, whatever the file says.
_FROM_ENVIRONMENT = {"model_provider", "model_url", "model_name"}


class Listed(BaseModel):
    """A table of the file."""

    # A misspelled key must not be printed with its value, which can be a secret.
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    provider: Literal["ollama", "openai"] = "ollama"
    url: str = ""
    model: str
    api_key: SecretStr = SecretStr("")
    api_key_env: str = ""
    context: int | None = Field(default=None, ge=4096)
    thinking: bool | None = None

    @model_validator(mode="after")
    def _says_where_the_code_goes(self) -> "Listed":
        if self.provider == "openai" and not self.url:
            raise ValueError("An openai model needs a url.")
        return self


@dataclass(frozen=True)
class Entry:
    """How to reach one model."""

    settings: Settings
    unready: str = ""
    """Why it cannot be used before it is even asked."""


def path_of(settings: Settings) -> Path:
    return settings.data_dir / FILE


def read_choices(settings: Settings) -> dict[str, Entry]:
    """Returns the models by name, starting with the one used when none is chosen."""
    own = {settings.model_name: Entry(settings)}
    path = path_of(settings)
    if not path.is_file():
        return own
    try:
        document = tomllib.loads(path.read_text(encoding="utf-8"))
        default = document.pop("default", "")
        entries = {
            name: _entry(settings, Listed.model_validate(table)) for name, table in document.items()
        }
        if default and default not in entries:
            raise ValueError(f"There is no model named {default}.")
    except ValueError as error:
        raise ValueError(f"{path}: {error}") from error
    if _FROM_ENVIRONMENT & settings.model_fields_set:
        entries |= own
        default = settings.model_name
    if not entries:
        return own
    first = default or next(iter(entries))
    return {first: entries[first], **entries}


def create_models(entries: dict[str, Entry], client: httpx.AsyncClient) -> dict[str, Model]:
    models = {}
    for name, entry in entries.items():
        models[name] = create_model(entry.settings, client)
        models[name].unready = entry.unready
    return models


def _entry(settings: Settings, listed: Listed) -> Entry:
    key, unready = listed.api_key, ""
    if listed.api_key_env:
        key = SecretStr(os.environ.get(listed.api_key_env, ""))
        if not key.get_secret_value():
            unready = f"Set {listed.api_key_env} and restart the server."
    changes = {
        "model_provider": listed.provider,
        "model_url": listed.url or _OLLAMA,
        "model_name": listed.model,
        # Never the key of another server.
        "model_api_key": key,
        "model_context": listed.context or settings.model_context,
        "model_thinking": settings.model_thinking if listed.thinking is None else listed.thinking,
    }
    return Entry(settings.model_copy(update=changes), unready)
