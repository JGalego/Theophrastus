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

[Playground](https://theophrastus.fun/playground/) · [Documentation](https://theophrastus.fun/docs/) · [Quick start](#quick-start) · [How it works](#how-it-works) · [Verdicts](#verdicts-not-adjectives) · [Coding agents](#use-it-from-your-coding-agent) · [Status](#status)

</div>

## Spot the bug

In his classic book *Programming Pearls*, Jon Bentley built a [binary search](https://en.wikipedia.org/wiki/Binary_search) implementation much like the one below and then proved step by step that it was correct.[^bentley]

```c
/* Returns an index of `key` in the ascending array `values`, or -1. */
int binary_search(const int *values, int length, int key) {
    int low = 0;
    int high = length - 1;
    while (low <= high) {
        int middle = (low + high) / 2;
        if (values[middle] == key) {
            return middle;
        }
        if (values[middle] < key) {
            low = middle + 1;
        } else {
            high = middle - 1;
        }
    }
    return -1;
}
```

Looks fine, doesn't it? It compiles without any warnings and it passes every test most of us would think to write. But a test only tries the inputs someone picked. As the saying goes, testing can show that bugs are there but never that they are all gone.[^dijkstra] 

Theophrastus takes a different approach. Instead of trying inputs one by one, it asks the verification engine (in this case, [CBMC](https://www.cprover.org/cbmc/)) to reason about all of them at once. In this case, the engine finds that `low + high` can overflow when we're dealing with huge arrays. Here's a 🔴 COUNTEREXAMPLE:

```c
binary_search(values, 1125777910, 670733568) == -1056886298
```

> Don't feel bad if you missed it, a lot of experts got this one wrong too. Joshua Bloch, author of *Effective Java*, once Google's chief Java architect and one of the engineers who built Java's standard library, made the same mistake in its binary search implementation and nobody noticed for about 10 years.[^bloch]

> **Want to break something yourself?** Try the [playground](https://theophrastus.fun/playground/) and run real engines in your browser.

[^bentley]: Jon Bentley, *Programming Pearls*, 2nd ed., Addison-Wesley, 2000, column 4, "Writing Correct Programs". The first edition appeared in 1986.

[^dijkstra]: A variation on Edsger W. Dijkstra: "Program testing can be used to show the presence of bugs, but never to show their absence!" From ["Notes on Structured Programming"](https://www.cs.utexas.edu/~EWD/ewd02xx/EWD249.PDF) (EWD249), 1970.

[^bloch]: Joshua Bloch, ["Extra, Extra - Read All About It: Nearly All Binary Searches and Mergesorts are Broken"](https://research.google/blog/extra-extra-read-all-about-it-nearly-all-binary-searches-and-mergesorts-are-broken/), Google Research, 2006.

## How it works

Think of Theophrastus as a very patient proofreader for computer programs. You hand it your code and tell it in plain English what must always be true. Theophrastus does the checking for you and reports back on what it found.

<picture>
  <source media="(prefers-reduced-motion: reduce)" srcset="docs/architecture.svg">
  <img src="docs/architecture-animated.svg" alt="Theophrastus reads the code, asks a model you host for a specification, runs an engine in a sandbox, decides the verdict from its output, refines and reports.">
</picture>

1. **Ask.** You share your code and state a rule it must never break, such as “an account balance never drops below zero”.
2. **Read.** Theophrastus looks through your code to learn what it does, which parts make it up and how they connect.
3. **Propose.** An AI model translates your rule into precise logic that a computer can check and suggests more rules based on your code and documents.
4. **Run.** A separate verification engine works through every case within its limits to see if your code ever breaks a rule.
5. **Decide.** The verification engine has the final word, so the AI cannot talk its way past a broken rule.
6. **Refine.** If something fails or gets stuck the AI works out why and tries another way.
7. **Report.** When it's done, you get a clear answer that says what was checked, what was taken for granted and how to repeat it.

It all comes down to one operating rule:

> **The model proposes. The engine decides.**


Language models are good at guessing what code should do but they can be confidently wrong. That is why the model only writes rules and suggests what to try next. Every verdict comes from what the verification engine actually found. For instance, a run in which it checked nothing always counts as an error, never as a pass.

## Verdicts, not adjectives

| Verdict | What it means |
| --- | --- |
| 🟢 **PROVEN** | Established by the engine within the stated model and assumptions. |
| 🔵 **BOUNDED PASS**[^bounded] | No violation exists within the stated bounds[^bounded]. |
| 🔴 **COUNTEREXAMPLE** | The engine found a concrete violation. |
| 🟡 **INCONCLUSIVE** | The engine could neither establish nor refute the property. |
| ⚪ **UNSUPPORTED** | The code or property is outside what the engine can analyse. |
| 🟣 **ERROR** | Verification did not complete because of a technical failure. |

**Got a green light?** Read the report before you celebrate. It lists everything the proof takes for granted. Get one of those wrong and the pass means less than you think.

[^bounded]: You can think of a bounded pass as good news with a catch. The engine found nothing wrong as far as it looked but it did not look everywhere. So Theophrastus will never call that a proof.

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

### Prepare

- 🐳 [Docker](https://docs.docker.com/get-docker/) to run the engines
- ⚡ [uv](https://docs.astral.sh/uv/) to install and manage Theophrastus
- 🦙 [Ollama](https://ollama.com) or any OpenAI-compatible server if you want to ask questions in plain English
- 💾 About 20 GB of disk if you want every engine

### Install

On Linux and macOS:

```shell
curl -fsSL https://theophrastus.fun/install.sh | sh
```

On Windows:

```powershell
irm https://theophrastus.fun/install.ps1 | iex
```

This will set up Theophrastus with CBMC, the engine for C. [Installation](https://theophrastus.fun/docs/installation/) has the details and other options such as 🐙 Docker Compose.

### Check

The function above is in [examples/quickstart](examples/quickstart/) with a specification that asks for one thing: the result is an index or -1. No model is needed for this part.

```shell
git clone https://github.com/JGalego/Theophrastus
cd Theophrastus/examples/quickstart
theophrastus check cbmc binary_search.c binary_search binary_search.spec.c
```

You should see something like this:

```text
╔╦╗╦ ╦╔═╗╔═╗╔═╗╦ ╦╦═╗╔═╗╔═╗╔╦╗╦ ╦╔═╗
 ║ ╠═╣║╣ ║ ║╠═╝╠═╣╠╦╝╠═╣╚═╗ ║ ║ ║╚═╗
 ╩ ╩ ╩╚═╝╚═╝╩  ╩ ╩╩╚═╩ ╩╚═╝ ╩ ╚═╝╚═╝
🌿 Tests pass. Proofs hold.  v0.1.0

✓ Checking with CBMC (0s)
✓ Searching all inputs with loop limit 33 (3s)
✓ Running the compiled code with the counterexample (0s)

🔴 COUNTEREXAMPLE
CBMC found inputs that violate: a result is an index or -1.
    specification:5: length = 1125777910
    specification:6: key = 670733568
    ...
    binary_search.c:6: middle = -1056886298
    specification:10: found = -1056886298
Running the compiled code with these inputs reproduced it.
Assumes (precondition): 0 <= length
Assumes (precondition): values != NULL
Assumes (model): 64-bit little-endian Linux with a 32-bit int and a 64-bit long
```

### Ask

Start Theophrastus:

```shell
ollama pull qwen3.6:27b
theophrastus serve
```

Open <http://127.0.0.1:8080> or ask from another terminal:

```shell
theophrastus verify ./src "Show that the parser never reads out of bounds, whatever the input."
```

Set `THEOPHRASTUS_MODEL_NAME` to use a different model. Looking for something to try? Some of the [examples](examples/README.md) are correct and some are not and the code does not say which.

### Expand

Theophrastus also verifies C++, Rust, Verilog and Lean. One command builds the engines for them:

```shell
theophrastus engines build
```

If you don't name an engine, this builds all of them. Lean with Mathlib takes most of the space. Add an engine name to build just one.

## Use it from your coding agent

Theophrastus speaks [MCP](https://modelcontextprotocol.io) too. With the server running, connect Claude Code like this:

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

Unlike its namesake, Theophrastus is still young... and mostly experimental.

| Part | State |
| --- | --- |
| Engines, sandbox, evidence and replay of counterexamples | 🟢 Works, tested against the real engines |
| Command line, REST API, MCP server and CI mode | 🟢 Works, tested end to end |
| Autonomous investigation | 🟡 Works in tests with a scripted model. In trials with a 4B model on a laptop without a graphics card, it found the overflow in [`moving_average.c`](examples/c/moving_average.c) by itself once and missed it once. Larger projects are untested. |
| Playground in the browser | 🟢 Checks C, simple C++ and Verilog against your specification, tested end to end. The result for Rust is a recording. It also works from plain English. On a laptop without a graphics card, a 2B model in the browser found the Heartbleed bug within a minute. Models this small misread some questions, so read the specification too. |
| Web application and server image | 🟢 The application is tested end to end with a scripted model. The image is built and has to run a check with CBMC. |

The server has no login of its own and listens on localhost. Either keep it there or put it behind a proxy that can handle authentication.

## The name

When Aristotle left the Lyceum, he left the school and his library to Theophrastus, who went on to write the founding works of botany by looking at plants very closely. It seemed a good name for a tool that inherits an idea, keeps the library at home and trusts only what can be examined.

<p align="center">
  <img src="https://antigonejournal.com/wp-content/uploads/2022/11/TheophUoA.png" width="600" alt="A painted frieze with names in Greek. Aristotle holds a knife over a bird while Theophrastus and Strato look on and Demosthenes reads apart from them.">
  <br>
  <em>Theophrastus (in blue) watches Aristotle give an anatomy lesson. From a frieze at the University of Athens designed by Carl Rahl. Image from <a href="https://antigonejournal.com/2022/11/theophrastus-character-sketch-31/">Antigone</a>.</em>
</p>

The logo follows an ancient bust that carries his name. The beard of leaves is our addition. His brow and nose form ⊤, the sign logicians use for "true".

The inspiration comes from [Aristotle](https://aristotle.harmonic.fun), the verification agent by [Harmonic](https://harmonic.fun). Theophrastus is an independent project. It is not affiliated with or endorsed by Harmonic and contains none of its code.

## Licence

[Apache 2.0](LICENSE). The engines are separate programs under [their own licences](NOTICE).
