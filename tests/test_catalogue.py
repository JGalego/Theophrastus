from pathlib import Path

import httpx
import pytest

from theophrastus.catalogue import create_models, read_choices
from theophrastus.settings import Settings

pytestmark = pytest.mark.anyio

FILE = """
default = "cloud"

[local]
model = "small"

[cloud]
provider = "openai"
url = "https://models.example/v1"
model = "large"
api_key_env = "EXAMPLE_KEY"
"""


@pytest.fixture(autouse=True)
def _clean(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("MODEL_PROVIDER", "MODEL_URL", "MODEL_NAME", "MODEL_API_KEY"):
        monkeypatch.delenv(f"THEOPHRASTUS_{name}", raising=False)
    monkeypatch.delenv("EXAMPLE_KEY", raising=False)


def written(data: Path, text: str) -> Settings:
    (data / "models.toml").write_text(text)
    return Settings(data_dir=data)


def test_without_a_file_there_is_the_one_model_of_the_settings(tmp_path: Path) -> None:
    assert list(read_choices(Settings(data_dir=tmp_path))) == ["qwen3.6:27b"]


def test_reads_the_models_of_the_file_with_the_default_first(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("EXAMPLE_KEY", "secret")
    entries = read_choices(written(tmp_path, FILE))
    assert list(entries) == ["cloud", "local"]
    assert entries["cloud"].settings.model_api_key.get_secret_value() == "secret"
    assert entries["local"].settings.model_url == "http://localhost:11434"
    assert entries["local"].settings.model_api_key.get_secret_value() == ""


def test_a_model_set_by_the_environment_is_the_default(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("THEOPHRASTUS_MODEL_NAME", "mine")
    monkeypatch.setenv("THEOPHRASTUS_MODEL_API_KEY", "for-mine")
    entries = read_choices(written(tmp_path, FILE))
    assert list(entries) == ["mine", "local", "cloud"]
    # Its key goes to no other server.
    assert entries["local"].settings.model_api_key.get_secret_value() == ""


async def test_says_which_variable_is_missing_and_asks_nothing(tmp_path: Path) -> None:
    def refuse(_: httpx.Request) -> httpx.Response:
        raise AssertionError("The server was asked.")

    async with httpx.AsyncClient(transport=httpx.MockTransport(refuse)) as client:
        cloud = create_models(read_choices(written(tmp_path, FILE)), client)["cloud"]
        assert await cloud.problem() == "Set EXAMPLE_KEY and restart the server."


@pytest.mark.parametrize(
    ("text", "complaint"),
    [
        ('[a]\nprovider = "openai"\nmodel = "m"', "needs a url"),
        ('[a]\nmodel = "m"\napi-key = "sk-very-secret"', "api-key"),
        ('default = "b"\n[a]\nmodel = "m"', "no model named b"),
        ("[a", "models.toml"),
    ],
)
def test_explains_a_mistake_without_printing_secrets(
    tmp_path: Path, text: str, complaint: str
) -> None:
    with pytest.raises(ValueError, match=complaint) as caught:
        read_choices(written(tmp_path, text))
    assert "sk-very-secret" not in str(caught.value)
