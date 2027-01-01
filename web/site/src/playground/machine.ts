/** Finds out whether the machine of the visitor can run a language model. */

import { gigabytes, type LocalModel } from "./models";

export interface Machine {
  /** Gigabytes of memory, which not every browser tells. */
  memory: number | undefined;
  /** Whether the graphics card can run a model. */
  graphics: boolean;
  /** Bytes the page may still store. */
  storage: number;
  /** Addresses of the models that are stored already. */
  downloaded: string[];
}

/** Takes what a browser does not tell for missing, because browsers differ in what they tell. */
export async function inspect(): Promise<Machine> {
  const [estimate, card, models] = await Promise.all([
    navigator.storage?.estimate().catch(() => undefined),
    navigator.gpu?.requestAdapter().catch(() => null),
    import("./llama").then(({ downloaded }) => downloaded()).catch(() => []),
  ]);
  const { quota = 0, usage = 0 } = estimate ?? {};
  return {
    memory: (navigator as { deviceMemory?: number }).deviceMemory,
    graphics: Boolean(card && !card.info?.isFallbackAdapter && "Suspending" in WebAssembly),
    storage: quota - usage,
    downloaded: models,
  };
}

export function isDownloaded({ file }: LocalModel, { downloaded }: Machine): boolean {
  return downloaded.some((address) => address.endsWith(`/${file}`));
}

/** Says what the machine lacks to run a model, or nothing if the model fits. */
export function obstacle(model: LocalModel, machine: Machine): string {
  if (machine.memory && machine.memory < model.memory) return `Needs ${model.memory} GB of memory`;
  if (!isDownloaded(model, machine) && machine.storage < model.bytes) {
    return `Needs ${gigabytes(model.bytes)} GB of storage`;
  }
  return "";
}
