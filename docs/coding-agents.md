# Coding agents

Theophrastus speaks the [Model Context Protocol](https://modelcontextprotocol.io), so your coding agent can verify the code it works on. [Install it](installation.md) and start the server first.

## Connect

### Claude Code

Add the server with one command:

```shell
claude mcp add theophrastus -- theophrastus mcp
```

### Codex

Codex has a similar command:

```shell
codex mcp add theophrastus -- theophrastus mcp
```

### Cursor

Add this to `.cursor/mcp.json`:

```json
{ "mcpServers": { "theophrastus": { "command": "theophrastus", "args": ["mcp"] } } }
```

### VS Code

Add this to `.vscode/mcp.json`:

```json
{ "servers": { "theophrastus": { "command": "theophrastus", "args": ["mcp"] } } }
```

### Anything else

Use the command `theophrastus mcp` for clients that start local servers. Clients that connect over HTTP can use `http://127.0.0.1:8080/mcp`. That address cannot read your directories, so the agent sends the files itself.

If the server is not on this machine's port 8080, name it before the command, as in `theophrastus --server http://10.0.0.5:9000 mcp`. Setup in the web application shows the command for your server.

## What to ask

- "Verify that the ring buffer in ./src never loses an element."
- "What did Theophrastus assume in the last run?"
- "Fix the counterexample and check it again."

## Tools

| Tool | What it does |
| --- | --- |
| `verify`, `verify_directory`, `verify_github` | Start a run on files, a local path or a public repository, with requirements as `documents`. |
| `wait` | Wait for a run and return its verdicts with their assumptions and limitations, and its questions. |
| `get_property`, `get_report` | Return the evidence for one property or the whole report. |
| `answer`, `follow_up` | Answer a question and continue a run. |
| `cancel`, `list_projects` | Stop a run or list earlier ones. |
| `engine_guide`, `check` | Explain a notation and run one engine on a specification the agent wrote. |

`check` needs no model of its own. A capable coding agent can write the specification itself and leave the verdict to the engine.
