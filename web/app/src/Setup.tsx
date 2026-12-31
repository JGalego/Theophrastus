import { Check, Copy, RefreshCw } from "lucide-react";
import { useState } from "react";
import { type Health, useResource } from "./api";

export function Setup() {
  const { data: health, problem, reload } = useResource<Health>("/health");
  if (!health) return <p role="alert">{problem}</p>;
  const missing = health.engines.filter(({ ready }) => !ready);
  return (
    <>
      <h1>Setup</h1>
      <section>
        <h2>Model</h2>
        <p>
          {health.model_problem ? "🔴" : "🟢"} <strong>{health.model}</strong>{" "}
          {health.model_problem || "is ready."}
        </p>
      </section>
      <section>
        <h2>Engines</h2>
        {health.engine_problem && (
          <p>
            🔴 {health.engine_problem} The engines run in its containers.{" "}
            <a href="https://docs.docker.com/get-docker/">Get Docker</a>
          </p>
        )}
        <table className="engines">
          <tbody>
            {health.engines.map(({ name, title, strengths, homepage, ready }) => (
              <tr key={name}>
                <td>
                  {ready ? "🟢" : "⚪"} <a href={homepage}>{title}</a>
                </td>
                <td>{strengths}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {missing.length > 0 && !health.engine_problem && (
          <>
            <p>Build the missing ones in a terminal:</p>
            <Command
              text={`theophrastus engines build ${missing.map(({ name }) => name).join(" ")}`}
            />
          </>
        )}
        <button type="button" className="plain" onClick={reload}>
          <RefreshCw />
          Check again
        </button>
      </section>
      <section>
        <h2>Coding agents</h2>
        <p>
          Connect Claude Code or Codex. Other agents can run <code>theophrastus mcp</code>.
        </p>
        <Command text="claude mcp add theophrastus -- theophrastus mcp" />
        <Command text="codex mcp add theophrastus -- theophrastus mcp" />
      </section>
      <p className="muted">
        Theophrastus {health.version} · <a href="/licences.txt">Licences</a>
      </p>
    </>
  );
}

function Command({ text }: { text: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <ul className="commands">
      <li>
        <code>{text}</code>
        <button
          type="button"
          className="icon"
          aria-label={copied ? "Copied" : "Copy"}
          onClick={async () => {
            await navigator.clipboard.writeText(text);
            setCopied(true);
            setTimeout(() => setCopied(false), 2000);
          }}
        >
          <Copy />
          <Check />
        </button>
      </li>
    </ul>
  );
}
