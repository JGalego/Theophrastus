import { Exit, runYosys, type Tree, version } from "@yowasp/yosys";
import { expose } from "comlink";

export type Files = Record<string, string>;

const yosys = {
  version,
  /** Returns the text files Yosys wrote and its output as `stdout`. */
  async run(script: string, files: Files): Promise<Files> {
    const decoder = new TextDecoder();
    let stdout = "";
    const append = (bytes: Uint8Array | null) => {
      if (bytes) stdout += decoder.decode(bytes, { stream: true });
    };
    const options = { stdout: append, stderr: append, fetchProgress: () => {} };
    const written = await Promise.resolve(
      runYosys(["-s", "script.ys"], { ...files, "script.ys": script }, options),
    ).catch((error) => {
      if (error instanceof Exit) return error.files;
      throw error;
    });
    return { ...texts(written ?? {}), stdout };
  },
};

function texts(tree: Tree): Files {
  const entries = Object.entries(tree).filter((entry) => typeof entry[1] === "string");
  return Object.fromEntries(entries) as Files;
}

export type Yosys = typeof yosys;

expose(yosys);
