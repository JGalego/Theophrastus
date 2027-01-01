import { Check, Copy, RefreshCw } from "lucide-react";
import { useState } from "react";
import { type Health, useResource } from "./api";

/** Where the command line looks for the server unless it is told otherwise. */
const DEFAULT_URL = "http://127.0.0.1:8080";

export function Setup() {
  const { data: health, problem, reload } = useResource<Health>("/health");
  if (!health) return problem && <p role="alert">{problem}</p>;
  const missing = health.engines.filter(({ ready }) => !ready);
  const server = location.origin === DEFAULT_URL ? "" : `--server ${location.origin} `;
  const mcp = `theophrastus ${server}mcp`;
  return (
    <>
      <h1>Setup</h1>
      <section>
        <h2>Model</h2>
        <p>
          <span aria-hidden="true">{health.model_problem ? "🔴" : "🟢"}</span>{" "}
          <strong>{health.model}</strong> {health.model_problem || "is ready."}
        </p>
      </section>
      <section>
        <h2>Engines</h2>
        {health.engine_problem && (
          <p>
            <span aria-hidden="true">🔴</span> {health.engine_problem} The engines run in its
            containers. <a href="https://docs.docker.com/get-docker/">Get Docker</a>
          </p>
        )}
        <table className="engines">
          <tbody>
            {health.engines.map(({ name, title, strengths, homepage, ready }) => (
              <tr key={name}>
                <td>
                  <span role="img" aria-label={ready ? "Ready" : "Missing"}>
                    {ready ? "🟢" : "⚪"}
                  </span>{" "}
                  <a href={homepage}>{title}</a>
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
          Connect Claude Code or Codex. Other agents can run <code>{mcp}</code>.
        </p>
        <Command text={`claude mcp add theophrastus -- ${mcp}`} />
        <Command text={`codex mcp add theophrastus -- ${mcp}`} />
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
