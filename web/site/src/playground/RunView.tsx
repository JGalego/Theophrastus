import { PropertyView } from "../../../shared/PropertyView";
import { Prose } from "../../../shared/Prose";
import type { Property, Run } from "../../../shared/types";

const hasEvidence = ({ attempts }: Property) => attempts.length > 0;

export function RunView({ run }: { run: Run }) {
  return (
    <>
      {run.error && <p>{run.error}</p>}
      {run.properties.filter(hasEvidence).map((property) => (
        <article key={property.id}>
          <h2>
            <Prose text={property.title} />
          </h2>
          <PropertyView property={property} />
        </article>
      ))}
      {run.exclusions.map(({ subject, reason }) => (
        <p key={subject}>
          <strong>{subject}</strong> <Prose text={reason} />
        </p>
      ))}
    </>
  );
}
