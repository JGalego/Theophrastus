/** What a run found. It comes ahead of how the run found it. */

import { useLayoutEffect, useRef } from "react";
import { Patch } from "../../shared/PropertyView";
import { Prose } from "../../shared/Prose";
import type { Digest, Finding } from "../../shared/types";
import { Values } from "../../shared/Values";
import { LABELS, VerdictLabel } from "../../shared/VerdictLabel";
import { useResource } from "./api";

interface Props {
  id: string;
  /** Told where the answer is, once it is there to be read. */
  onShown?: (card: Element) => void;
}

export function Answer({ id, onShown }: Props) {
  const { data, problem } = useResource<Digest>(`/runs/${id}/digest`);
  const card = useRef<HTMLElement>(null);
  const loaded = data !== undefined;

  useLayoutEffect(() => {
    if (loaded && card.current) onShown?.(card.current);
  }, [loaded, onShown]);

  if (!data) return problem && <p role="alert">{problem}</p>;
  const { headline, verdict, findings } = data;
  const holds = (finding: Finding) =>
    finding.verdict === "proven" || finding.verdict === "bounded_pass";
  const problems = findings.filter((finding) => !holds(finding) && !finding.covered_by);
  const passes = findings.filter(holds);
  return (
    <section className="answer-card" aria-label="Answer" ref={card}>
      <h2>
        {verdict && `${LABELS[verdict].split(" ")[0]} `}
        {headline}
      </h2>
      {problems.map((finding) => (
        <Problem
          key={finding.id}
          finding={finding}
          also={findings.filter(({ covered_by }) => covered_by === finding.id)}
        />
      ))}
      {passes.length > 0 && (
        <ul className="passes">
          {passes.map((finding) => (
            <li key={finding.id}>
              <VerdictLabel verdict={finding.verdict ?? "proven"} /> <Prose text={finding.title} />
              {finding.conditions.length > 0 && (
                <span className="condition">
                  Only checked where{" "}
                  {finding.conditions.map((condition, number) => (
                    <span key={condition}>
                      {number > 0 && " and "}
                      <code>{condition}</code>
                    </span>
                  ))}
                </span>
              )}
              {finding.overruled && (
                <span className="condition">
                  An earlier check found a violation. The model then changed the specification.
                </span>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function Problem({ finding, also }: { finding: Finding; also: Finding[] }) {
  const { example, patched } = finding;
  const single = example.length === 1 && !example[0]?.label;
  return (
    <div className="finding">
      <h3>
        <Prose text={finding.title} />
      </h3>
      <p>
        {finding.verdict ? <VerdictLabel verdict={finding.verdict} /> : "Not verified."}{" "}
        <Prose text={finding.reason} />
      </p>
      {single && (
        <p className="fails">
          Fails with{" "}
          {Object.entries(example[0]?.values ?? {}).map(([name, value]) => (
            <code key={name}>
              {name} = {value}
            </code>
          ))}
        </p>
      )}
      {!single && example.length > 0 && <Values steps={example} />}
      {finding.replayed && <p className="muted">The compiled code did the same with them.</p>}
      {finding.explanation && (
        <p>
          <Prose text={finding.explanation} /> <span className="muted">(the model's words)</span>
        </p>
      )}
      {finding.patch && (
        <>
          <h4>Suggested fix</h4>
          <Patch text={finding.patch} />
          {patched && (
            <p>
              With the fix, the same check gives <VerdictLabel verdict={patched} />. Your files were
              not changed.
            </p>
          )}
        </>
      )}
      {also.length > 0 && (
        <p className="muted">
          The same fix also covers:{" "}
          {also.map(({ id, title }, number) => (
            <span key={id}>
              {number > 0 && "; "}
              <Prose text={title} />
            </span>
          ))}
        </p>
      )}
    </div>
  );
}
