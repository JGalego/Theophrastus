/** Language models that run in the browser through llama.cpp. */

import type { ChatCompletionParams, Wllama } from "@wllama/wllama";
import wasm from "@wllama/wllama/esm/wasm/wllama.wasm?url";

const CONTEXT = 8192;
const LONGEST_ANSWER = 1500;

export const MODELS = [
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

/** Loads a model, which the browser downloads once. `report` receives the progress in words. */
export async function loadModel(
  model: LocalModel,
  signal: AbortSignal,
  report: (progress: string) => void,
): Promise<(request: string) => Promise<string>> {
  if (current?.model !== model) {
    await current?.runtime.exit();
    current = undefined;
    const { Wllama } = await import("@wllama/wllama");
    const runtime = new Wllama({ default: wasm }, { suppressNativeLog: true });
    await runtime.loadModelFromHF(model, {
      n_ctx: CONTEXT,
      signal,
      progressCallback: ({ loaded, total }) =>
        report(`Downloading the model, ${Math.floor((loaded / total) * 100)}%`),
    });
    current = { model, runtime };
  }
  const { runtime } = current;
  return async (request) => {
    let content = "";
    let finish_reason: string | null | undefined;
    const parameters: ChatCompletionParams = JSON.parse(request);
    const stream = await runtime.createChatCompletion({
      ...parameters,
      stream: true,
      max_tokens: LONGEST_ANSWER,
      chat_template_kwargs: { enable_thinking: false },
      abortSignal: signal,
    });
    for await (const { choices } of stream) {
      content += choices[0]?.delta.content ?? "";
      finish_reason = choices[0]?.finish_reason;
      report(content);
    }
    return JSON.stringify({ choices: [{ message: { content }, finish_reason }] });
  };
}
