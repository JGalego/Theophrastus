import { FileText, FolderOpen, X } from "lucide-react";
import { type ChangeEvent, type DragEvent, useRef, useState } from "react";
import { useAction } from "./api";
import { chosen, dropped, type Files, summarise } from "./files";

interface Props {
  label: string;
  hint: string;
  files: Files;
  onChange: (files: Files) => void;
  /** Whether to offer whole folders. */
  folders?: boolean;
}

/** Takes files by choosing or dropping them. */
export function FileField({ label, hint, files, onChange, folders = false }: Props) {
  const [over, setOver] = useState(false);
  const file = useRef<HTMLInputElement>(null);
  const folder = useRef<HTMLInputElement>(null);
  const { problem, act } = useAction();

  function drop(event: DragEvent) {
    event.preventDefault();
    setOver(false);
    act(async () => {
      const files = await dropped(event.dataTransfer);
      if (files.size > 0) onChange(files);
    });
  }

  function choose({ target }: ChangeEvent<HTMLInputElement>) {
    onChange(chosen(target.files));
    // Otherwise choosing the same files again would not count as a change.
    target.value = "";
  }

  return (
    <fieldset
      className={over ? "files over" : "files"}
      onDragOver={(event) => {
        event.preventDefault();
        setOver(true);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={drop}
    >
      <legend>{label}</legend>
      {files.size > 0 ? (
        <p>
          {summarise(files)}
          <button
            type="button"
            className="icon"
            aria-label="Remove"
            onClick={() => onChange(new Map())}
          >
            <X />
          </button>
        </p>
      ) : (
        <p className="muted">{hint}</p>
      )}
      {problem && <p role="alert">{problem}</p>}
      <div className="actions">
        <button type="button" className="plain" onClick={() => file.current?.click()}>
          <FileText />
          Choose files
        </button>
        {folders && (
          <button type="button" className="plain" onClick={() => folder.current?.click()}>
            <FolderOpen />
            Choose a folder
          </button>
        )}
      </div>
      <input
        ref={file}
        type="file"
        aria-label={`${label}: files`}
        multiple
        hidden
        onChange={choose}
      />
      {folders && (
        <input
          ref={folder}
          type="file"
          aria-label={`${label}: folder`}
          webkitdirectory=""
          hidden
          onChange={choose}
        />
      )}
    </fieldset>
  );
}
