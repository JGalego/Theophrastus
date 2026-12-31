import { useState } from "react";

/** Lets the visitor look for a counterexample by hand. Computes what the average design does. */
export function BreakIt() {
  const [first, setFirst] = useState(4);
  const [second, setSecond] = useState(8);
  const result = ((first + second) & 255) >> 1;
  const broken = result < Math.min(first, second) || result > Math.max(first, second);

  return (
    <p className="break-it">
      <span>average(</span>
      <Input label="First number" value={first} onChange={setFirst} />
      <span>,</span>
      <Input label="Second number" value={second} onChange={setSecond} />
      <span>) =</span>
      <output className={broken ? "broken" : ""}>
        {result} {broken ? "You broke it!" : "Fine so far."}
      </output>
    </p>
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
      min={0}
      max={255}
      value={value}
      onChange={({ target }) =>
        onChange(Math.max(0, Math.min(255, Math.trunc(target.valueAsNumber || 0))))
      }
    />
  );
}
