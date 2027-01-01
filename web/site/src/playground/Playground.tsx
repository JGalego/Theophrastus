import { proxy } from "comlink";
import {
  FileCheck,
  Hammer,
  Lightbulb,
  MessageSquareText,
  Search,
  ShieldCheck,
  Square,
} from "lucide-react";
import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import { Editor } from "../../../shared/Editor";
import { EvidenceView } from "../../../shared/EvidenceView";
import type { Scene } from "../../../shared/Trace";
import type { Evidence, Run } from "../../../shared/types";
import { url } from "../links";
import { Download } from "./Download";
import { ask, stopEngine } from "./engine";
import { EXAMPLES, type Example, slug } from "./examples";
import { isolate, resume } from "./isolation";
import { type Entry, Journal, record } from "./Journal";
import type { Progress } from "./llama";
import { ModelPicker } from "./ModelPicker";
import type { LocalModel } from "./models";
import { Picker } from "./Picker";
import { RunView } from "./RunView";

const MODULE = /^\s*module\s+(\w+)/gm;
/** A function has parameters and then a body. */
const FUNCTION = /\).*\{/s;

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
  const [model, setModel] = useState<LocalModel>();
  const example = EXAMPLES.find((candidate) => `#${slug(candidate)}` === hash) ?? EXAMPLES[0];
  return (
    <>
      <div className="question">
        <Picker chosen={example} />
        <span>{example.question}</span>
      </div>
      <Challenge key={example.name} example={example} model={model} onChooseModel={setModel} />
    </>
  );
}

type Recording = NonNullable<Example["recorded"]>;

interface Props {
  example: Example;
  model: LocalModel | undefined;
  onChooseModel: (model: LocalModel | undefined) => void;
}

function Challenge({ example, model, onChooseModel }: Props) {
  const { correction, file, language, recorded, sabotage, scene } = example;
  const [source, setSource] = useState(example.source.trim());
  const [specification, setSpecification] = useState(example.specification.trim());
  const [objective, setObjective] = useState(example.objective);
  const [byModel, setByModel] = useState(false);
  const [chosen, setChosen] = useState("");
  const [evidence, setEvidence] = useState<Evidence>();
  const [run, setRun] = useState<Run>();
  const [stale, setStale] = useState(false);
  const [status, setStatus] = useState("");
  const [progress, setProgress] = useState<Progress>();
  const [journal, setJournal] = useState<Entry[]>([]);
  /** How much of its instructions the model has read. */
  const [reading, setReading] = useState<Progress>();
  /** What the model is writing. */
  const [draft, setDraft] = useState("");
  const [problem, setProblem] = useState("");
  const task = useRef<AbortController>(undefined);

  const modules =
    language === "verilog"
      ? Array.from(source.matchAll(MODULE), ([, name]) => name as string)
      : undefined;
  const module = modules?.includes(chosen) ? chosen : modules?.[0];
  const violation = stale ? undefined : evidence?.counterexample?.location;
  const original = example.source.trim();
  const offered = correction ?? sabotage;
  /** The code after the correction or the sabotage that the example offers. */
  const altered = offered ? original.replace(...offered) : original;

  useEffect(() => {
    const written = resume(example.name);
    if (!written) return;
    setSource(written.source);
    setSpecification(written.specification);
    setByModel(true);
  }, [example.name]);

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
    setProgress(undefined);
    setJournal([]);
    setReading(undefined);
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
  async function perform(start: string, work: (signal: AbortSignal) => Promise<void>) {
    const controller = new AbortController();
    const { signal } = controller;
    task.current = controller;
    clear();
    setStatus(start);
    try {
      await work(signal);
    } catch (error) {
      if (!signal.aborted) setProblem(explain(error));
    }
    if (signal.aborted) return;
    task.current = undefined;
    setStatus("");
  }

  /** Starts loading what a check needs, which reports the problem if there is one. */
  function prepare() {
    if (!recorded) ask((engine) => engine.ready(file)).catch(() => {});
  }

  const check = (code: string) =>
    perform("Loading the engine", async (signal) => {
      await ask((engine) => engine.ready(file));
      if (!signal.aborted) setStatus("Checking");
      const result = await ask((engine) => engine.check(file, code, module, specification));
      if (!signal.aborted) setEvidence(result);
    });

  /** Shows what Kani said about `code`, which is only known of the code that was recorded. */
  function replay({ violated, proven }: Recording, code: string) {
    clear();
    if (code === original) setEvidence(violated);
    else if (code === altered) setEvidence(proven);
    else setProblem("Rust is not checked in the browser.");
  }

  const investigate = (model: LocalModel) =>
    perform("Loading the model", async (signal) => {
      const { loadModel } = await import("./llama");
      const arrive = (update: Progress) => {
        if (signal.aborted) return;
        setProgress(update);
        setStatus(update.loaded < update.total ? "Downloading the model" : "Loading the model");
      };
      const chat = await loadModel(model, signal, arrive, setReading, setDraft);
      const report = (message: string, update: Run) => {
        if (signal.aborted) return;
        // The last report can arrive after the investigation has returned.
        setStatus(update.status === "running" ? "Investigating" : "");
        setJournal((entries) => record(entries, message, update));
        setReading(undefined);
        setDraft("");
        setRun(update);
      };
      await ask((engine) =>
        engine.investigate(file, source, objective, model.name, proxy(chat), proxy(report)),
      );
    });

  function change([from, to]: [string, string]) {
    const changed = source.replace(from, to);
    setSource(changed);
    if (recorded) replay(recorded, changed);
    else check(changed);
  }

  const untouched = specification === example.specification.trim() && module === example.module;
  const passed = evidence?.verdict === "proven" || evidence?.verdict === "bounded_pass";
  /** The pictures tell the story of the example, which is not that of any other code. */
  const told = untouched && !stale && [original, altered].includes(source);
  /** Without a module or a function, there is nothing to investigate. */
  const empty = modules ? modules.length === 0 : byModel && !FUNCTION.test(source);

  return (
    <form
      onPointerEnter={prepare}
      onFocus={prepare}
      onSubmit={(event) => {
        event.preventDefault();
        if (status) stop();
        else if (byModel) model && investigate(model);
        else if (recorded) replay(recorded, source);
        else check(source);
      }}
    >
      <div className="columns">
        <div className="pane">
          <div className="title">{file}</div>
          <Editor
            label="Code"
            language={language}
            value={source}
            onChange={recorded ? undefined : edit(setSource)}
            line={violation?.path === file ? violation.line : undefined}
          />
        </div>
        <div className="side">
          <div className="pane">
            {recorded ? (
              <div className="title">
                <span>
                  <FileCheck />
                  Specification
                </span>
              </div>
            ) : (
              <fieldset className="title">
                <legend className="hidden">How to say what must hold</legend>
                <label>
                  <input
                    type="radio"
                    name="mode"
                    checked={!byModel}
                    onChange={() => setByModel(false)}
                  />
                  <FileCheck />
                  Specification
                </label>
                <label>
                  <input
                    type="radio"
                    name="mode"
                    checked={byModel}
                    onChange={() => {
                      setByModel(true);
                      isolate({ example: example.name, source, specification });
                    }}
                  />
                  <MessageSquareText />
                  Plain English
                </label>
              </fieldset>
            )}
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
                language={language}
                value={specification}
                onChange={recorded ? undefined : edit(setSpecification)}
                line={violation?.path === "specification" ? violation.line : undefined}
              />
            )}
          </div>
          {byModel && !status && <ModelPicker chosen={model} onChoose={onChooseModel} />}
          <div className="actions">
            <button type="submit" disabled={!status && (empty || (byModel && !model))}>
              {status ? <Square /> : byModel ? <Search /> : <ShieldCheck />}
              {status ? "Stop" : byModel ? "Investigate" : "Check"}
            </button>
            {modules && modules.length > 1 && !status && (
              <select
                aria-label="Module"
                value={module}
                onChange={(event) => edit(setChosen)(event.target.value)}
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
          {recorded && (
            <p className="muted">
              Kani does not run in a browser, so this result is a recording.{" "}
              <a href={url("docs/installation/")}>Install Theophrastus</a> to check your own Rust.
            </p>
          )}
          {byModel && !run && !status && (
            <p className="muted">
              The model is downloaded once and runs on your machine, which can take several minutes.
              Small models are often wrong. The engine has the last word.
            </p>
          )}
          {byModel && status && !run && <Download progress={progress} />}
          {status && run && (
            <Journal entries={journal} reading={reading} draft={draft} language={language} />
          )}
          <div className={stale ? "stale" : ""} aria-live="polite">
            {problem && <p>{problem}</p>}
            {evidence && (
              <>
                {untouched && evidence.verdict === "counterexample" && (
                  <p className="challenge">
                    {example.violated}
                    {correction && source.includes(correction[0]) && (
                      <button type="button" className="plain" onClick={() => change(correction)}>
                        <Lightbulb />
                        Show me
                      </button>
                    )}
                  </p>
                )}
                {untouched && !stale && passed && (
                  <p className="challenge">
                    {example.proven}
                    {sabotage && source.includes(sabotage[0]) && (
                      <button type="button" className="plain" onClick={() => change(sabotage)}>
                        <Hammer />
                        Break it
                      </button>
                    )}
                  </p>
                )}
                <EvidenceView
                  evidence={evidence}
                  scene={told && scene ? afterReset(scene) : undefined}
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
