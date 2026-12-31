import { proxy } from "comlink";
import { Lightbulb, Search, ShieldCheck, Square } from "lucide-react";
import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import { Editor } from "../../../shared/Editor";
import { EvidenceView } from "../../../shared/EvidenceView";
import { Prose } from "../../../shared/Prose";
import type { Scene } from "../../../shared/Trace";
import type { Evidence, Run } from "../../../shared/types";
import { BreakIt } from "./BreakIt";
import { engine, stopEngine } from "./engine";
import { EXAMPLES, type Example, slug } from "./examples";
import { isolate } from "./isolation";
import { type LocalModel, loadModel, MODELS } from "./model";
import { RunView } from "./RunView";

const MODULE = /^\s*module\s+(\w+)/gm;

/** The address of the page names the example, so that a link can open it. */
export function Playground() {
  const hash = useSyncExternalStore(
    (changed) => {
      addEventListener("hashchange", changed);
      return () => removeEventListener("hashchange", changed);
    },
    () => location.hash,
    () => "",
  );
  const [ready, setReady] = useState(false);
  useEffect(() => {
    isolate().finally(() => setReady(true));
  }, []);
  const example = EXAMPLES.find((candidate) => `#${slug(candidate)}` === hash) ?? EXAMPLES[0];
  return ready && <Challenge key={example.name} example={example} />;
}

function Challenge({ example }: { example: Example }) {
  const [design, setDesign] = useState(example.design.trim());
  const [specification, setSpecification] = useState(example.specification.trim());
  const [objective, setObjective] = useState(example.objective);
  const [byModel, setByModel] = useState(false);
  const [model, setModel] = useState<LocalModel>(MODELS[0]);
  const [chosen, setChosen] = useState("");
  const [evidence, setEvidence] = useState<Evidence>();
  const [run, setRun] = useState<Run>();
  const [stale, setStale] = useState(false);
  const [status, setStatus] = useState("");
  /** What the model is writing. */
  const [draft, setDraft] = useState("");
  const [problem, setProblem] = useState("");
  const task = useRef<AbortController>(undefined);

  const modules = Array.from(design.matchAll(MODULE), ([, name]) => name as string);
  const module = modules.includes(chosen) ? chosen : modules[0];
  const violation = stale ? undefined : evidence?.counterexample?.location;

  const stop = useCallback(() => {
    if (!task.current) return;
    task.current.abort();
    task.current = undefined;
    stopEngine();
    setStatus("");
  }, []);
  useEffect(() => stop, [stop]);

  function clear() {
    setEvidence(undefined);
    setRun(undefined);
    setProblem("");
    setDraft("");
    setStale(false);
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
    if (signal.aborted) return;
    task.current = undefined;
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
      const chat = await loadModel(model, signal, setDraft);
      const report = (message: string, update: Run) => {
        if (signal.aborted) return;
        // The last report can arrive after the investigation has returned.
        setStatus(update.status === "running" ? message : "");
        setDraft("");
        setRun(update);
      };
      await engine().investigate(design, objective, proxy(chat), proxy(report));
    });

  function correct([from, to]: [string, string]) {
    const corrected = design.replace(from, to);
    setDesign(corrected);
    check(corrected);
  }

  const untouched = specification === example.specification.trim() && module === example.module;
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
        {example === EXAMPLES[0] && <BreakIt />}
      </div>
      <div className="columns">
        <div className="pane">
          <div className="title">Design</div>
          <Editor
            label="Design"
            language="verilog"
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
                language="verilog"
                value={specification}
                onChange={edit(setSpecification)}
                line={violation?.path === "specification" ? violation.line : undefined}
              />
            )}
          </div>
          <div className="actions">
            <button type="submit" disabled={!module}>
              {status ? <Square /> : byModel ? <Search /> : <ShieldCheck />}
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
              <Prose text={status} />
            </span>
          </div>
          {byModel && !run && !status && (
            <p className="muted">
              The model is downloaded once and runs on your machine, which can take several minutes.
              Small models are often wrong. The engine has the last word.
            </p>
          )}
          {status && draft && <pre className="draft">{draft}</pre>}
          <div className={stale ? "stale" : ""} aria-live="polite">
            {problem && <p>{problem}</p>}
            {evidence && (
              <>
                {untouched && evidence.verdict === "counterexample" && (
                  <p className="challenge">
                    {example.violated}
                    {correction && design.includes(correction[0]) && (
                      <button type="button" className="plain" onClick={() => correct(correction)}>
                        <Lightbulb />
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
                  scene={module === example.module ? afterReset(example.scene) : undefined}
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

/** Leaves out the first cycle, in which the registers still hold arbitrary values. */
function afterReset(scene: Scene): Scene {
  return (values) =>
    scene(values).map(([name, picture]) => [name, values.started === "0" ? "–" : picture]);
}

/** Python reports an error with its traceback, of which the last line says what happened. */
function explain(error: unknown): string {
  const lines = String(error instanceof Error ? error.message : error)
    .trim()
    .split("\n");
  return (lines.at(-1) ?? "").replace(/^[\w.]+Error: /, "");
}
