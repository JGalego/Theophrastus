import { HighlightStyle, StreamLanguage, syntaxHighlighting } from "@codemirror/language";
import { c, cpp } from "@codemirror/legacy-modes/mode/clike";
import { rust } from "@codemirror/legacy-modes/mode/rust";
import { verilog } from "@codemirror/legacy-modes/mode/verilog";
import { Compartment } from "@codemirror/state";
import { Decoration, lineNumbers } from "@codemirror/view";
import { tags } from "@lezer/highlight";
import { EditorView, minimalSetup } from "codemirror";
import { useEffect, useLayoutEffect, useRef, useState } from "react";

const COLOURS = HighlightStyle.define([
  { tag: tags.keyword, color: "var(--accent)" },
  { tag: tags.comment, color: "var(--muted)" },
  { tag: tags.number, color: "var(--number)" },
]);
const LANGUAGES = { c, cpp, rust, verilog };
const MARKED = Decoration.line({ class: "marked" });

export type Language = keyof typeof LANGUAGES;

interface Props {
  label: string;
  value: string;
  /** Left out if there are no colours for the text. */
  language?: Language;
  /** Left out if the text is only shown. */
  onChange?: (value: string) => void;
  /** The line to draw attention to. */
  line?: number;
}

export function Editor({ label, value, language, onChange, line }: Props) {
  const editable = onChange !== undefined;
  const [loaded, setLoaded] = useState(false);
  const host = useRef<HTMLDivElement>(null);
  const view = useRef<EditorView>(null);
  const mark = useRef(new Compartment());
  const edited = useRef<(text: string) => void>(undefined);
  edited.current = (text) => {
    if (text !== value) onChange?.(text);
  };

  useLayoutEffect(() => {
    if (!host.current) return;
    const editor = new EditorView({
      parent: host.current,
      extensions: [
        minimalSetup,
        lineNumbers(),
        language ? StreamLanguage.define<unknown>(LANGUAGES[language]) : [],
        syntaxHighlighting(COLOURS),
        EditorView.contentAttributes.of({ "aria-label": label }),
        EditorView.editable.of(editable),
        EditorView.updateListener.of((update) => {
          if (update.docChanged) edited.current?.(update.state.doc.toString());
        }),
        mark.current.of([]),
      ],
    });
    view.current = editor;
    setLoaded(true);
    return () => editor.destroy();
  }, [label, language, editable]);

  useLayoutEffect(() => {
    const editor = view.current;
    if (editor && editor.state.doc.toString() !== value) {
      editor.dispatch({ changes: { from: 0, to: editor.state.doc.length, insert: value } });
    }
  }, [value]);

  useEffect(() => {
    const marked = EditorView.decorations.of(({ state }) =>
      line && line <= state.doc.lines
        ? Decoration.set(MARKED.range(state.doc.line(line).from))
        : Decoration.none,
    );
    view.current?.dispatch({ effects: mark.current.reconfigure(marked) });
  }, [line]);

  return (
    <div className="editor" ref={host}>
      {/* A page that was rendered in advance shows the text before its scripts have arrived. */}
      {!loaded && <pre>{value}</pre>}
    </div>
  );
}
