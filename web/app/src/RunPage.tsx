import { ArrowRight, Check, FileText, Package, Square } from "lucide-react";
import { type SubmitEvent, useEffect, useRef, useState } from "react";
import { PropertyView } from "../../shared/PropertyView";
import { Prose } from "../../shared/Prose";
import type { Property, Run, Verdict } from "../../shared/types";
import { LABELS, VerdictLabel } from "../../shared/VerdictLabel";
import { type Project, request, send, useAction, useResource } from "./api";
import { FileField } from "./FileField";
import type { Files } from "./files";
import { start } from "./NewRun";
import { Link, navigate } from "./router";
import { StatusLabel, Tally } from "./Tally";

const ACTIVE = new Set(["queued", "running"]);
const RETRY = 3000;
/** What to say about a property that has no verdict to show. */
const UNDECIDED = { pending: "Waiting", running: "Working", done: "Not verified" };

interface Event {
  sequence: number;
  at: string;
  message: string;
}

export function RunPage({ id }: { id: string }) {
  const { data: run, problem, reload } = useResource<Run>(`/runs/${id}`);
  const { data: projects } = useResource<Project[]>("/projects");
  const active = run !== undefined && ACTIVE.has(run.status);
  const events = useEvents(id, active, reload);
  const stopping = useAction();
  if (!run) return problem && <p role="alert">{problem}</p>;
  const project = projects?.find((candidate) => candidate.id === run.project_id);
  const failure = stopping.problem || problem;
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
          {active ? (
            <button
              type="button"
              className="plain"
              disabled={stopping.busy}
              onClick={() => stopping.act(() => request(`/runs/${id}/cancel`, { method: "POST" }))}
            >
              <Square />
              Stop
            </button>
          ) : (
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
        </div>
      </div>
      {failure && <p role="alert">{failure}</p>}
      {run.error && <p role="alert">{run.error}</p>}
      <Progress events={events} active={active} />
      {run.understanding && (
        <section>
          <h2>What the code does</h2>
          <p>
            <Prose text={run.understanding} />
          </p>
          <p className="muted">Written by the model.</p>
        </section>
      )}
      {run.properties.length > 0 && <Properties properties={run.properties} active={active} />}
      {run.questions.length > 0 && <Questions run={run} active={active} onChange={reload} />}
      {run.exclusions.length > 0 && (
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

/** Follows the progress of a run and calls `changed` whenever there is something new. */
function useEvents(id: string, active: boolean, changed: () => void): Event[] {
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

function Progress({ events, active }: { events: Event[]; active: boolean }) {
  const latest = events.at(-1);
  if (!latest) return null;
  return (
    <details className="progress">
      <summary>
        <span role="status">
          <Prose text={active ? latest.message : "Progress"} />
        </span>
      </summary>
      <ol>
        {events.map(({ sequence, at, message }) => (
          <li key={sequence}>
            <time dateTime={at} className="muted">
              {new Date(at).toLocaleTimeString()}
            </time>{" "}
            <Prose text={message} />
          </li>
        ))}
      </ol>
    </details>
  );
}

function Properties({ properties, active }: { properties: Property[]; active: boolean }) {
  const [only, setOnly] = useState<Verdict>();
  const verdicts = (Object.keys(LABELS) as Verdict[]).filter((verdict) =>
    properties.some((property) => property.verdict === verdict),
  );
  const shown = only ? properties.filter(({ verdict }) => verdict === only) : properties;
  return (
    <section>
      <h2>Properties</h2>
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
        <details key={property.id} className="property" open={properties.length === 1}>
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

function Questions({ run, active, onChange }: { run: Run; active: boolean; onChange: () => void }) {
  return (
    <section>
      <h2>Questions</h2>
      <p>Your intent was unclear here. The run went on with an assumption.</p>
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
              <Answer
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
    </section>
  );
}

interface AnswerProps {
  question: string;
  known: string;
  onSave: (answer: string) => Promise<void>;
}

function Answer({ question, known, onSave }: AnswerProps) {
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
      <p>The next run knows these results and your answers.</p>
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
          hint="Leave this empty to use the same code again."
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
