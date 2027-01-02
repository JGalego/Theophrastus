/** Everything the model was told, thought and said. Nothing of it is a verdict. */

import type { ReactNode } from "react";
import { Prose } from "../../shared/Prose";
import type { Exchange } from "../../shared/types";
import { Elapsed } from "./Elapsed";
import { useFollowing } from "./follow";
import type { Event } from "./Progress";

/** The step of the run that a call was made for. */
function purpose({ at }: Exchange, events: Event[]): string {
  const before = events.filter((event) => Date.parse(event.at) <= Date.parse(at));
  return before.at(-1)?.message ?? "A call to the model.";
}

interface ModelLogProps {
  exchanges: Exchange[];
  events?: Event[];
  /** While a run goes on, its last call stays in view, so that the page does not jump. */
  running?: boolean;
}

export function ModelLog({ exchanges, events = [], running = false }: ModelLogProps) {
  const finished = exchanges.filter(({ done }) => done);
  const writing = exchanges.find(({ done }) => !done);
  const shown = writing ?? (running ? exchanges.at(-1) : undefined);
  // Not every model sends its thinking, so the label does not promise it.
  const thought = finished.some(({ thinking }) => thinking);
  return (
    <>
      {finished.length > 0 && (
        <details className="model-log">
          <summary>
            {thought ? "Model thinking and replies" : "Model replies (no thinking was sent)"}
          </summary>
          <ol>
            {finished.map((exchange) => (
              <li key={exchange.sequence}>
                <p>
                  <strong>
                    <Prose text={purpose(exchange, events)} />
                  </strong>
                  <br />
                  <span className="muted">
                    {exchange.model}, {exchange.tokens.toLocaleString()} tokens,{" "}
                    {exchange.seconds.toFixed(1)} s
                  </span>
                </p>
                <Thought text={exchange.thinking} />
                <details>
                  <summary>Reply</summary>
                  <Reply text={exchange.reply} />
                </details>
                <details>
                  <summary>Prompt</summary>
                  <pre>{exchange.prompt}</pre>
                </details>
              </li>
            ))}
          </ol>
        </details>
      )}
      {shown && <Writing exchange={shown} />}
    </>
  );
}

/** One box of a fixed height for a call, whatever arrives in it. */
export function Writing({ exchange }: { exchange: Exchange }) {
  const { at, tokens, limit, thinking, reply, prompt, done, model } = exchange;
  const box = useFollowing<HTMLDivElement>(thinking.length + reply.length);
  const count = tokens.toLocaleString();
  return (
    <section className="writing" aria-label="The model is writing">
      <p className="muted">
        {done && `${model} wrote ${count} tokens`}
        {!done && tokens === 0 && `Waiting for ${model}`}
        {!done && tokens > 0 && `${model}, ${count} of at most ${limit.toLocaleString()} tokens`}
        {!done && <Elapsed since={at} />}
      </p>
      <div className="stream" {...box}>
        {thinking && (
          <>
            <h3>Thinking</h3>
            <pre>{thinking}</pre>
          </>
        )}
        {reply && (
          <>
            <h3>Reply</h3>
            {done ? <Reply text={reply} /> : <pre>{reply}</pre>}
          </>
        )}
      </div>
      <details>
        <summary>Prompt</summary>
        <pre>{prompt}</pre>
      </details>
    </section>
  );
}

/** Returns the object or list that a reply holds, if it holds nothing else. */
function structured(text: string): object | undefined {
  const inner = /^\s*```\w*\n([\s\S]*?)\n```\s*$/.exec(text)?.[1] ?? text;
  try {
    const value: unknown = JSON.parse(inner);
    return typeof value === "object" && value !== null ? value : undefined;
  } catch {
    return undefined;
  }
}

/** A reply in a form is laid out for reading. The text as it was sent stays available. */
function Reply({ text }: { text: string }) {
  const value = structured(text);
  if (!value) return <pre>{text}</pre>;
  return (
    <div className="form">
      <Value value={value} />
      <details>
        <summary>As sent</summary>
        <pre>{text}</pre>
      </details>
    </div>
  );
}

function Value({ value }: { value: unknown }): ReactNode {
  if (value === null || value === "" || (Array.isArray(value) && value.length === 0)) {
    return <span className="muted">None</span>;
  }
  if (typeof value === "boolean") return value ? "Yes" : "No";
  if (Array.isArray(value)) {
    return (
      <ul>
        {value.map((item, index) => (
          // biome-ignore lint/suspicious/noArrayIndexKey: the items never change their order
          <li key={index}>
            <Value value={item} />
          </li>
        ))}
      </ul>
    );
  }
  if (typeof value === "object") {
    return (
      <dl>
        {Object.entries(value).map(([name, item]) => (
          <div key={name}>
            <dt>{name.charAt(0).toUpperCase() + name.slice(1).replaceAll("_", " ")}</dt>
            <dd>
              <Value value={item} />
            </dd>
          </div>
        ))}
      </dl>
    );
  }
  return <Prose text={String(value)} />;
}

export function Thought({ text }: { text: string }) {
  if (!text) return <p className="muted">The model returned no thinking.</p>;
  return (
    <details>
      <summary>Thinking</summary>
      <pre>{text}</pre>
    </details>
  );
}
