import { Editor, type Language } from "./Editor";
import { EvidenceView } from "./EvidenceView";
import { Prose } from "./Prose";
import type { Property } from "./types";
import { VerdictLabel } from "./VerdictLabel";

const LANGUAGES: Record<string, Language> = {
  cbmc: "c",
  esbmc: "cpp",
  kani: "rust",
  verus: "rust",
  sby: "verilog",
};
const ORIGINS = {
  requested: "Requested",
  added: "Added",
  existing: "From the sources",
  narrowed: "Narrowed",
};

export function PropertyView({ property }: { property: Property }) {
  const { basis, target } = property;
  const attempts = property.attempts.map((attempt, index) => ({ ...attempt, number: index + 1 }));
  const decisive = attempts.findLast(({ evidence }) => evidence.verdict === property.verdict);
  return (
    <>
      <p>
        <Prose text={property.statement} />
      </p>
      <p className="muted">
        {ORIGINS[property.origin]} for <code>{target.symbol}</code> in <code>{target.path}</code>.{" "}
        {!basis.source && "Inferred intent. Please confirm."}
        {basis.source && basis.quote !== property.statement && (
          <>
            {basis.source} says “{basis.quote}”
          </>
        )}
      </p>
      {decisive && (
        <>
          <EvidenceView evidence={decisive.evidence} />
          {property.added_restrictions.length > 0 && (
            <>
              <h3>Violated without these restrictions</h3>
              <ul>
                {property.added_restrictions.map(({ condition }) => (
                  <li key={condition}>
                    <code>{condition}</code>
                  </li>
                ))}
              </ul>
            </>
          )}
          {property.earlier_violation && (
            <p>
              An earlier specification was violated: <Prose text={property.earlier_violation} /> The
              model replaced it, so compare the two.
            </p>
          )}
          {decisive.specification && (
            <details open>
              <summary>Specification by the model</summary>
              <Editor
                label="Specification by the model"
                language={LANGUAGES[decisive.engine]}
                value={decisive.specification}
              />
            </details>
          )}
        </>
      )}
      {(attempts.length > 1 || (!decisive && attempts.length > 0)) && (
        <details>
          <summary>All attempts</summary>
          <ol>
            {attempts.map(({ number, engine, specification, evidence, diagnosis }) => (
              <li key={number}>
                <VerdictLabel verdict={evidence.verdict} /> <Prose text={evidence.reason} />
                {diagnosis && (
                  <span className="muted">
                    {" "}
                    <Prose text={diagnosis} />
                  </span>
                )}
                <details>
                  <summary>Attempt {number} in full</summary>
                  {specification && (
                    <Editor
                      label={`Specification of attempt ${number}`}
                      language={LANGUAGES[engine]}
                      value={specification}
                    />
                  )}
                  <EvidenceView evidence={evidence} />
                </details>
              </li>
            ))}
          </ol>
        </details>
      )}
      {property.fix && (
        <details open>
          <summary>Proposed correction</summary>
          <p>
            <Prose text={property.fix.explanation} />
          </p>
          <Patch text={property.fix.patch} />
          <p>
            With this change: <VerdictLabel verdict={property.fix.evidence.verdict} />{" "}
            <Prose text={property.fix.evidence.reason} />
          </p>
          <details>
            <summary>Check of the correction in full</summary>
            <EvidenceView evidence={property.fix.evidence} />
          </details>
        </details>
      )}
    </>
  );
}

export function Patch({ text }: { text: string }) {
  const kinds: Record<string, string> = { "+": "added", "-": "removed" };
  return (
    <pre>
      {text
        .trimEnd()
        .split("\n")
        .map((line, index) => (
          // biome-ignore lint/suspicious/noArrayIndexKey: the lines never change their order
          <span key={index} className={kinds[line.charAt(0)]}>
            {`${line}\n`}
          </span>
        ))}
    </pre>
  );
}
