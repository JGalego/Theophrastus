# Overview

Theophrastus verifies code. Give it a file, a directory or a GitHub repository and say in plain English what matters. It works out what the code should guarantee, writes specifications, runs open-source verification engines and reports what they found, with the evidence.

It runs on your own machine with a model you host yourself. Nothing leaves your network unless you point it at something that does.

## What it can do

### Prove properties

Show that a function never reads out of bounds or that a counter never exceeds its limit. A proof covers every possible input.

### Find counterexamples

When a property is false, you get the concrete values that violate it. Where possible, Theophrastus runs the compiled code or the simulated design with them to confirm it.

### Propose corrections

It corrects a copy of the code and checks that copy against the same specification. Your files are never changed.

### Say what it does not know

Every report lists the assumptions, the limits and what was left out.

## What a verdict means

The model never decides a verdict. It proposes properties and writes specifications, and an engine checks them. The verdict is computed from the engine's output.

A verdict covers the property as it was specified, under the assumptions listed with it. If a behaviour matters to you, ask for it. [Reading a report](reports.md) explains each verdict.

## Ways to use it

| From | How |
| --- | --- |
| Your browser | [Web application](web-app.md) |
| Your terminal | [Command line](command-line.md) |
| Your coding agent | [Coding agents](coding-agents.md) |
| Your pipeline | [Verify in CI](ci.md) |
| Your own programs | [REST API](api.md) |

## Next steps

To see an engine at work without installing anything, open the [playground](https://jgalego.github.io/Theophrastus/playground/).

[Install Theophrastus](installation.md), then read the guide for your language: [C and C++](c-and-cpp.md), [Rust](rust.md), [Verilog](verilog.md) or [Lean](lean.md).
