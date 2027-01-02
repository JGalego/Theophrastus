# Configuration

Theophrastus reads its settings from environment variables. All of them are optional.

## Model

| Variable | Default | Meaning |
| --- | --- | --- |
| `THEOPHRASTUS_MODEL_PROVIDER` | `ollama` | `ollama`, or `openai` for any server with an OpenAI-compatible endpoint |
| `THEOPHRASTUS_MODEL_URL` | `http://localhost:11434` | Address of the model server |
| `THEOPHRASTUS_MODEL_NAME` | `qwen3.6:27b` | Name of the model |
| `THEOPHRASTUS_MODEL_API_KEY` | | Key, if the server wants one |
| `THEOPHRASTUS_MODEL_CONTEXT` | `32768` | Context size in tokens |
| `THEOPHRASTUS_MODEL_THINKING` | | `true` or `false` turns the reasoning of an Ollama model on or off |
| `THEOPHRASTUS_MODEL_TIMEOUT` | `1800` | Seconds to wait for an answer |

vLLM, llama.cpp and LM Studio offer an OpenAI-compatible endpoint. For example:

```shell
export THEOPHRASTUS_MODEL_PROVIDER=openai
export THEOPHRASTUS_MODEL_URL=http://localhost:8000/v1
export THEOPHRASTUS_MODEL_NAME=my-model
theophrastus serve
```

If you point it at a hosted service, your code goes there.

### Several models

You can offer more than one model and choose between them on screen. List them in a file called `models.toml` in the data directory. That is `~/.local/share/theophrastus` unless you moved it. The `Setup` page shows the full path.

Each table is one choice. Its name is what you pick in the interface.

```toml
default = "local"

[local]
model = "qwen3.5:4b"

[openai]
provider = "openai"
url = "https://api.openai.com/v1"
model = "gpt-4.1-mini"
api_key_env = "OPENAI_API_KEY"
```

These are the keys a table can have.

| Key | Default | Meaning |
| --- | --- | --- |
| `model` | | Name of the model |
| `provider` | `ollama` | `ollama` or `openai` |
| `url` | `http://localhost:11434` | Address of the server. An `openai` table must have one |
| `api_key_env` | | Environment variable that holds the key |
| `api_key` | | The key itself, if you would rather keep it in the file |
| `context` | as above | Context size in tokens |
| `thinking` | as above | Reasoning of an Ollama model on or off |

Restart the server after changing the file. A model that you set with `THEOPHRASTUS_MODEL_*` variables joins the list as the default.

A run remembers its model. A follow-up keeps it unless you pick another one. The command line takes the name with `--model`.

## Investigations

| Variable | Default | Meaning |
| --- | --- | --- |
| `THEOPHRASTUS_PROPERTIES` | `8` | Properties a run plans at most. With `1`, your objective is the property |
| `THEOPHRASTUS_ATTEMPTS` | `5` | Specifications it tries for each property |
| `THEOPHRASTUS_CONCURRENT_RUNS` | `1` | Runs at the same time |

## Engines

| Variable | Default | Meaning |
| --- | --- | --- |
| `THEOPHRASTUS_ENGINE_TIMEOUT` | `300` | Seconds one engine call may take. An attempt can make several |
| `THEOPHRASTUS_SANDBOX_MEMORY` | `4g` | Memory of a container |
| `THEOPHRASTUS_SANDBOX_CPUS` | `2` | Processors of a container |
| `THEOPHRASTUS_SANDBOX_CONCURRENCY` | `2` | Containers at the same time |
| `THEOPHRASTUS_SANDBOX_RUNTIME` | | Another container runtime, for example `runsc` for gVisor |

## Server

| Variable | Default | Meaning |
| --- | --- | --- |
| `THEOPHRASTUS_HOST` | `127.0.0.1` | Address to listen on |
| `THEOPHRASTUS_PORT` | `8080` | Port to listen on |
| `THEOPHRASTUS_ALLOWED_HOSTS` | `["localhost", "127.0.0.1", "[::1]"]` | Host names the server answers to, as a JSON list that replaces the default |
| `THEOPHRASTUS_DATA_DIR` | `~/.local/share/theophrastus` | Where projects and evidence are kept |

## Security

**Untrusted code.** Engines run in disposable containers without network access, privileges or a view of your files. Submitted code is only compiled and executed there. With Docker Compose, the server itself controls Docker through its socket, so protect it like an administrator account.

**Access.** The server has no login. Anyone who can reach it can read its projects and start runs. Keep it on localhost, or put it behind a proxy that authenticates and list the proxy's host name in the allowed hosts next to the defaults.

**Your data.** There is no telemetry. Code goes to the model server you configured and nowhere else. GitHub is contacted only when you submit a repository from there.

**Submissions.** Files that look like credentials are left out. Theophrastus recognises them by name, so do not rely on it for secrets in ordinary files.
