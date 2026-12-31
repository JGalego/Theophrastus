/** Language models that run in the browser through llama.cpp. */

import { CacheManager, type ChatCompletionParams, Wllama } from "@wllama/wllama";
import wasm from "@wllama/wllama/esm/wasm/wllama.wasm?url";
import type { LocalModel } from "./models";

const CONTEXT = 8192;
const LONGEST_ANSWER = 800;

let current: { model: LocalModel; runtime: Wllama } | undefined;

/** How many bytes of a model have arrived. */
export interface Progress {
  loaded: number;
  total: number;
}

/** Returns the addresses of the models that have arrived completely. */
export async function downloaded(): Promise<string[]> {
  const files = await new CacheManager().list();
  return files
    .filter(({ size, metadata }) => size === metadata.originalSize)
    .map(({ metadata }) => metadata.originalURL);
}

/** Loads a model, which the browser downloads once. `onText` receives what the model writes. */
export async function loadModel(
  model: LocalModel,
  signal: AbortSignal,
  onProgress: (progress: Progress) => void,
  onText: (text: string) => void,
): Promise<(request: string) => Promise<string>> {
  if (current?.model !== model) {
    await current?.runtime.exit();
    current = undefined;
    const runtime = new Wllama({ default: wasm }, { suppressNativeLog: true });
    await runtime.loadModelFromHF(model, {
      n_ctx: CONTEXT,
      signal,
      progressCallback: onProgress,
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
      onText(content);
    }
    return JSON.stringify({ choices: [{ message: { content }, finish_reason }] });
  };
}
