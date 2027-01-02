import { useEffect, useState } from "react";

/** How long something has taken so far, to tell slow from stuck. */
export function Elapsed({ since }: { since: string }) {
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);
  const seconds = Math.max(0, Math.floor((now - Date.parse(since)) / 1000));
  const minutes = Math.floor(seconds / 60);
  return (
    <span className="muted elapsed">
      {minutes > 0 && `${minutes} min `}
      {seconds % 60} s
    </span>
  );
}
