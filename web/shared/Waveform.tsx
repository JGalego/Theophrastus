import type { Step } from "./types";
import { Values } from "./Values";

const CELL = 44;
const ROW = 34;
const HIGH = 8;
const LOW = 26;

interface Props {
  steps: Step[];
  /** The cycle to highlight. */
  cycle: number;
  onSelect: (cycle: number) => void;
}

/** Draws a trace of a hardware design. The last cycle is the one that violates the property. */
export function Waveform({ steps, cycle: selected, onSelect }: Props) {
  const names = [...new Set(steps.flatMap((step) => Object.keys(step.values)))];
  const labels = 24 + 8 * Math.max(...names.map((name) => name.length));
  const width = labels + CELL * steps.length;
  const height = ROW * (names.length + 1);
  return (
    <div className="waveform">
      {/* biome-ignore lint/a11y/useKeyWithClickEvents: the slider does the same with the keyboard */}
      <svg
        width={width}
        height={height}
        role="img"
        aria-label="Waveform"
        onClick={({ clientX, currentTarget }) => {
          const x = clientX - currentTarget.getBoundingClientRect().left - labels;
          if (x > 0) onSelect(Math.min(steps.length - 1, Math.floor(x / CELL)));
        }}
      >
        <rect
          className={selected === steps.length - 1 ? "violation" : "selected"}
          x={labels + CELL * selected}
          width={CELL}
          height={height}
          rx="4"
        />
        <g transform={`translate(${labels} 0)`}>
          {steps.map((step, cycle) => (
            <text key={step.label} className="cycle" x={CELL * (cycle + 0.5)} y="22">
              {cycle}
            </text>
          ))}
        </g>
        {names.map((name, row) => (
          <g key={name} transform={`translate(0 ${ROW * (row + 1)})`}>
            <text y="22">{name}</text>
            <g transform={`translate(${labels} 0)`}>
              <Signal values={steps.map((step) => step.values[name] ?? "")} />
            </g>
          </g>
        ))}
      </svg>
      <div className="hidden">
        <Values steps={steps} />
      </div>
    </div>
  );
}

function Signal({ values }: { values: string[] }) {
  if (values.every((value) => value === "0" || value === "1")) {
    const levels = values.map((value, cycle) => {
      const y = value === "1" ? HIGH : LOW;
      return `${cycle ? "L" : "M"}${CELL * cycle} ${y}H${CELL * (cycle + 1)}`;
    });
    return <path className="signal" d={levels.join("")} />;
  }
  return runs(values).map(({ value, from, to }) => {
    const [left, right] = [CELL * from, CELL * to];
    const middle = (HIGH + LOW) / 2;
    const upper = `L${left + 4} ${HIGH}H${right - 4}L${right} ${middle}`;
    const lower = `L${right - 4} ${LOW}H${left + 4}Z`;
    return (
      <g key={from}>
        <path className="signal" d={`M${left} ${middle}${upper}${lower}`} />
        <text className="value" x={(left + right) / 2} y="22">
          {value}
        </text>
      </g>
    );
  });
}

function runs(values: string[]) {
  const found: { value: string; from: number; to: number }[] = [];
  values.forEach((value, cycle) => {
    const last = found.at(-1);
    if (last?.value === value) last.to = cycle + 1;
    else found.push({ value, from: cycle, to: cycle + 1 });
  });
  return found;
}
