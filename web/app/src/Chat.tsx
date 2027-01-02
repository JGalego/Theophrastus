/**
 * A conversation about code. A message either starts a verification run that builds on the one
 * before, or asks the model about the latest results. Only a run can produce a verdict.
 */

import { ArrowUp, FileCode, FileText, Lightbulb, Paperclip, Plus, X } from "lucide-react";
import { type SubmitEvent, useEffect, useRef, useState } from "react";
import { Prose } from "../../shared/Prose";
import type { Exchange, Run } from "../../shared/types";
import { EXAMPLES, type Example } from "../../site/src/playground/examples";
import { Answer } from "./Answer";
import { type Health, request, send, useAction, useResource } from "./api";
import { discard, draftOf, prepared } from "./draft";
import { chosen, type Files, summarise } from "./files";
import { useStickingToEnd } from "./follow";
import { ModelLog, Thought, Writing } from "./ModelLog";
import { type Choice, ModelPicker, useModel } from "./ModelPicker";
import { Readiness, start } from "./NewRun";
import { Progress, Working } from "./Progress";
import { Properties, Questions, useEvents, useExchanges } from "./RunPage";
import { Link, navigate } from "./router";
import { Share } from "./Share";

const ACTIVE = new Set(["queued", "running"]);

type Mode = "verify" | "ask";

/** Offered before a conversation begins, each with its code and specification. */
const STARTERS = ["Heartbleed", "Bank transfer", "Order book", "Vending machine"];
const EXAMPLE_QUESTIONS = EXAMPLES.filter(({ name }) => STARTERS.includes(name));

/** `head` is the latest run of the conversation, or nothing for a new one. */
export function Chat({ head }: { head?: string }) {
  const thread = useThread(head);
  const [busy, setBusy] = useState(false);
  const [pending, setPending] = useState("");
  const [answered, setAnswered] = useState(0);
  const { data: health } = useResource<Health>("/health");
  const choice = useModel(health);
  const { toEnd, show } = useStickingToEnd(busy || pending !== "");

  // A conversation that was opened, or a message that was sent, starts at the end.
  useEffect(() => {
    if (thread.runs.length > 0 || pending) toEnd();
  }, [thread.runs, pending, toEnd]);

  return (
    <>
      <div className="summary">
        <h1 className={head ? "hidden" : undefined}>Chat</h1>
        {head && (
          <div className="actions">
            <Link href="/chat" className="button plain">
              <Plus />
              New chat
            </Link>
            <Share id={head} />
          </div>
        )}
      </div>
      {thread.problem && <p role="alert">{thread.problem}</p>}
      {health && <Readiness health={health} model={choice.model} />}
      <div className="thread">
        {thread.runs.map((id) => (
          <Turn
            key={id}
            id={id}
            answered={answered}
            pending={id === head ? pending : ""}
            model={choice.id}
            onActive={id === head ? setBusy : undefined}
            onShown={id === head ? show : undefined}
          />
        ))}
      </div>
      <div className="room" />
      <Composer
        choice={choice}
        previous={head}
        busy={busy}
        onAsk={setPending}
        onAnswered={() => setAnswered((count) => count + 1)}
      />
    </>
  );
}

/** Follows the links of a run back to the start of its conversation. */
function useThread(head?: string) {
  const [runs, setRuns] = useState<string[]>([]);
  const { problem, act } = useAction();
  const load = useRef(act);

  useEffect(() => {
    let current = true;
    load.current(async () => {
      const found: string[] = [];
      for (let id = head; id; ) {
        found.unshift(id);
        id = (await request<Run>(`/runs/${id}`)).previous_id ?? undefined;
      }
      if (current) setRuns(found);
    });
    return () => {
      current = false;
    };
  }, [head]);

  return { runs, problem };
}

interface TurnProps {
  id: string;
  /** Grows with every follow-up that was answered. */
  answered: number;
  /** The follow-up question that is waiting for its answer. */
  pending: string;
  /** The model that is chosen for what comes next. */
  model: string;
  /** Given for the latest turn, which decides whether the next message can be sent. */
  onActive?: (active: boolean) => void;
  /** Given for the latest turn, whose answer is brought into view. */
  onShown?: (card: Element) => void;
}

function Turn({ id, answered, pending, model, onActive, onShown }: TurnProps) {
  const { data: run, reload } = useResource<Run>(`/runs/${id}`);
  const active = run !== undefined && ACTIVE.has(run.status);
  const events = useEvents(id, active, reload);
  const latest = events.at(-1);
  const live = active || pending !== "";
  const { data: exchanges = [] } = useExchanges(id, events.length + answered, run?.status, live);
  const followUps = exchanges.filter(({ question }) => question);

  const unanswered = pending && followUps.at(-1)?.question !== pending;

  useEffect(() => onActive?.(active), [active, onActive]);

  if (!run) return null;
  return (
    <>
      <p className="said">{run.objective}</p>
      <div className="reply">
        {run.error && <p role="alert">{run.error}</p>}
        {run.status === "cancelled" && <p className="muted">Stopped.</p>}
        {!active && run.properties.length > 0 && <Answer id={id} onShown={onShown} />}
        {!active && run.questions.length > 0 && (
          <Questions
            run={run}
            active={active}
            onChange={reload}
            // A run from an earlier turn would leave out the turns after it.
            onVerify={
              onActive &&
              (async () => {
                const { objective } = run;
                const next = await start({ objective, sources: new Map(), previous: id, model });
                navigate(`/chat/${next.id}`);
              })
            }
          />
        )}
        <Progress events={events} running={active} properties={run.properties} />
        <ModelLog
          exchanges={exchanges.filter(({ question }) => !question)}
          events={events}
          running={active}
        />
        {/* Nothing comes below what is being written, so that the end of the page shows it. */}
        {active && <Working id={id} latest={latest} />}
        {!active && (
          <>
            {run.properties.length > 0 && (
              <details className="rest">
                <summary>Evidence for each property</summary>
                {run.understanding && (
                  <p>
                    <Prose text={run.understanding} />
                  </p>
                )}
                <Properties properties={run.properties} active={active} />
              </details>
            )}
            {run.exclusions.length > 0 && (
              <details>
                <summary>Not checked</summary>
                <ul>
                  {run.exclusions.map(({ subject, reason }) => (
                    <li key={subject}>
                      {subject}. <Prose text={reason} />
                    </li>
                  ))}
                </ul>
              </details>
            )}
            <p className="muted">
              <Link href={`/runs/${id}`}>Report and evidence</Link>
            </p>
          </>
        )}
      </div>
      {followUps.map((exchange) => (
        <FollowUp key={exchange.sequence} exchange={exchange} />
      ))}
      {unanswered && (
        <>
          <p className="said">{pending}</p>
          <p role="status" className="running">
            Thinking…
          </p>
        </>
      )}
    </>
  );
}

function FollowUp({ exchange }: { exchange: Exchange }) {
  return (
    <>
      <p className="said">{exchange.question}</p>
      <div className="reply">
        {exchange.done ? (
          <>
            <Thought text={exchange.thinking} />
            <p className="answered">
              <Prose text={exchange.reply} />
            </p>
          </>
        ) : (
          <Writing exchange={exchange} />
        )}
        <p className="muted">From {exchange.model || "the model"}, not a verdict.</p>
        {exchange.done && (
          <details>
            <summary>Prompt</summary>
            <pre>{exchange.prompt}</pre>
          </details>
        )}
      </div>
    </>
  );
}

/** More code files than this are shown as one. */
const LISTED = 3;

interface AttachmentsProps {
  sources: Files;
  documents: Files;
  onSources: (files: Files) => void;
  onDocuments: (files: Files) => void;
}

/** What goes with the next message, each part of which can be taken off again. */
function Attachments({ sources, documents, onSources, onDocuments }: AttachmentsProps) {
  const without = (files: Files, path: string) =>
    new Map([...files].filter(([other]) => other !== path));
  const many = sources.size > LISTED;
  const chips = [
    ...(many ? [summarise(sources)] : [...sources.keys()]).map((name) => ({
      name,
      kind: "Code",
      Icon: FileCode,
      remove: () => onSources(many ? new Map() : without(sources, name)),
    })),
    ...[...documents.keys()].map((name) => ({
      name,
      kind: "Specification",
      Icon: FileText,
      remove: () => onDocuments(without(documents, name)),
    })),
  ];

  return (
    <ul className="attachments" aria-label="Attached files">
      {chips.map(({ name, kind, Icon, remove }) => (
        <li key={`${kind} ${name}`}>
          <Icon />
          <span>
            <strong>{name}</strong>
            <small className="muted">{kind}</small>
          </span>
          <button type="button" className="icon" aria-label={`Remove ${name}`} onClick={remove}>
            <X />
          </button>
        </li>
      ))}
    </ul>
  );
}

interface ComposerProps {
  choice: Choice;
  previous?: string;
  busy: boolean;
  /** Told what is being asked while the answer is on its way, and then nothing. */
  onAsk: (question: string) => void;
  onAnswered: () => void;
}

function Composer({ choice, previous, busy, onAsk, onAnswered }: ComposerProps) {
  // An example that was opened elsewhere begins a new conversation.
  const [draft] = useState(() => (previous ? undefined : prepared()));
  const [text, setText] = useState(draft?.objective ?? "");
  const [sources, setSources] = useState<Files>(draft?.sources ?? new Map());
  const [documents, setDocuments] = useState<Files>(draft?.documents ?? new Map());
  useEffect(discard, []);
  const [preferred, setPreferred] = useState<Mode>("ask");
  const sending = useAction();
  const picker = useRef<HTMLInputElement>(null);
  const field = useRef<HTMLTextAreaElement>(null);
  const waiting = busy || sending.busy;
  const attached: Files = new Map([...sources, ...documents]);
  // There is nothing to ask about before the first run, and new code has to be verified.
  const mode: Mode = !previous || attached.size > 0 ? "verify" : preferred;

  const prompt = mode === "ask" ? "Ask about these results" : "What should always be true?";
  // There are no results to ask about until the run has finished.
  const placeholder = busy ? "Waiting for the run to finish" : prompt;

  function detach() {
    setSources(new Map());
    setDocuments(new Map());
  }

  function submit(event: SubmitEvent) {
    event.preventDefault();
    if (waiting) return;
    sending.act(async () => {
      if (mode === "ask") {
        setText("");
        onAsk(text);
        try {
          const body = { question: text, model: choice.id };
          await send("POST", `/runs/${previous}/ask`, body);
        } catch (error) {
          setText(text);
          throw error;
        } finally {
          onAnswered();
          onAsk("");
        }
        return;
      }
      const model = choice.id;
      const run = await start({ objective: text, sources, documents, previous, model });
      setText("");
      detach();
      setPreferred("ask");
      navigate(`/chat/${run.id}`);
    });
  }

  /** Loads the whole example, to be read before it is sent. */
  function pick(example: Example) {
    const loaded = draftOf(example);
    setText(`${example.question} ${loaded.objective}`);
    setSources(loaded.sources);
    setDocuments(loaded.documents);
    field.current?.focus();
  }

  return (
    <form className="composer" onSubmit={submit}>
      {!previous && !text && attached.size === 0 && (
        <ul className="suggestions" aria-label="Example questions">
          {EXAMPLE_QUESTIONS.map((example) => (
            <li key={example.name}>
              <button
                type="button"
                className="plain"
                title={`${example.name}: ${example.objective}`}
                onClick={() => pick(example)}
              >
                <Lightbulb />
                {example.question}
              </button>
            </li>
          ))}
          <li className="more">
            <Link href="/examples">All examples</Link>
          </li>
        </ul>
      )}
      <div className="options">
        {previous && !busy && (
          <fieldset className="mode">
            <legend className="hidden">Send as</legend>
            {(["ask", "verify"] as const).map((option) => (
              <label key={option}>
                <input
                  type="radio"
                  name="mode"
                  checked={mode === option}
                  disabled={option === "ask" && attached.size > 0}
                  onChange={() => setPreferred(option)}
                />
                {option === "ask" ? "Ask" : "Verify"}
              </label>
            ))}
          </fieldset>
        )}
        <ModelPicker {...choice} />
      </div>
      {attached.size > 0 && (
        <Attachments
          sources={sources}
          documents={documents}
          onSources={setSources}
          onDocuments={setDocuments}
        />
      )}
      <div className="line">
        <button
          type="button"
          className="icon"
          aria-label="Attach code"
          onClick={() => picker.current?.click()}
        >
          <Paperclip />
        </button>
        <textarea
          ref={field}
          aria-label="Message"
          rows={1}
          required
          placeholder={placeholder}
          value={text}
          onChange={(event) => setText(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
              event.preventDefault();
              event.currentTarget.form?.requestSubmit();
            }
          }}
        />
        <button type="submit" aria-label="Send" disabled={waiting}>
          <ArrowUp />
        </button>
      </div>
      <input
        ref={picker}
        type="file"
        aria-label="Code to attach"
        multiple
        hidden
        onChange={({ target }) => {
          setSources(chosen(target.files));
          target.value = "";
        }}
      />
      {sending.problem && <p role="alert">{sending.problem}</p>}
    </form>
  );
}
