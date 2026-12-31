# Installation

You need Docker, [uv](https://docs.astral.sh/uv/) and, for investigations in plain English, a model server such as [Ollama](https://ollama.com). The engine images are built for x86-64.

## Install the program

```shell
uv tool install git+https://github.com/JGalego/Theophrastus
```

The [web application](web-app.md) is included if [npm](https://nodejs.org) is available during the installation.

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

Without a name, the command builds all of them. Together they take about 20 GB of disk, most of it for Lean with Mathlib. `theophrastus engines list` shows which are ready.

## Choose a model

Theophrastus uses Ollama and `qwen3.6:27b` unless you say otherwise:

```shell
ollama pull qwen3.6:27b
```

Any other model works if its context is large enough for your code. Larger models write better specifications. A weak model costs you time and undecided properties, but it cannot turn a wrong program into a proven one. [Configuration](configuration.md) shows how to use another model or an OpenAI-compatible server.

## Start the server

```shell
theophrastus serve
```

It listens on `http://127.0.0.1:8080`. The server keeps your projects and runs the investigations, so leave it running. Open the address in a browser. Setup tells you whether the model and the engines are ready.

## Your first run

```shell
theophrastus verify ./src "Show that the parser never reads out of bounds, whatever the input."
```

A run takes minutes, or longer on a machine without a GPU. The [examples](https://github.com/JGalego/Theophrastus/tree/main/examples) are small programs to start with.

## With Docker only

The repository also has a Compose file that starts the server together with Ollama. You need neither uv nor npm.

```shell
git clone https://github.com/JGalego/Theophrastus
cd Theophrastus
docker compose up --detach
docker compose exec ollama ollama pull qwen3.6:27b
docker compose exec theophrastus theophrastus engines build cbmc
```

Set `THEOPHRASTUS_MODEL_URL` to use a model server elsewhere. The server starts engines through the Docker socket, which gives it full control over Docker on that machine.
