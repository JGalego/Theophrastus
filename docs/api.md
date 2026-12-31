# REST API

`theophrastus serve` offers everything the command line does over HTTP. The complete reference is at `http://127.0.0.1:8080/docs` while the server runs.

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

Add requirements with `documents` and a name with `name`. To continue an earlier run, set `previous_id`.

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
| `GET /api/runs/{id}/report.md` | Returns the report as Markdown. |
| `GET /api/runs/{id}/bundle.zip` | Returns the evidence as an archive. |
| `GET /api/engines/{name}/guide` | Explains the notation of an engine. |
| `POST /api/checks` | Runs one engine on your own specification. |

## Limits

A submission holds at most 20,000 files and 64 MiB of text. The API has no login. [Security](configuration.md#security) explains what that means for you.
