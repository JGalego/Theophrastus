import { EvidenceView } from "../../../shared/EvidenceView";
import type { Property, Run } from "../../../shared/types";
import { VerdictLabel } from "../../../shared/VerdictLabel";

export function RunView({ run }: { run: Run }) {
  return (
    <>
      {run.error && <p>{run.error}</p>}
      {run.properties.map((property) => (
        <PropertyView key={property.id} property={property} />
      ))}
      {run.questions.length > 0 && (
        <>
          <h3>Assumed for now</h3>
          <ul>
            {run.questions.map(({ question, assumption }) => (
              <li key={question}>
                {question} <span className="muted">{assumption}</span>
              </li>
            ))}
          </ul>
        </>
      )}
    </>
  );
}

function PropertyView({ property }: { property: Property }) {
  const attempts = property.attempts.map((attempt, index) => ({ ...attempt, number: index + 1 }));
  const decisive = attempts.findLast(({ evidence }) => evidence.verdict === property.verdict);
  return (
    <article>
      <h2>{property.title}</h2>
      <p>{property.statement}</p>
      {decisive && (
        <>
          <EvidenceView evidence={decisive.evidence} />
          <details>
            <summary>Specification by the model</summary>
            <pre>{decisive.specification}</pre>
          </details>
        </>
      )}
      {attempts.length > 1 && (
        <details>
          <summary>All attempts</summary>
          <ol>
            {attempts.map(({ number, evidence, diagnosis }) => (
              <li key={number}>
                <VerdictLabel verdict={evidence.verdict} /> {evidence.reason}
                {diagnosis && <span className="muted"> {diagnosis}</span>}
              </li>
            ))}
          </ol>
        </details>
      )}
      {property.fix && (
        <details open>
          <summary>Proposed correction</summary>
          <p>{property.fix.explanation}</p>
          <pre>{property.fix.patch}</pre>
          <p>
            With this change: <VerdictLabel verdict={property.fix.evidence.verdict} />{" "}
            {property.fix.evidence.reason}
          </p>
        </details>
      )}
    </article>
  );
}
