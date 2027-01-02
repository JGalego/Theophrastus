import { Check, Copy, RefreshCw } from "lucide-react";
import { useState } from "react";
import { type Health, useResource } from "./api";

const LANGUAGES: Record<string, string> = {
  c: "C",
  cpp: "C++",
  rust: "Rust",
  verilog: "Verilog",
  lean: "Lean",
};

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
        <h2>Models</h2>
        {health.models.map(({ id, name, provider, problem }) => (
          <p key={id}>
            <span role="img" aria-label={problem ? "Missing" : "Ready"}>
              {problem ? "🔴" : "🟢"}
            </span>{" "}
            <strong>{id}</strong>{" "}
            <span className="muted">
              {name !== id && `${name}, `}
              {provider}
            </span>{" "}
            {problem}
          </p>
        ))}
        <p className="muted">
          Add more in <code>{health.models_file}</code> and restart.{" "}
          <a href="https://github.com/jgalego/Theophrastus/blob/main/docs/configuration.md#several-models">
            How
          </a>
        </p>
      </section>
      <section>
        <h2>Engines</h2>
        {health.engine_problem && (
          <p>
            <span aria-hidden="true">🔴</span> {health.engine_problem}{" "}
            <a href="https://docs.docker.com/get-docker/">Get Docker</a>
          </p>
        )}
        <table className="engines">
          <tbody>
            {health.engines.map(({ name, title, languages, strengths, homepage, ready }) => (
              <tr key={name} title={strengths}>
                <td>
                  <span role="img" aria-label={ready ? "Ready" : "Missing"}>
                    {ready ? "🟢" : "⚪"}
                  </span>{" "}
                  <a href={homepage}>{title}</a>
                </td>
                <td className="muted">
                  {languages.map((language) => LANGUAGES[language] ?? language).join(", ")}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {missing.length > 0 && !health.engine_problem && (
          <>
            <p>Build the missing ones:</p>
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
        <Command text={`claude mcp add theophrastus -- ${mcp}`} />
        <Command text={`codex mcp add theophrastus -- ${mcp}`} />
        <p className="muted">Other agents</p>
        <Command text={mcp} />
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
