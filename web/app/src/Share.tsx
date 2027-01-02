/** Copies or saves a run with everything before it, as Markdown. */

import { Copy, Download } from "lucide-react";
import { useState } from "react";
import { useAction } from "./api";

export function Share({ id }: { id: string }) {
  const { busy, problem, act } = useAction();
  const [copied, setCopied] = useState(false);
  const address = `/api/runs/${id}/transcript.md`;

  function copy() {
    act(async () => {
      const reply = await fetch(address);
      if (!reply.ok) throw new Error("The transcript could not be read.");
      // Browsers allow this only on localhost and over HTTPS.
      if (!navigator.clipboard) throw new Error("This page may not copy. Use Export instead.");
      await navigator.clipboard.writeText(await reply.text());
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    });
  }

  return (
    <>
      <button type="button" className="plain" disabled={busy} onClick={copy}>
        <Copy />
        {copied ? "Copied" : "Copy"}
      </button>
      <a className="button plain" href={`${address}?full=true`} download={`theophrastus-${id}.md`}>
        <Download />
        Export
      </a>
      {problem && <p role="alert">{problem}</p>}
    </>
  );
}
