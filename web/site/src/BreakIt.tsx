import { useState } from "react";
import { VerdictLabel } from "../../shared/VerdictLabel";
import { url } from "./links";

const LIMIT = 2 ** 31;
/** The inputs CBMC finds for the function shown on the page. */
const FOUND: [number, number] = [-2147483648, -2147483647];

/** Computes what the compiled C function returns. Its sum has 32 bits. */
const average = (first: number, second: number) => Math.trunc(((first + second) | 0) / 2);

export function BreakIt() {
  const [[first, second], setInputs] = useState<[number, number]>([4, 8]);
  const [asked, setAsked] = useState(false);
  const result = average(first, second);
  const broken = result < Math.min(first, second) || result > Math.max(first, second);

  return (
    <div className="attempt">
      <p className="call">
        <code>average(</code>
        <Input
          label="First number"
          value={first}
          onChange={(value) => setInputs([value, second])}
        />
        <code>,</code>
        <Input
          label="Second number"
          value={second}
          onChange={(value) => setInputs([first, value])}
        />
        <code>)</code>
      </p>
      <output className={broken ? "broken" : ""}>
        <code>= {result}</code>
        <span>{broken ? "That is not between them." : "Fine so far."}</span>
      </output>
      {asked ? (
        <p>
          <VerdictLabel verdict="counterexample" /> The sum overflows. Binary searches had the same
          bug for decades. <a href={`${url("playground/")}#binary-search`}>Can you fix one?</a>
        </p>
      ) : (
        <button
          type="button"
          onClick={() => {
            setInputs(FOUND);
            setAsked(true);
          }}
        >
          Ask the engine
        </button>
      )}
    </div>
  );
}

interface InputProps {
  label: string;
  value: number;
  onChange: (value: number) => void;
}

function Input({ label, value, onChange }: InputProps) {
  return (
    <input
      type="number"
      aria-label={label}
      value={value}
      onChange={({ target }) =>
        onChange(Math.max(-LIMIT, Math.min(LIMIT - 1, Math.trunc(target.valueAsNumber || 0))))
      }
    />
  );
}
