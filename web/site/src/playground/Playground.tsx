import { proxy } from "comlink";
import { useEffect, useRef, useState } from "react";
import { Editor } from "../../../shared/Editor";
import { EvidenceView } from "../../../shared/EvidenceView";
import type { Evidence, Run } from "../../../shared/types";
import { engine, stopEngine } from "./engine";
import { EXAMPLES, type Example, slug } from "./examples";
import { type LocalModel, loadModel, MODELS } from "./model";
import { RunView } from "./RunView";

const MODULE = /^\s*module\s+(\w+)/gm;

export function Playground() {
  const [example, setExample] = useState(EXAMPLES[0]);
  const [design, setDesign] = useState(example.design);
  const [specification, setSpecification] = useState(example.specification);
  const [objective, setObjective] = useState(example.objective);
  const [byModel, setByModel] = useState(false);
  const [model, setModel] = useState<LocalModel>(MODELS[1]);
  const [chosen, setChosen] = useState("");
  const [evidence, setEvidence] = useState<Evidence>();
  const [run, setRun] = useState<Run>();
  const [stale, setStale] = useState(false);
  const [status, setStatus] = useState("");
  const [problem, setProblem] = useState("");
  const task = useRef<AbortController>(null);

  const modules = Array.from(design.matchAll(MODULE), ([, name]) => name as string);
  const module = modules.includes(chosen) ? chosen : modules[0];
  const violation = stale ? undefined : evidence?.counterexample?.location;

  useEffect(() => {
    const open = () => {
      const linked = EXAMPLES.find((candidate) => `#${slug(candidate)}` === location.hash);
      if (linked) show(linked);
    };
    open();
    addEventListener("hashchange", open);
    return () => removeEventListener("hashchange", open);
  }, []);

  function clear() {
    setEvidence(undefined);
    setRun(undefined);
    setProblem("");
    setStale(false);
  }

  function show(next: Example) {
    setExample(next);
    setDesign(next.design);
    setSpecification(next.specification);
    setObjective(next.objective);
    clear();
  }

  function edit(update: (value: string) => void) {
    return (value: string) => {
      update(value);
      setStale(true);
    };
  }

  /** Shows the progress and problems of `work`, which has to end when its signal is aborted. */
  async function perform(work: (signal: AbortSignal) => Promise<void>) {
    const controller = new AbortController();
    const { signal } = controller;
    task.current = controller;
    clear();
    setStatus("Loading the engine");
    try {
      await work(signal);
    } catch (error) {
      if (!signal.aborted) setProblem(explain(error));
    }
    if (!signal.aborted) setStatus("");
  }

  function stop() {
    task.current?.abort();
    stopEngine();
    setStatus("");
  }

  const check = (source: string) =>
    perform(async (signal) => {
      await engine().ready();
      if (!signal.aborted) setStatus("Checking");
      const result = await engine().check(source, module as string, specification);
      if (!signal.aborted) setEvidence(result);
    });

  const investigate = () =>
    perform(async (signal) => {
      const chat = await loadModel(model, signal, (share) =>
        setStatus(share < 1 ? `Downloading the model, ${Math.floor(share * 100)}%` : "Starting"),
      );
      const report = (message: string, update: Run) => {
        if (signal.aborted) return;
        setStatus(message);
        setRun(update);
      };
      await engine().investigate(design, objective, proxy(chat), proxy(report));
    });

  function correct([from, to]: [string, string]) {
    const corrected = design.replace(from, to);
    setDesign(corrected);
    check(corrected);
  }

  const untouched = specification === example.specification && module === example.module;
  const correction = example.correction;

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        if (status) stop();
        else if (byModel) investigate();
        else check(design);
      }}
    >
      <div className="question">
        <select
          aria-label="Example"
          value={example.name}
          onChange={(event) => {
            const next = EXAMPLES.find(({ name }) => name === event.target.value);
            if (next) location.hash = slug(next);
          }}
        >
          {EXAMPLES.map(({ name }) => (
            <option key={name}>{name}</option>
          ))}
        </select>
        <span>{example.question}</span>
      </div>
      <div className="columns">
        <div className="pane">
          <div className="title">Design</div>
          <Editor
            label="Design"
            value={design}
            onChange={edit(setDesign)}
            line={violation?.path === "design.v" ? violation.line : undefined}
          />
        </div>
        <div className="side">
          <div className="pane">
            <fieldset className="title">
              <legend className="hidden">How to say what must hold</legend>
              <label>
                <input type="radio" checked={!byModel} onChange={() => setByModel(false)} />
                Specification
              </label>
              <label>
                <input type="radio" checked={byModel} onChange={() => setByModel(true)} />
                Plain English
              </label>
            </fieldset>
            {byModel ? (
              <textarea
                aria-label="Objective"
                rows={4}
                value={objective}
                onChange={(event) => edit(setObjective)(event.target.value)}
              />
            ) : (
              <Editor
                label="Specification"
                value={specification}
                onChange={edit(setSpecification)}
                line={violation?.path === "specification" ? violation.line : undefined}
              />
            )}
          </div>
          <div className="actions">
            <button type="submit" disabled={!module}>
              {status ? "Stop" : byModel ? "Investigate" : "Check"}
            </button>
            {byModel && !status && (
              <select
                aria-label="Model"
                value={model.name}
                onChange={(event) =>
                  setModel(MODELS.find(({ name }) => name === event.target.value) ?? model)
                }
              >
                {MODELS.map(({ name, size }) => (
                  <option key={name} value={name}>
                    {name}, {size}
                  </option>
                ))}
              </select>
            )}
            {modules.length > 1 && !status && (
              <select
                aria-label="Module"
                value={module}
                onChange={(event) => setChosen(event.target.value)}
              >
                {modules.map((name) => (
                  <option key={name}>{name}</option>
                ))}
              </select>
            )}
            <span role="status" className="muted">
              {status}
            </span>
          </div>
          {byModel && !run && !status && (
            <p className="muted">
              The model is downloaded once and runs on your machine. Small models are often wrong.
              The engine has the last word.
            </p>
          )}
          <div className={stale ? "stale" : ""} aria-live="polite">
            {problem && <p>{problem}</p>}
            {evidence && (
              <>
                {untouched && evidence.verdict === "counterexample" && (
                  <p className="challenge">
                    {example.violated}
                    {correction && design.includes(correction[0]) && (
                      <button type="button" className="link" onClick={() => correct(correction)}>
                        Show me
                      </button>
                    )}
                  </p>
                )}
                {untouched && !stale && evidence.verdict === "proven" && (
                  <p className="challenge">{example.proven}</p>
                )}
                <EvidenceView
                  evidence={evidence}
                  scene={module === example.module ? example.scene : undefined}
                />
              </>
            )}
            {run && <RunView run={run} />}
          </div>
        </div>
      </div>
    </form>
  );
}

/** Python reports an error with its traceback, of which the last line says what happened. */
function explain(error: unknown): string {
  const lines = String(error instanceof Error ? error.message : error)
    .trim()
    .split("\n");
  return (lines.at(-1) ?? "").replace(/^[\w.]+Error: /, "");
}
