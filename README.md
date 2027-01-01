<div align="center">

<img src="docs/logo.svg" width="150" alt="Bust of Theophrastus with a beard of leaves">

# Theophrastus

**Tests pass. Proofs hold.**

Theophrastus verifies C, C++, Rust and Verilog with open-source engines and a language model you host yourself.

[![CI](https://github.com/JGalego/Theophrastus/actions/workflows/ci.yml/badge.svg)](https://github.com/JGalego/Theophrastus/actions/workflows/ci.yml)
[![Python version](https://img.shields.io/python/required-version-toml?tomlFilePath=https%3A%2F%2Fraw.githubusercontent.com%2FJGalego%2FTheophrastus%2Fmain%2Fpyproject.toml)](pyproject.toml)
[![Licence](https://img.shields.io/github/license/JGalego/Theophrastus?label=licence&color=blue)](LICENSE)
![Telemetry: none](https://img.shields.io/badge/telemetry-none-blue)

![Works on my machine: inconclusive](https://img.shields.io/badge/works_on_my_machine-inconclusive-dfb317)
![Trust me bro: unsupported](https://img.shields.io/badge/trust_me_bro-unsupported-lightgrey)
![LGTM: not a proof](https://img.shields.io/badge/LGTM-not_a_proof-e05d44)
![Beard: organic](https://img.shields.io/badge/beard-organic-2f7a4c)

[Playground](https://jgalego.github.io/Theophrastus/playground/) · [Documentation](https://jgalego.github.io/Theophrastus/docs/) · [Quick start](#quick-start) · [How it works](#how-it-works) · [Verdicts](#verdicts-not-adjectives) · [Coding agents](#use-it-from-your-coding-agent) · [Status](#status)

</div>

## Spot the bug

```c
/* Returns the index halfway between `low` and `high`. */
int middle(int low, int high) {
    return (low + high) / 2;
}
```

You have seen this line in many a binary search. It compiles without a warning. It passes every test most of us would think to write. An engine does not think of tests. It considers every possible input at once, and comes back with this:

```c
middle(1436844022, 1437859844) == -710131715
```

Halfway between two valid indices lies a negative one, because the sum overflowed. Theophrastus reports a 🔴 **COUNTEREXAMPLE** and runs the compiled code to confirm it. Write `low + (high - low) / 2` instead, and the same specification comes back as 🟢 **PROVEN**. That is not "no test failed". It holds for every pair of indices, under assumptions the report spells out.

The same line [sat unnoticed in Java's own binary search](https://research.google/blog/extra-extra-read-all-about-it-nearly-all-binary-searches-and-mergesorts-are-broken/) for years before it broke someone's program.

Want to break something yourself? The [playground](https://jgalego.github.io/Theophrastus/playground/) runs real engines in your browser. Start with [Heartbleed](https://jgalego.github.io/Theophrastus/playground/#heartbleed).

## How it works

Give Theophrastus a file, a directory or a GitHub repository and say in plain English what matters. It then works through the problem on its own.

<picture>
  <source media="(prefers-reduced-motion: reduce)" srcset="docs/architecture.svg">
  <img src="docs/architecture-animated.svg" alt="Theophrastus reads the code, asks a model you host for a specification, runs an engine in a sandbox, decides the verdict from its output, refines and reports.">
</picture>

1. **Ask.** Send code, an objective and any requirements from the web application, the command line, a coding agent or the REST API.
2. **Read.** [Tree-sitter](https://tree-sitter.github.io) parses the code, and Theophrastus maps its functions and modules and the calls between them. No model is involved.
3. **Propose.** The model states properties, each with the sentence in your documents or code that supports it, and writes a specification for each. If your intent is unclear, Theophrastus tells you what it assumed and asks. An audit rejects any specification that would change the code.
4. **Run.** The engine that suits the code checks the specification in a container without network access.
5. **Decide.** The verdict is computed from the engine's output. A counterexample is replayed against the compiled code or the simulated design where that is possible.
6. **Refine.** The model explains what went wrong. It then repairs the specification, narrows the property, tries another engine or corrects a copy of the code, which has to pass the same specification.
7. **Report.** You get every assumption, limitation, tool version and command, and a bundle with everything needed to repeat the result.

### The model proposes. The engine decides.

Language models are good at guessing what code should do and bad at being certain about it. So the model never issues a verdict. It writes specifications, reads failures and suggests what to try next. Every verdict is computed from the output of a verification engine, and a run in which the engine checked nothing counts as an error, never as a pass.

## Verdicts, not adjectives

| Verdict | What it means |
| --- | --- |
| 🟢 **PROVEN** | Established by the engine within the stated model and assumptions. |
| 🔵 **BOUNDED PASS** | No violation exists within the stated bounds. Beyond them, unknown. |
| 🔴 **COUNTEREXAMPLE** | The engine found a concrete violation. |
| 🟡 **INCONCLUSIVE** | The engine could neither establish nor refute the property. |
| ⚪ **UNSUPPORTED** | The code or property is outside what the engine can analyse. |
| 🟣 **ERROR** | Verification did not complete because of a technical failure. |

A bounded pass is useful, but it is not a proof, and Theophrastus never presents it as one.

## Engines

| Engine | Use it for |
| --- | --- |
| [CBMC](https://www.cprover.org/cbmc/) | C: memory safety, undefined behaviour and functional properties |
| [ESBMC](https://esbmc.org) | C++, threads, and loops without a fixed limit |
| [Kani](https://model-checking.github.io/kani/) | Rust: panics, overflow and undefined behaviour in unsafe code |
| [Verus](https://verus-lang.github.io/verus/guide/) | Rust: contracts for inputs of any size |
| [SymbiYosys](https://symbiyosys.readthedocs.io) | Verilog: safety properties over every reachable state, with waveforms |
| [Lean 4](https://lean-lang.org) and [Mathlib](https://leanprover-community.github.io) | The mathematics behind an algorithm |

Theophrastus chooses for you. Each engine is a fixed release, checked against its checksum, in a container image that you build on your own machine.

## Quick start

You need [Docker](https://docs.docker.com/get-docker/). On Linux and macOS, this installs Theophrastus and builds CBMC, the engine for C:

```shell
curl -fsSL https://jgalego.github.io/Theophrastus/install.sh | sh
```

On Windows, use PowerShell:

```powershell
irm https://jgalego.github.io/Theophrastus/install.ps1 | iex
```

[Installation](https://jgalego.github.io/Theophrastus/docs/installation/) explains what the script does and lists other ways, such as Docker Compose.

Check a function against a specification you wrote. This needs no model. Save the function above as `middle.c` and this as `middle.spec.c`:

```c
void harness(void) {
    INPUT(int, low);
    INPUT(int, high);
    REQUIRE(0 <= low && low <= high, "they are indices in order");
    int result = middle(low, high);
    CHECK(low <= result && result <= high, "the middle lies between them");
}
```

```shell
theophrastus check cbmc middle.c middle middle.spec.c
```

```text
🔴 COUNTEREXAMPLE
CBMC found inputs that violate: arithmetic overflow on signed + in low + high.
    specification:2: low = 1436844022
    specification:3: high = 1437859844
    specification:5: low = 1436844022, high = 1437859844
Running the compiled code with these inputs reproduced it.
Assumes (precondition): 0 <= low && low <= high
Assumes (model): 64-bit little-endian Linux with a 32-bit int and a 64-bit long
```

Or hand over the whole investigation. This needs a model, for example with [Ollama](https://ollama.com). Start the server in one terminal:

```shell
ollama pull qwen3.6:27b
theophrastus serve
```

Open <http://127.0.0.1:8080> or ask your question in another terminal:

```shell
theophrastus verify ./src "Show that the parser never reads out of bounds, whatever the input."
```

Run `theophrastus engines build` without a name to build every engine. Together they take about 20 GB of disk, most of it for Lean with Mathlib. Set `THEOPHRASTUS_MODEL_NAME` to use another model. Any server with an OpenAI-compatible endpoint works as well. The [examples](examples/README.md) are small programs to start with. Some are correct and some are not, and the code does not say which.

## Use it from your coding agent

Theophrastus speaks the [Model Context Protocol](https://modelcontextprotocol.io). With the server running, connect Claude Code like this:

```shell
claude mcp add theophrastus -- theophrastus mcp
```

Any other client that starts local MCP servers can use the command `theophrastus mcp`. Then ask for what you want:

- "Verify that the ring buffer in ./src never loses an element."
- "What did Theophrastus assume in the last run?"
- "Fix the counterexample and check it again."

## Keep it proven

A proof is about the code as it was. The evidence bundle of a run in which something passed contains a `theophrastus.toml` with those properties and their specifications. Commit them, and your pipeline repeats the checks without a model:

```shell
theophrastus ci --junit results.xml
```

The command fails as soon as a change breaks something that used to hold.

## What it cannot tell you

- A verdict covers the property as it was specified. Read the specification, because a proof of the wrong statement is still the wrong statement.
- Properties that nobody stated have not been verified.
- Every engine has a model of the machine. The report says which, for example a 32-bit `int` on 64-bit Linux.
- Large functions, floating-point arithmetic, unbounded loops and heavy concurrency can defeat any of these engines. The verdict then says so.

## Status

Theophrastus is young, and this table is meant to be as honest as its reports.

| Part | State |
| --- | --- |
| Engines, sandbox, evidence and replay of counterexamples | 🟢 Works, tested against the real engines |
| Command line, REST API, MCP server and CI mode | 🟢 Works, tested end to end |
| Autonomous investigation | 🟡 Works in tests with a scripted model. In trials with a 4B model on a laptop without a graphics card, it found the overflow in [`moving_average.c`](examples/c/moving_average.c) by itself once and missed it once. Larger projects are untested. |
| Playground in the browser | 🟢 Checks C, simple C++ and Verilog against your specification, tested end to end. The result for Rust is a recording. It also works from plain English. On a laptop without a graphics card, a 2B model in the browser found the Heartbleed bug within a minute. Models this small misread some questions, so read the specification too. |
| Web application and server image | 🟢 The application is tested end to end with a scripted model. The image is built and has to run a check with CBMC. |

The server has no login of its own. It listens on localhost, and you should keep it there or put it behind a proxy that authenticates.

## The name

When Aristotle left the Lyceum, he left the school and his library to Theophrastus, who went on to write the founding works of botany by looking at plants very closely. It seemed a good name for a tool that inherits an idea, keeps the library at home and trusts only what can be examined.

The portrait follows an ancient bust that carries his name. The beard of leaves is our addition. His brow and nose form ⊤, the sign logicians use for "true".

The idea comes from [Aristotle](https://aristotle.harmonic.fun), the verification agent by [Harmonic](https://harmonic.fun). Theophrastus is an independent project. It is not affiliated with or endorsed by Harmonic and contains none of its code.

## Licence

[Apache 2.0](LICENSE). The engines are separate programs under [their own licences](NOTICE).
