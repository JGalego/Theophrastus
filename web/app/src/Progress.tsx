/** What a run has done so far, step by step and grouped by property. */

import { Square } from "lucide-react";
import { Prose } from "../../shared/Prose";
import type { Property, Verdict } from "../../shared/types";
import { LABELS, VerdictLabel } from "../../shared/VerdictLabel";
import { request, useAction } from "./api";
import { Elapsed } from "./Elapsed";

export interface Event {
  sequence: number;
  at: string;
  message: string;
  property_id?: string | null;
}

/** Longer messages are explanations, of which the first sentence is shown. */
const SHORT = 160;

interface Group {
  property: string;
  steps: { event: Event; seconds: number }[];
}

/** Puts the steps of one property together and times each by the start of the next. */
function grouped(events: Event[]): Group[] {
  const groups: Group[] = [];
  events.forEach((event, index) => {
    const next = events[index + 1];
    const seconds = next ? (Date.parse(next.at) - Date.parse(event.at)) / 1000 : 0;
    const property = event.property_id ?? "";
    let group = groups.at(-1);
    if (group?.property !== property) {
      group = { property, steps: [] };
      groups.push(group);
    }
    group.steps.push({ event, seconds });
  });
  return groups;
}

interface ProgressProps {
  events: Event[];
  /** Every step is open while the run goes on. Afterwards each property is one line. */
  running: boolean;
  properties: Property[];
}

export function Progress({ events, running, properties }: ProgressProps) {
  if (events.length === 0) return null;
  return (
    <details className="progress" open>
      <summary>Progress</summary>
      {grouped(events).map(({ property, steps }) => {
        const found = properties.find(({ id }) => id === property);
        const list = (
          <ol>
            {steps.map(({ event, seconds }) => (
              <li key={event.sequence} title={new Date(event.at).toLocaleTimeString()}>
                <div>
                  <Message text={event.message} title={found?.title} />
                </div>
                {seconds >= 1 && <span className="muted took">{Math.round(seconds)} s</span>}
              </li>
            ))}
          </ol>
        );
        return (
          <section key={steps[0]?.event.sequence}>
            {found ? (
              <details open={running}>
                <summary>
                  {found.verdict && !running && (
                    <>
                      <span aria-hidden="true">{LABELS[found.verdict].split(" ")[0]}</span>{" "}
                    </>
                  )}
                  <Prose text={found.title} />
                </summary>
                {list}
              </details>
            ) : (
              list
            )}
          </section>
        );
      })}
    </details>
  );
}

/** What is happening right now, with the means to stop it. It goes at the very end of a run. */
export function Working({ id, latest }: { id: string; latest?: Event }) {
  const { busy, problem, act } = useAction();
  return (
    <div className="actions">
      <span role="status" className="running">
        <Prose text={latest?.message ?? "Queued."} />
      </span>
      {latest && <Elapsed since={latest.at} />}
      <button
        type="button"
        className="plain"
        disabled={busy}
        onClick={() => act(() => request(`/runs/${id}/cancel`, { method: "POST" }))}
      >
        <Square />
        Stop
      </button>
      {problem && <p role="alert">{problem}</p>}
    </div>
  );
}

function Message({ text, title }: { text: string; title?: string }) {
  // The last step of a property repeats its title before the verdict.
  if (title && text.startsWith(`${title}: `)) {
    const verdict = text.slice(title.length + 2, -1).replaceAll(" ", "_");
    if (verdict in LABELS) return <VerdictLabel verdict={verdict as Verdict} />;
  }
  if (text.length <= SHORT) return <Prose text={text} />;
  const sentence = text.indexOf(". ") + 1;
  const end = sentence > 0 && sentence <= SHORT ? sentence : text.lastIndexOf(" ", SHORT);
  return (
    <details className="long">
      <summary>
        <Prose text={`${text.slice(0, end)} …`} />
      </summary>
      <Prose text={text.slice(end).trim()} />
    </details>
  );
}
