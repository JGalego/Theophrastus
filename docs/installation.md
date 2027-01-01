# Installation

You need [Docker](https://docs.docker.com/get-docker/), which runs the engines. Investigations in plain English also need a model server such as [Ollama](https://ollama.com).

## Install the program

On Linux and macOS:

```shell
curl -fsSL https://theophrastus.fun/install.sh | sh
```

On Windows, in PowerShell:

```powershell
irm https://theophrastus.fun/install.ps1 | iex
```

The script needs no administrator rights. It installs [uv](https://docs.astral.sh/uv/) if it is missing, then Theophrastus, and then builds CBMC if Docker is running. Run it again to update. You can read it first: [install.sh](https://github.com/JGalego/Theophrastus/blob/main/web/site/public/install.sh), [install.ps1](https://github.com/JGalego/Theophrastus/blob/main/web/site/public/install.ps1).

If you already use uv, this is enough:

```shell
uv tool install theophrastus --index https://theophrastus.fun/simple/
```

## Build the engines

Each engine runs in a container image that you build once. Build only what you need:

```shell
theophrastus engines build cbmc kani
```

| Name | Engine |
| --- | --- |
| `cbmc` | CBMC for C |
| `esbmc` | ESBMC for C++ and for threads |
| `kani` | Kani for Rust |
| `verus` | Verus for Rust |
| `sby` | SymbiYosys for Verilog |
| `lean` | Lean with Mathlib |

The engines are built for x86-64. On other processors, such as Apple silicon, Docker has to emulate it, which is slower. Docker Desktop can do that as it is. On Linux, install the emulator first:

```shell
docker run --privileged --rm tonistiigi/binfmt --install amd64
```

Without a name, the command builds all of them. Together they take about 20 GB of disk, most of it for Lean with Mathlib. `theophrastus engines list` shows which are ready.

## Choose a model

Theophrastus uses Ollama and `qwen3.6:27b` unless you say otherwise:

```shell
ollama pull qwen3.6:27b
```

Any other model works if its context is large enough for your code. Larger models write better specifications. A weak model costs you time and may check something other than what you meant. It never issues a verdict, and the report shows the specification and everything the verdict depends on. [Configuration](configuration.md) shows how to use another model or an OpenAI-compatible server.

## Start the server

With an engine built and a model ready you can start Theophrastus:

```shell
theophrastus serve
```

It listens on `http://127.0.0.1:8080`. The server keeps your projects and runs the investigations, so leave it running. Open the address in a browser. Setup tells you whether the model and the engines are ready.

## Your first run

Keep the server running and ask a question from another terminal:

```shell
theophrastus verify ./src "Show that the parser never reads out of bounds, whatever the input."
```

A run takes minutes, or longer on a machine without a graphics card. The [examples](https://github.com/JGalego/Theophrastus/tree/main/examples) are small programs that make a good first try.

## With Docker only

The repository also has a Compose file that starts the server together with Ollama. You need nothing but Docker.

```shell
git clone https://github.com/JGalego/Theophrastus
cd Theophrastus
docker compose up --detach
docker compose exec ollama ollama pull qwen3.6:27b
docker compose exec theophrastus theophrastus engines build cbmc
```

Write [settings](configuration.md) into a file named `.env` next to `compose.yaml`, one `NAME=value` a line. Set `THEOPHRASTUS_MODEL_URL` there to use a model server elsewhere. One on the same machine is at `http://host.docker.internal:11434`. On Linux it has to accept connections from Docker's network, which Ollama does with `OLLAMA_HOST=0.0.0.0`.

The server starts engines through the Docker socket, which gives it full control over Docker on that machine.
