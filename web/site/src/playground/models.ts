/**
 * The language models that a visitor can choose.
 *
 * In a browser the first two take 1.9 and 2.5 GB of memory and the last one an estimated 4 GB. A
 * machine needs twice as much, because it has other things to do.
 */

export const MODELS = [
  {
    name: "Qwen3.5 0.8B",
    repo: "unsloth/Qwen3.5-0.8B-GGUF",
    file: "Qwen3.5-0.8B-Q4_K_M.gguf",
    bytes: 0.53e9,
    memory: 4,
  },
  {
    name: "Qwen3.5 2B",
    repo: "unsloth/Qwen3.5-2B-GGUF",
    file: "Qwen3.5-2B-Q4_K_M.gguf",
    bytes: 1.28e9,
    memory: 8,
  },
  {
    name: "Qwen3.5 4B",
    repo: "unsloth/Qwen3.5-4B-GGUF",
    file: "Qwen3.5-4B-Q4_K_M.gguf",
    bytes: 2.74e9,
    memory: 16,
  },
] as const;

export type LocalModel = (typeof MODELS)[number];

export function gigabytes(bytes: number): string {
  return (bytes / 1e9).toFixed(1);
}
