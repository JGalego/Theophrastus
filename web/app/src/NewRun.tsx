import { Lightbulb, ShieldCheck } from "lucide-react";
import { type SubmitEvent, useRef, useState } from "react";
import type { Run } from "../../shared/types";
import { type Health, request, useAction, useResource } from "./api";
import { FileField } from "./FileField";
import { type Files, inFolder, nameOf } from "./files";
import { Link, navigate } from "./router";

const SUGGESTIONS = [
  "No input makes this code read or write out of bounds.",
  "Every function does what its comments promise.",
  "Two threads never interfere with each other.",
];

export function NewRun() {
  const [objective, setObjective] = useState("");
  const [sources, setSources] = useState<Files>(new Map());
  const [documents, setDocuments] = useState<Files>(new Map());
  const [github, setGithub] = useState("");
  const { busy, problem, act } = useAction();
  const { data: health } = useResource<Health>("/health");
  const field = useRef<HTMLTextAreaElement>(null);

  function submit(event: SubmitEvent) {
    event.preventDefault();
    act(async () => {
      const run = await start({ objective, sources, documents, github });
      navigate(`/runs/${run.id}`);
    });
  }

  return (
    <form className="new" onSubmit={submit}>
      <h1>What should always be true?</h1>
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
          {SUGGESTIONS.map((suggestion) => (
            <li key={suggestion}>
              <button
                type="button"
                className="plain"
                onClick={() => {
                  setObjective(suggestion);
                  field.current?.focus();
                }}
              >
                <Lightbulb />
                {suggestion}
              </button>
            </li>
          ))}
        </ul>
      )}
      <div className="fields">
        <FileField
          label="Code"
          hint="Drop files, a folder or an archive here."
          files={sources}
          onChange={setSources}
          folders
        />
        <FileField
          label="Requirements"
          hint="Specifications or notes that say how it should behave."
          files={documents}
          onChange={setDocuments}
        />
      </div>
      <label className="field">
        Or a public GitHub repository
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
        {!github && sources.size === 0 && (
          <span className="muted">Without code, Theophrastus writes it from your description.</span>
        )}
      </div>
      {problem && <p role="alert">{problem}</p>}
      {health && <Readiness health={health} />}
    </form>
  );
}

function Readiness({ health }: { health: Health }) {
  const ready = health.engines.some((engine) => engine.ready);
  if (ready && !health.model_problem) return null;
  return (
    <p>
      {health.model_problem || health.engine_problem || "No engine is ready yet."}{" "}
      <Link href="/setup">Open the setup</Link>
    </p>
  );
}

interface Submission {
  objective: string;
  sources: Files;
  documents?: Files;
  github?: string;
  previous?: string;
}

export function start({ objective, sources, documents, github, previous }: Submission) {
  const form = new FormData();
  form.append("objective", objective);
  if (github && sources.size === 0) form.append("github", github);
  if (previous) form.append("previous_id", previous);
  form.append("name", nameOf(sources));
  for (const [path, file] of inFolder(sources)) form.append("files", file, path);
  for (const [path, file] of documents ?? []) form.append("documents", file, path);
  return request<Run>("/runs", { method: "POST", body: form });
}
