# REST API

`theophrastus serve` offers runs, projects and single checks over HTTP. The web application and the command line use nothing else. While the server runs, `http://127.0.0.1:8080/openapi.json` describes every request and reply in the OpenAPI format.

## Start a run

Send the objective with files, an archive or a GitHub address as a form:

```shell
curl http://127.0.0.1:8080/api/runs \
  -F objective="Prove that every function is memory safe." \
  -F files=@ring-buffer.zip
```

```shell
curl http://127.0.0.1:8080/api/runs \
  -F objective="Prove that every function is memory safe." \
  -F github=https://github.com/OWNER/NAME
```

Send either `files` or `github`. Add requirements as plain text with `documents` and a name with `name`. To continue an earlier run, set `previous_id`. Without new files, the run uses the code of the earlier one.

## Endpoints

| Request | What it does |
| --- | --- |
| `GET /api/health` | Reports whether the model and the engines are ready. |
| `GET /api/projects` | Lists projects with their runs and verdicts. |
| `PATCH /api/projects/{id}` | Renames a project. |
| `DELETE /api/projects/{id}` | Deletes a project with its evidence. |
| `POST /api/runs` | Starts a run. |
| `GET /api/runs/{id}` | Returns a run with all its evidence. |
| `GET /api/runs/{id}/events` | Streams progress as server-sent events. |
| `POST /api/runs/{id}/cancel` | Stops a run. |
| `PUT /api/runs/{id}/questions/{number}` | Answers a question. Questions count from 0. |
| `GET /api/runs/{id}/sources` | Returns the code as it was verified. |
| `GET /api/runs/{id}/digest` | Returns the answer of a run without what led to it. |
| `GET /api/runs/{id}/report.md` | Returns the report as Markdown. |
| `GET /api/runs/{id}/transcript.md` | Returns the answers of a conversation as Markdown. Add `?full=true` for everything behind them. |
| `GET /api/runs/{id}/exchanges` | Returns every call to a model with its prompt, thinking and reply. |
| `POST /api/runs/{id}/ask` | Asks a model about the results. The answer is not a verdict. |
| `GET /api/runs/{id}/bundle.zip` | Returns the evidence as an archive. |
| `GET /api/engines/{name}/guide` | Explains the notation of an engine. |
| `POST /api/checks` | Runs one engine on your own specification. |

## Limits

A submission holds at most 20,000 files and 64 MiB of text, and its documents at most 1 MiB. An archive is unpacked only if it is the one file you send. The API has no login. [Security](configuration.md#security) explains what that means for you.

## Errors

An error comes as JSON with the reason in `detail`.

| Status | Meaning |
| --- | --- |
| 403 | The request comes from a page of another website. |
| 404 | The project, run, question or engine does not exist. |
| 409 | The run has not finished, so its questions cannot be answered yet. |
| 422 | The submission cannot be used. |
