/** Language models that run in the browser through llama.cpp. */

import { CacheManager, type ChatCompletionParams, Wllama } from "@wllama/wllama";
import wasm from "@wllama/wllama/esm/wasm/wllama.wasm?url";
import type { LocalModel } from "./models";

const CONTEXT = 8192;
const LONGEST_ANSWER = 800;
/** Small enough to tell several times how much of a prompt the model has read. */
const BATCH = 128;

let current: { model: LocalModel; runtime: Wllama } | undefined;
/** Settles when no model is being loaded any more. */
let loading: Promise<unknown> = Promise.resolve();

/** How many bytes of a model have arrived or how many tokens of a prompt have been read. */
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

async function load(
  model: LocalModel,
  signal: AbortSignal,
  onProgress: (progress: Progress) => void,
): Promise<Wllama> {
  signal.throwIfAborted();
  if (current?.model === model) return current.runtime;
  await current?.runtime.exit();
  current = undefined;
  const runtime = new Wllama({ default: wasm }, { suppressNativeLog: true });
  await runtime.loadModelFromHF(model, {
    n_ctx: CONTEXT,
    n_batch: BATCH,
    signal,
    progressCallback: onProgress,
  });
  current = { model, runtime };
  return runtime;
}

/** Loads a model, which the browser downloads once. `onRead` and `onText` follow its work. */
export async function loadModel(
  model: LocalModel,
  signal: AbortSignal,
  onProgress: (progress: Progress) => void,
  onRead: (progress: Progress) => void,
  onText: (text: string) => void,
): Promise<(request: string) => Promise<string>> {
  // The signal only stops a download. A model that has arrived loads to the end, and the next
  // request waits for it, so that no model is ever in memory twice.
  const loaded = loading.then(() => load(model, signal, onProgress));
  loading = loaded.catch(() => {});
  const runtime = await loaded;
  signal.throwIfAborted();
  return async (request) => {
    let content = "";
    let finish_reason: string | null | undefined;
    const parameters: ChatCompletionParams = JSON.parse(request);
    const stream = await runtime.createChatCompletion({
      ...parameters,
      stream: true,
      return_progress: true,
      max_tokens: LONGEST_ANSWER,
      chat_template_kwargs: { enable_thinking: false },
      abortSignal: signal,
    });
    for await (const { choices, prompt_progress } of stream) {
      if (prompt_progress) {
        const { processed, cache, total } = prompt_progress;
        onRead({ loaded: processed - cache, total: total - cache });
        continue;
      }
      content += choices[0]?.delta.content ?? "";
      finish_reason = choices[0]?.finish_reason;
      onText(content);
    }
    return JSON.stringify({ choices: [{ message: { content }, finish_reason }] });
  };
}
