import { ArrowRight, Check, FileText, Package, Square } from "lucide-react";
import { type SubmitEvent, useEffect, useState } from "react";
import { PropertyView } from "../../shared/PropertyView";
import { Prose } from "../../shared/Prose";
import type { Property, Run, Verdict } from "../../shared/types";
import { LABELS, VerdictLabel } from "../../shared/VerdictLabel";
import { explain, type Project, request, send, useResource } from "./api";
import { FileField } from "./FileField";
import type { Files } from "./files";
import { start } from "./NewRun";
import { Link, navigate } from "./router";
import { StatusLabel, Tally } from "./Tally";

const ACTIVE = new Set(["queued", "running"]);

interface Event {
  sequence: number;
  at: string;
  message: string;
}

export function RunPage({ id }: { id: string }) {
  const { data: run, problem, reload } = useResource<Run>(`/runs/${id}`);
  const { data: projects } = useResource<Project[]>("/projects");
  const events = useEvents(id, reload);
  if (!run) return <p role="alert">{problem}</p>;
  const project = projects?.find((candidate) => candidate.id === run.project_id);
  const active = ACTIVE.has(run.status);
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
              onClick={() => request(`/runs/${id}/cancel`, { method: "POST" })}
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
      {run.properties.length > 0 && <Properties properties={run.properties} />}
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
function useEvents(id: string, changed: () => void): Event[] {
  const [events, setEvents] = useState<Event[]>([]);
  useEffect(() => {
    setEvents([]);
    const source = new EventSource(`/api/runs/${id}/events`);
    source.onmessage = ({ data }) => {
      const event: Event = JSON.parse(data);
      setEvents((known) =>
        known.some(({ sequence }) => sequence === event.sequence) ? known : [...known, event],
      );
      changed();
    };
    // The server closes the stream when the run ends. The browser would open it again.
    source.onerror = () => {
      source.close();
      changed();
    };
    return () => source.close();
  }, [id, changed]);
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

function Properties({ properties }: { properties: Property[] }) {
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
              <span className="muted">{property.status === "running" ? "Working" : "Waiting"}</span>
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
  return (
    <form
      className="answer"
      onSubmit={(event) => {
        event.preventDefault();
        onSave(answer);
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
    </form>
  );
}

function Continue({ run }: { run: Run }) {
  const [objective, setObjective] = useState("");
  const [sources, setSources] = useState<Files>(new Map());
  const [problem, setProblem] = useState("");

  async function submit(event: SubmitEvent) {
    event.preventDefault();
    try {
      const next = await start({ objective, sources, previous: run.id });
      setObjective("");
      setSources(new Map());
      navigate(`/runs/${next.id}`);
    } catch (error) {
      setProblem(explain(error));
    }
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
        <button type="submit">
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
