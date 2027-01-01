import {
  Cog,
  Glasses,
  Lightbulb,
  ListChecks,
  ListFilter,
  type LucideIcon,
  MessageSquareText,
  PenLine,
  Search,
  Shuffle,
  Telescope,
} from "lucide-react";
import { Editor, type Language } from "../../../shared/Editor";
import { Prose } from "../../../shared/Prose";
import type { Run, Verdict } from "../../../shared/types";
import { LABELS } from "../../../shared/VerdictLabel";
import type { Progress } from "./llama";

/** The first word of a message tells what the investigation does. */
const ICONS = new Map<string, LucideIcon>(
  Object.entries({
    Found: Telescope,
    Selecting: ListFilter,
    Planning: ListChecks,
    Planned: ListChecks,
    Choosing: ListFilter,
    Writing: PenLine,
    Reviewing: Glasses,
    Explaining: Lightbulb,
    Running: Cog,
    Checking: Cog,
    Switching: Shuffle,
    Looking: Search,
  }),
);
const CODE = /^\s*```\w*\n([^`]*)/;

export interface Entry {
  id: number;
  message: string;
  /** Set if the message is the answer of an engine. */
  verdict: Verdict | undefined;
}

/** Adds a message to the journal of an investigation that has got as far as `run`. */
export function record(journal: Entry[], message: string, run: Run): Entry[] {
  const evidence = run.properties.at(-1)?.attempts.at(-1)?.evidence;
  const verdict = evidence && message === evidence.reason ? evidence.verdict : undefined;
  return [...journal, { id: journal.length, message, verdict }];
}

interface Props {
  entries: Entry[];
  /** How much the model has read for the last entry, and then what it has written. */
  reading: Progress | undefined;
  draft: string;
  language: Language;
}

export function Journal({ entries, reading, draft, language }: Props) {
  const code = CODE.exec(draft)?.[1];
  return (
    <ol className="journal" aria-label="Journal">
      {entries.map(({ id, message, verdict }) => {
        const Icon = ICONS.get(message.split(" ", 1)[0] as string) ?? MessageSquareText;
        return (
          <li key={id}>
            {verdict ? <span>{LABELS[verdict].split(" ", 1)}</span> : <Icon />}
            <div>
              <Prose text={message} />
            </div>
          </li>
        );
      })}
      {reading && !draft && (
        <li className="draft muted">
          <progress aria-label="Read" value={reading.loaded} max={reading.total} />
        </li>
      )}
      {draft && (
        <li className="draft">
          {code ? <Editor label="Draft" language={language} value={code} /> : <pre>{draft}</pre>}
        </li>
      )}
    </ol>
  );
}
