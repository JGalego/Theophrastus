import { Lightbulb, ShieldCheck } from "lucide-react";
import { type SubmitEvent, useEffect, useRef, useState } from "react";
import type { Run } from "../../shared/types";
import { type Health, type ModelStatus, request, useAction, useResource } from "./api";
import { discard, prepared } from "./draft";
import { FileField } from "./FileField";
import { type Files, inFolder, nameOf } from "./files";
import { ModelPicker, useModel } from "./ModelPicker";
import { Link, navigate } from "./router";

/** Short names for objectives that are written out once chosen. */
const SUGGESTIONS = [
  ["Memory safety", "No input makes this code read or write out of bounds."],
  ["Matches comments", "Every function does what its comments promise."],
  ["Thread safety", "Two threads never interfere with each other."],
] as const;

export function NewRun() {
  const [objective, setObjective] = useState(() => prepared()?.objective ?? "");
  const [sources, setSources] = useState<Files>(() => prepared()?.sources ?? new Map());
  useEffect(discard, []);
  const [documents, setDocuments] = useState<Files>(() => prepared()?.documents ?? new Map());
  const [github, setGithub] = useState("");
  const { busy, problem, act } = useAction();
  const { data: health } = useResource<Health>("/health");
  const choice = useModel(health);
  const field = useRef<HTMLTextAreaElement>(null);

  function submit(event: SubmitEvent) {
    event.preventDefault();
    act(async () => {
      const model = choice.id;
      const run = await start({ objective, sources, documents, github, model });
      navigate(`/runs/${run.id}`);
    });
  }

  return (
    <form className="new" onSubmit={submit}>
      <h1 className="hidden">New run</h1>
      <textarea
        ref={field}
        aria-label="Objective"
        rows={4}
        required
        placeholder="The buffer never loses an element."
        value={objective}
        onChange={(event) => setObjective(event.target.value)}
      />
      {!objective && (
        <ul className="suggestions">
          {SUGGESTIONS.map(([label, suggestion]) => (
            <li key={label}>
              <button
                type="button"
                className="plain"
                title={suggestion}
                onClick={() => {
                  setObjective(suggestion);
                  field.current?.focus();
                }}
              >
                <Lightbulb />
                {label}
              </button>
            </li>
          ))}
        </ul>
      )}
      <div className="fields">
        <FileField
          label="Code"
          hint="Drop files, folders or archives"
          files={sources}
          onChange={setSources}
          folders
        />
        <FileField
          label="Requirements"
          hint="Specs or notes"
          files={documents}
          onChange={setDocuments}
        />
      </div>
      <label className="field">
        Or a public GitHub repo
        <input
          type="url"
          placeholder="https://github.com/owner/name"
          pattern="https://github\.com/.+/.+"
          disabled={sources.size > 0}
          value={github}
          onChange={(event) => setGithub(event.target.value)}
        />
      </label>
      <div className="actions">
        <button type="submit" disabled={busy}>
          <ShieldCheck />
          Verify
        </button>
        <ModelPicker {...choice} />
        {!github && sources.size === 0 && <span className="muted">No code? It gets written.</span>}
      </div>
      {problem && <p role="alert">{problem}</p>}
      {health && <Readiness health={health} model={choice.model} />}
    </form>
  );
}

export function Readiness({ health, model }: { health: Health; model?: ModelStatus }) {
  const ready = health.engines.some((engine) => engine.ready);
  // A server from before there was a choice only tells of its one model.
  const problem = model?.problem ?? health.model_problem;
  if (ready && !problem) return null;
  return (
    <p>
      {problem || health.engine_problem || "No engine is ready yet."}{" "}
      <Link href="/setup">Setup</Link>
    </p>
  );
}

interface Submission {
  objective: string;
  sources: Files;
  documents?: Files;
  github?: string;
  previous?: string;
  model?: string;
}

export function start(submission: Submission) {
  const { objective, sources, documents, github, previous, model } = submission;
  const form = new FormData();
  form.append("objective", objective);
  if (github && sources.size === 0) form.append("github", github);
  if (previous) form.append("previous_id", previous);
  if (model) form.append("model", model);
  form.append("name", nameOf(sources));
  for (const [path, file] of inFolder(sources)) form.append("files", file, path);
  for (const [path, file] of documents ?? []) form.append("documents", file, path);
  return request<Run>("/runs", { method: "POST", body: form });
}
