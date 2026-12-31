import type { Step } from "./types";

/** Lists what the variables of a program held on the way to a violation. */
export function Values({ steps }: { steps: Step[] }) {
  return (
    <table className="values">
      <tbody>
        {steps.map(({ label, values }, index) => (
          // biome-ignore lint/suspicious/noArrayIndexKey: a loop visits the same place repeatedly
          <tr key={index}>
            <th scope="row">{label}</th>
            <td>
              {Object.entries(values).map(([name, value]) => (
                <code key={name}>
                  {name} = {value}
                </code>
              ))}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
