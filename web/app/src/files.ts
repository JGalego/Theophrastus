/** Files as a browser hands them over, with the paths they have in their folder. */

export type Files = Map<string, File>;

const IGNORED = new Set([".git", ".hg", ".svn", ".venv", "__pycache__", "node_modules", "target"]);

/** Leaves out what the server would drop anyway, so that it is not sent at all. */
function add(files: Files, path: string, file: File) {
  if (!path.split("/").some((part) => IGNORED.has(part))) files.set(path, file);
}

export function chosen(list: FileList | null): Files {
  const files: Files = new Map();
  for (const file of list ?? []) add(files, file.webkitRelativePath || file.name, file);
  return files;
}

export async function dropped(transfer: DataTransfer): Promise<Files> {
  const files: Files = new Map();
  const entries = Array.from(transfer.items, (item) => item.webkitGetAsEntry());
  await Promise.all(entries.map((entry) => entry && walk(entry, files)));
  return files;
}

async function walk(entry: FileSystemEntry, files: Files): Promise<void> {
  const path = entry.fullPath.slice(1);
  if (entry instanceof FileSystemFileEntry) {
    const file = await new Promise<File>((resolve, reject) => entry.file(resolve, reject));
    return add(files, path, file);
  }
  if (!(entry instanceof FileSystemDirectoryEntry) || IGNORED.has(entry.name)) return;
  const reader = entry.createReader();
  // A reader returns the entries in portions, and an empty one at the end.
  for (;;) {
    const portion = await new Promise<FileSystemEntry[]>((resolve, reject) =>
      reader.readEntries(resolve, reject),
    );
    if (portion.length === 0) return;
    await Promise.all(portion.map((child) => walk(child, files)));
  }
}

/** The folder that holds every file, with its slash, or nothing. */
function folderOf(files: Files): string {
  const [first = ""] = files.keys();
  const folder = first.slice(0, first.indexOf("/") + 1);
  return [...files.keys()].every((path) => path.startsWith(folder)) ? folder : "";
}

/** The name of the folder, or of the only file. */
export function nameOf(files: Files): string {
  const [first = ""] = files.keys();
  return folderOf(files).slice(0, -1) || (files.size === 1 ? first : "");
}

/** The files under their paths inside the folder, which is how the command line sends them. */
export function inFolder(files: Files): [path: string, file: File][] {
  const folder = folderOf(files);
  return Array.from(files, ([path, file]) => [path.slice(folder.length), file]);
}

/** Describes files in a few words, for example `ring_buffer.c` or `src, 12 files`. */
export function summarise(files: Files): string {
  const [first = ""] = files.keys();
  return files.size === 1
    ? first
    : [nameOf(files), `${files.size} files`].filter(Boolean).join(", ");
}
