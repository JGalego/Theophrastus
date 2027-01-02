import { ArrowRight, MessageSquare, Play } from "lucide-react";
import { useState } from "react";
import { Editor } from "../../shared/Editor";
import { EvidenceView } from "../../shared/EvidenceView";
import type { Evidence } from "../../shared/types";
import { EXAMPLES, type Example, slug } from "../../site/src/playground/examples";
import { send, useAction } from "./api";
import { draftOf, prepare } from "./draft";
import { Link, navigate } from "./router";

const ENGINES = { c: "cbmc", cpp: "esbmc", rust: "kani", verilog: "sby" };
const LANGUAGES = { c: "C", cpp: "C++", rust: "Rust", verilog: "Verilog" };

export function Examples() {
  return (
    <>
      <h1>Examples</h1>
      <ul className="examples">
        {EXAMPLES.map((example) => (
          <li key={example.name}>
            <Link href={`/examples/${slug(example)}`}>
              <strong>{example.name}</strong>
              <span>{example.question}</span>
              <span className="muted">{LANGUAGES[example.language]}</span>
            </Link>
          </li>
        ))}
      </ul>
    </>
  );
}

export function ExamplePage({ name }: { name: string }) {
  const example = EXAMPLES.find((candidate) => slug(candidate) === name);
  return example ? <Loaded example={example} /> : <p>Nothing exists here.</p>;
}

function Loaded({ example }: { example: Example }) {
  const { file, language, objective } = example;
  const [source, setSource] = useState(example.source);
  const [specification, setSpecification] = useState(example.specification);
  const [evidence, setEvidence] = useState<Evidence>();
  const { busy, problem, act } = useAction();

  function check() {
    setEvidence(undefined);
    act(async () => {
      const reply = await send("POST", "/checks", {
        sources: { [file]: source },
        target: { path: file, symbol: example.module ?? example.symbol },
        engine: ENGINES[language],
        specification,
      });
      setEvidence(reply as Evidence);
    });
  }

  /** Takes the code and specification along, with whatever was changed in them. */
  function reuse(page: string) {
    prepare(draftOf({ file, objective, source, specification }));
    navigate(page);
  }

  return (
    <>
      <div className="summary">
        <p className="muted">
          <Link href="/examples">Examples</Link>
        </p>
        <h1>{example.question}</h1>
        <p>{objective}</p>
      </div>
      <section>
        <h2>Code</h2>
        <Editor label="Code" language={language} value={source} onChange={setSource} />
        <h2>Specification</h2>
        <Editor
          label="Specification"
          language={language}
          value={specification}
          onChange={setSpecification}
        />
        <div className="actions">
          <button type="button" disabled={busy} onClick={check}>
            <Play />
            {busy ? "Checking…" : "Check"}
          </button>
          <button type="button" className="plain" onClick={() => reuse("/chat")}>
            <MessageSquare />
            Chat
          </button>
          <button type="button" className="plain" onClick={() => reuse("/")}>
            <ArrowRight />
            New run
          </button>
        </div>
        {problem && <p role="alert">{problem}</p>}
        {evidence && <EvidenceView evidence={evidence} />}
      </section>
    </>
  );
}
