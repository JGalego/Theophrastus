import { useEffect, useLayoutEffect, useRef, useState } from "react";
import mark from "../../public/mark.svg?raw";
import { SAYINGS, type Saying } from "../sayings";
import type { Progress } from "./llama";
import { gigabytes } from "./models";

const PAUSE = 15_000;

/** The beard of Theophrastus grows leaf by leaf while the model arrives. */
export function Download({ progress }: { progress: Progress | undefined }) {
  const { loaded, total } = progress ?? { loaded: 0, total: 0 };
  const bust = useRef<HTMLButtonElement>(null);
  // The last saying is about time, which suits somebody who has to wait.
  const [turn, setTurn] = useState(-1);
  const [text, source] = SAYINGS.at(turn % SAYINGS.length) as Saying;

  useLayoutEffect(() => {
    const leaves = bust.current?.querySelectorAll<SVGElement>(".leaf") ?? [];
    const grown = total && (loaded / total) * leaves.length;
    leaves.forEach((leaf, index) => {
      leaf.style.scale = String(Math.min(Math.max(grown - index, 0), 1));
    });
  }, [loaded, total]);

  useEffect(() => {
    const timer = setTimeout(() => setTurn(turn + 1), PAUSE);
    return () => clearTimeout(timer);
  }, [turn]);

  return (
    <div className="download">
      <p className="bubble" key={turn}>
        <q>{text}</q>
        <cite>{source}</cite>
      </p>
      <button
        type="button"
        className="portrait"
        aria-label="Ask Theophrastus"
        ref={bust}
        onClick={() => setTurn(turn + 1)}
        // biome-ignore lint/security/noDangerouslySetInnerHtml: the drawing is part of the site
        dangerouslySetInnerHTML={{ __html: mark }}
      />
      {total > 0 && (
        <p className="muted">
          <progress aria-label="Download" value={loaded} max={total} />
          {gigabytes(loaded)} of {gigabytes(total)} GB
        </p>
      )}
    </div>
  );
}
