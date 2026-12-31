/** Language models that run in the browser through llama.cpp. */

import type { Wllama } from "@wllama/wllama";
import wasm from "@wllama/wllama/esm/wasm/wllama.wasm?url";

const CONTEXT = 8192;

export const MODELS = [
  {
    name: "Qwen3.5 0.8B",
    repo: "unsloth/Qwen3.5-0.8B-GGUF",
    file: "Qwen3.5-0.8B-Q4_K_M.gguf",
    size: "0.5 GB",
  },
  {
    name: "Qwen3.5 2B",
    repo: "unsloth/Qwen3.5-2B-GGUF",
    file: "Qwen3.5-2B-Q4_K_M.gguf",
    size: "1.3 GB",
  },
  {
    name: "Qwen3.5 4B",
    repo: "unsloth/Qwen3.5-4B-GGUF",
    file: "Qwen3.5-4B-Q4_K_M.gguf",
    size: "2.7 GB",
  },
] as const;

export type LocalModel = (typeof MODELS)[number];

let current: { model: LocalModel; runtime: Wllama } | undefined;

/** Loads a model, which is downloaded once and then kept by the browser. */
export async function loadModel(
  model: LocalModel,
  signal: AbortSignal,
  progress: (share: number) => void,
): Promise<(request: string) => Promise<string>> {
  if (current?.model !== model) {
    await current?.runtime.exit();
    current = undefined;
    const { Wllama } = await import("@wllama/wllama");
    const runtime = new Wllama({ default: wasm }, { suppressNativeLog: true });
    await runtime.loadModelFromHF(model, {
      n_ctx: CONTEXT,
      signal,
      progressCallback: ({ loaded, total }) => progress(loaded / total),
    });
    current = { model, runtime };
  }
  const { runtime } = current;
  return async (request) => {
    const reply = await runtime.createChatCompletion({
      ...JSON.parse(request),
      chat_template_kwargs: { enable_thinking: false },
      abortSignal: signal,
    });
    return JSON.stringify(reply);
  };
}
