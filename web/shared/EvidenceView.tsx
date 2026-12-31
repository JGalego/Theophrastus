import { type Scene, Trace } from "./Trace";
import type { Counterexample, Evidence } from "./types";
import { Values } from "./Values";
import { VerdictLabel } from "./VerdictLabel";

interface Props {
  evidence: Evidence;
  scene?: Scene;
}

export function EvidenceView({ evidence, scene }: Props) {
  const { assumptions, counterexample, limitations } = evidence;
  return (
    <div className="evidence">
      <p className="outcome">
        <VerdictLabel verdict={evidence.verdict} /> <Prose text={evidence.reason} />
      </p>
      {counterexample && <Violation counterexample={counterexample} scene={scene} />}
      {assumptions.length > 0 && (
        <>
          <h3>This depends on</h3>
          <ul>
            {assumptions.map(({ kind, condition, reason }) => (
              <li key={condition}>
                {kind === "precondition" ? <code>{condition}</code> : condition}
                {reason && <span className="muted"> {reason}</span>}
              </li>
            ))}
          </ul>
        </>
      )}
      {limitations.length > 0 && (
        <>
          <h3>Limits of this result</h3>
          <ul>
            {limitations.map((limitation) => (
              <li key={limitation}>
                <Prose text={limitation} />
              </li>
            ))}
          </ul>
        </>
      )}
      <Record evidence={evidence} />
    </div>
  );
}

function Violation({ counterexample, scene }: { counterexample: Counterexample; scene?: Scene }) {
  const { steps, replayed } = counterexample;
  const clocked = steps.every(({ label }) => label.startsWith("Cycle "));
  return (
    <>
      {clocked ? <Trace steps={steps} scene={scene} /> : <Values steps={steps} />}
      {replayed && <p>Running it with these values had the same result.</p>}
    </>
  );
}

/** Everything needed to repeat the check without this page. */
function Record({ evidence }: { evidence: Evidence }) {
  const files = Object.entries({ ...evidence.inputs, ...evidence.artifacts });
  const tools = Object.entries(evidence.tools).map((tool) => tool.join(" "));
  return (
    <details open={evidence.verdict === "error"}>
      <summary>Evidence</summary>
      <p className="muted">
        {[...tools, `${evidence.seconds.toFixed(1)} s`].join(", ")}
        {files.map(([name, content]) => (
          <a key={name} href={`data:text/plain,${encodeURIComponent(content)}`} download={name}>
            {name}
          </a>
        ))}
      </p>
      {evidence.command && <pre>{evidence.command}</pre>}
      {evidence.log && <pre>{evidence.log.trim()}</pre>}
    </details>
  );
}

/** Text in which backticks mark code. */
function Prose({ text }: { text: string }) {
  return text.split("`").map((part, index) =>
    // biome-ignore lint/suspicious/noArrayIndexKey: the parts never change their order
    index % 2 ? <code key={index}>{part}</code> : part,
  );
}
