/** Text in which backticks mark code. */
export function Prose({ text }: { text: string }) {
  return text.split("`").map((part, index) =>
    // biome-ignore lint/suspicious/noArrayIndexKey: the parts never change their order
    index % 2 ? <code key={index}>{part}</code> : part,
  );
}
