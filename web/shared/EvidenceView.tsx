import { Prose } from "./Prose";
import { Picture, type Scene, Trace } from "./Trace";
import type { Counterexample, Evidence } from "./types";
import { Values } from "./Values";
import { VerdictLabel } from "./VerdictLabel";

/** An expression has operators between its names. */
const SENTENCE = /\w+ \w+ \w+/;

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
            {assumptions.map(({ condition, reason }) => (
              <li key={condition}>
                {SENTENCE.test(condition) ? condition : <code>{condition}</code>}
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
      {steps.length > 0 &&
        (clocked ? (
          <Trace steps={steps} scene={scene} />
        ) : (
          <>
            {scene && (
              <Picture
                scene={scene}
                values={Object.assign({}, ...steps.map((step) => step.values))}
              />
            )}
            <Values steps={steps} />
          </>
        ))}
      {replayed && <p>Running it with these values had the same result.</p>}
    </>
  );
}

/** Everything needed to repeat the check without this page. */
function Record({ evidence }: { evidence: Evidence }) {
  const files = Object.entries({ ...evidence.inputs, ...evidence.artifacts });
  const tools = Object.entries(evidence.tools).map((tool) => tool.join(" "));
  const { checks = [], coverage } = evidence;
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
      {coverage && (
        <p className="muted">
          Reached {coverage.reached} of {coverage.total} places.
          {coverage.unreached_lines.length > 0 &&
            ` Unreached lines: ${coverage.unreached_lines.join(", ")}.`}
        </p>
      )}
      {checks.length > 0 && (
        <ul className="checks">
          {checks.map(({ description, status, location }, index) => (
            // biome-ignore lint/suspicious/noArrayIndexKey: the checks never change their order
            <li key={index}>
              <code>{status}</code> {description}
              {location && (
                <span className="muted">
                  {" "}
                  {location.path}:{location.line}
                </span>
              )}
            </li>
          ))}
        </ul>
      )}
      {evidence.command && <pre>{evidence.command}</pre>}
      {evidence.log && <pre>{evidence.log.trim()}</pre>}
    </details>
  );
}
