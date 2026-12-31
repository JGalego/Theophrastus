import { PropertyView } from "../../../shared/PropertyView";
import type { Run } from "../../../shared/types";

export function RunView({ run }: { run: Run }) {
  return (
    <>
      {run.error && <p>{run.error}</p>}
      {run.properties.map((property) => (
        <article key={property.id}>
          <h2>{property.title}</h2>
          <PropertyView property={property} />
        </article>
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
