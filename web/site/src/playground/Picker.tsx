import { ChevronDown } from "lucide-react";
import { type KeyboardEvent, useRef } from "react";
import { EXAMPLES, type Example, slug } from "./examples";
import { LanguageIcon, NAMES } from "./language";

/** Chooses an example. The menu of a browser cannot show icons. */
export function Picker({ chosen }: { chosen: Example }) {
  const menu = useRef<HTMLDetailsElement>(null);

  function close() {
    if (menu.current) menu.current.open = false;
  }

  function closeOnEscape({ key }: KeyboardEvent) {
    if (key !== "Escape") return;
    close();
    menu.current?.querySelector("summary")?.focus();
  }

  return (
    <details
      className="picker"
      ref={menu}
      onKeyDown={closeOnEscape}
      onBlur={({ currentTarget, relatedTarget }) => {
        if (!currentTarget.contains(relatedTarget)) close();
      }}
    >
      <summary className="choice" aria-label={`Example: ${chosen.name}`}>
        <LanguageIcon language={chosen.language} />
        {chosen.name}
        <ChevronDown />
      </summary>
      <ul>
        {EXAMPLES.map((example) => (
          <li key={example.name}>
            <a
              className="choice"
              href={`#${slug(example)}`}
              aria-current={example === chosen ? "true" : undefined}
              onClick={close}
            >
              <LanguageIcon language={example.language} />
              {example.name}
              <span className="muted">{NAMES[example.language]}</span>
            </a>
          </li>
        ))}
      </ul>
    </details>
  );
}
