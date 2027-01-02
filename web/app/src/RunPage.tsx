import { ArrowRight, Check, FileText, Package, RotateCw } from "lucide-react";
import { type SubmitEvent, useEffect, useRef, useState } from "react";
import { PropertyView } from "../../shared/PropertyView";
import { Prose } from "../../shared/Prose";
import type { Exchange, Property, Run, Verdict } from "../../shared/types";
import { LABELS, VerdictLabel } from "../../shared/VerdictLabel";
import { Answer } from "./Answer";
import { type Project, send, useAction, useResource } from "./api";
import { FileField } from "./FileField";
import type { Files } from "./files";
import { useStickingToEnd } from "./follow";
import { ModelLog } from "./ModelLog";
import { start } from "./NewRun";
import { type Event, Progress, Working } from "./Progress";
import { Link, navigate } from "./router";
import { Share } from "./Share";
import { StatusLabel, Tally } from "./Tally";

const ACTIVE = new Set(["queued", "running"]);
const RETRY = 3000;
/** What to say about a property that has no verdict to show. */
const UNDECIDED = { pending: "Waiting", running: "Working", done: "Not verified" };

export function RunPage({ id }: { id: string }) {
  const { data: run, problem, reload } = useResource<Run>(`/runs/${id}`);
  const { data: projects } = useResource<Project[]>("/projects");
  const active = run !== undefined && ACTIVE.has(run.status);
  const events = useEvents(id, active, reload);
  const exchanges = useExchanges(id, events.length, run?.status, active);
  const { show } = useStickingToEnd(active);
  if (!run) return problem && <p role="alert">{problem}</p>;
  const project = projects?.find((candidate) => candidate.id === run.project_id);
  return (
    <>
      <div className="summary">
        <p className="muted">
          <Link href="/projects">{project?.name ?? "Projects"}</Link>
        </p>
        <h1>{run.objective}</h1>
        <div className="actions">
          <StatusLabel status={run.status} />
          <Tally verdicts={count(run.properties)} />
          {!active && (
            <>
              <a
                className="button plain"
                href={`/api/runs/${id}/report.md`}
                download={`report-${id}.md`}
              >
                <FileText />
                Report
              </a>
              <a className="button plain" href={`/api/runs/${id}/bundle.zip`} download>
                <Package />
                Evidence
              </a>
            </>
          )}
          <Share id={id} />
        </div>
      </div>
      {problem && <p role="alert">{problem}</p>}
      {run.error && <p role="alert">{run.error}</p>}
      {!active && run.properties.length > 0 && <Answer id={id} onShown={show} />}
      {!active && run.questions.length > 0 && (
        <Questions
          run={run}
          active={active}
          onChange={reload}
          onVerify={async () => {
            const { objective } = run;
            const next = await start({ objective, sources: new Map(), previous: id });
            navigate(`/runs/${next.id}`);
          }}
        />
      )}
      {!active && run.properties.length > 0 && (
        <Properties properties={run.properties} active={active} />
      )}
      <Progress events={events} running={active} properties={run.properties} />
      <ModelLog
        exchanges={exchanges.data?.filter(({ question }) => !question) ?? []}
        events={events}
        running={active}
      />
      {/* Nothing comes below what is being written, so that the end of the page shows it. */}
      {active && <Working id={id} latest={events.at(-1)} />}
      {!active && run.understanding && (
        <section>
          <h2>The model's summary</h2>
          <p>
            <Prose text={run.understanding} />
          </p>
        </section>
      )}
      {!active && run.exclusions.length > 0 && (
        <section>
          <h2>Not verified</h2>
          <ul>
            {run.exclusions.map(({ subject, reason }) => (
              <li key={subject}>
                <strong>{subject}</strong>{" "}
                <span className="muted">
                  <Prose text={reason} />
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}
      {!active && <Continue run={run} />}
    </>
  );
}

/** Loads the model's calls again whenever the run has moved on, and often while one is made. */
export function useExchanges(id: string, progress: number, status?: string, live = false) {
  const exchanges = useResource<Exchange[]>(`/runs/${id}/exchanges`);
  const { reload } = exchanges;
  // biome-ignore lint/correctness/useExhaustiveDependencies: these say that there is news
  useEffect(() => {
    reload();
  }, [progress, status, reload]);
  useEffect(() => {
    if (!live) return;
    const timer = setInterval(reload, 700);
    return () => clearInterval(timer);
  }, [live, reload]);
  return exchanges;
}

/** Follows the progress of a run and calls `changed` whenever there is something new. */
export function useEvents(id: string, active: boolean, changed: () => void): Event[] {
  const [events, setEvents] = useState<Event[]>([]);
  const [open, setOpen] = useState(true);
  const last = useRef(0);

  useEffect(() => {
    if (!open) return;
    const source = new EventSource(`/api/runs/${id}/events?after=${last.current}`);
    source.onopen = changed;
    source.onmessage = ({ data }) => {
      const event: Event = JSON.parse(data);
      last.current = event.sequence;
      setEvents((known) => [...known, event]);
      changed();
    };
    // The server closes the stream when the run ends. The browser would ask for it again.
    source.onerror = () => {
      source.close();
      setOpen(false);
      changed();
    };
    return () => source.close();
  }, [id, changed, open]);

  // A stream that ended before the run did was interrupted.
  useEffect(() => {
    if (open || !active) return;
    const timer = setTimeout(() => setOpen(true), RETRY);
    return () => clearTimeout(timer);
  }, [open, active]);

  return events;
}

interface PropertiesProps {
  properties: Property[];
  active: boolean;
}

export function Properties({ properties, active }: PropertiesProps) {
  const [only, setOnly] = useState<Verdict>();
  const verdicts = (Object.keys(LABELS) as Verdict[]).filter((verdict) =>
    properties.some((property) => property.verdict === verdict),
  );
  const shown = only ? properties.filter(({ verdict }) => verdict === only) : properties;
  return (
    <section>
      <h2>Evidence</h2>
      {verdicts.length > 1 && (
        <fieldset className="filter">
          <legend className="hidden">Show only</legend>
          {verdicts.map((verdict) => (
            <label key={verdict}>
              <input
                type="checkbox"
                checked={only === verdict}
                onChange={(event) => setOnly(event.target.checked ? verdict : undefined)}
              />
              <VerdictLabel verdict={verdict} />
            </label>
          ))}
        </fieldset>
      )}
      {shown.map((property) => (
        <details key={property.id} className="property">
          <summary>
            {property.verdict && property.status === "done" ? (
              <VerdictLabel verdict={property.verdict} />
            ) : (
              <span className="muted">{active ? UNDECIDED[property.status] : UNDECIDED.done}</span>
            )}
            <span>
              <Prose text={property.title} />
            </span>
            <code>{property.target.symbol}</code>
          </summary>
          <article>
            <PropertyView property={property} />
          </article>
        </details>
      ))}
    </section>
  );
}

interface QuestionsProps {
  run: Run;
  active: boolean;
  onChange: () => void;
  /** Starts a run that reads the answers. Left out where no run can follow this one. */
  onVerify?: () => Promise<unknown>;
}

export function Questions({ run, active, onChange, onVerify }: QuestionsProps) {
  const verifying = useAction();
  const answered = run.questions.some(({ answer }) => answer);
  return (
    <section>
      <h2>Questions</h2>
      <ul className="questions">
        {run.questions.map(({ question, assumption, answer }, number) => (
          <li key={question}>
            <p>
              <Prose text={question} />
            </p>
            <p className="muted">
              Assumed: <Prose text={assumption} />
            </p>
            {!active && (
              <AnswerForm
                question={question}
                known={answer}
                onSave={async (text) => {
                  await send("PUT", `/runs/${run.id}/questions/${number}`, { answer: text });
                  onChange();
                }}
              />
            )}
          </li>
        ))}
      </ul>
      {!active && answered && onVerify && (
        <>
          <p className="muted">Your answers count from the next run.</p>
          <button
            type="button"
            className="plain"
            disabled={verifying.busy}
            onClick={() => verifying.act(onVerify)}
          >
            <RotateCw />
            Verify again with them
          </button>
          {verifying.problem && <p role="alert">{verifying.problem}</p>}
        </>
      )}
    </section>
  );
}

interface AnswerFormProps {
  question: string;
  known: string;
  onSave: (answer: string) => Promise<void>;
}

function AnswerForm({ question, known, onSave }: AnswerFormProps) {
  const [answer, setAnswer] = useState(known);
  const { problem, act } = useAction();
  return (
    <form
      className="answer"
      onSubmit={(event) => {
        event.preventDefault();
        act(() => onSave(answer));
      }}
    >
      <input
        aria-label={`Answer to: ${question}`}
        placeholder="Your answer"
        required
        value={answer}
        onChange={(event) => setAnswer(event.target.value)}
      />
      <button type="submit" className="plain" disabled={answer === known}>
        <Check />
        {known && answer === known ? "Saved" : "Save"}
      </button>
      {problem && <p role="alert">{problem}</p>}
    </form>
  );
}

function Continue({ run }: { run: Run }) {
  const [objective, setObjective] = useState("");
  const [sources, setSources] = useState<Files>(new Map());
  const { busy, problem, act } = useAction();

  function submit(event: SubmitEvent) {
    event.preventDefault();
    act(async () => {
      const next = await start({ objective, sources, previous: run.id });
      navigate(`/runs/${next.id}`);
    });
  }

  return (
    <section>
      <h2>Continue</h2>
      <form onSubmit={submit}>
        <textarea
          aria-label="Next objective"
          rows={2}
          required
          placeholder="Verify this again with my answers."
          value={objective}
          onChange={(event) => setObjective(event.target.value)}
        />
        <FileField
          label="Changed code"
          hint="Empty keeps the same code"
          files={sources}
          onChange={setSources}
          folders
        />
        <button type="submit" disabled={busy}>
          <ArrowRight />
          Continue
        </button>
        {problem && <p role="alert">{problem}</p>}
      </form>
    </section>
  );
}

function count(properties: Property[]): Partial<Record<Verdict, number>> {
  const counts: Partial<Record<Verdict, number>> = {};
  for (const { verdict, status } of properties) {
    if (verdict && status === "done") counts[verdict] = (counts[verdict] ?? 0) + 1;
  }
  return counts;
}
