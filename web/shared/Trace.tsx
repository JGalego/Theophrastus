import { Pause, Play } from "lucide-react";
import { useEffect, useState } from "react";
import type { Step } from "./types";
import { Waveform } from "./Waveform";

/** Describes values in pictures, as pairs of a name and what to show for it. */
export type Scene = (values: Record<string, string>) => [name: string, picture: string][];

const PACE = 800;

export function Picture({ scene, values }: { scene: Scene; values: Record<string, string> }) {
  return (
    <dl className="picture">
      {scene(values).map(([name, picture]) => (
        <div key={name}>
          <dt>{name}</dt>
          <dd>{picture}</dd>
        </div>
      ))}
    </dl>
  );
}

/** Plays a counterexample up to the violation, which is its last cycle. */
export function Trace({ steps, scene }: { steps: Step[]; scene?: Scene }) {
  const last = steps.length - 1;
  const [cycle, setCycle] = useState(() =>
    matchMedia("(prefers-reduced-motion: reduce)").matches ? last : 0,
  );
  const [playing, setPlaying] = useState(cycle < last);

  useEffect(() => {
    if (!playing) return;
    if (cycle === last) return setPlaying(false);
    const timer = setTimeout(() => setCycle(cycle + 1), PACE);
    return () => clearTimeout(timer);
  }, [playing, cycle, last]);

  function show(chosen: number) {
    setPlaying(false);
    setCycle(chosen);
  }

  function toggle() {
    if (cycle === last) setCycle(0);
    setPlaying(!playing);
  }

  return (
    <div className="trace">
      {scene && <Picture scene={scene} values={steps[cycle]?.values ?? {}} />}
      {last > 0 && (
        <div className="player">
          <button
            type="button"
            className="icon"
            aria-label={playing ? "Pause" : "Play"}
            onClick={toggle}
          >
            {playing ? <Pause /> : <Play />}
          </button>
          <input
            type="range"
            aria-label="Cycle"
            max={last}
            value={cycle}
            onChange={(event) => show(Number(event.target.value))}
          />
        </div>
      )}
      {(last > 0 || !scene) && <Waveform steps={steps} cycle={cycle} onSelect={show} />}
    </div>
  );
}
