import { expose } from "comlink";
import { url } from "../links";
import type { Files, Program } from "./program";

/** What Emscripten makes of CBMC. An instance can run once. */
interface Instance {
  FS: { writeFile(path: string, content: string): void };
  callMain(command: string[]): number;
}

interface Options {
  print: (line: string) => void;
  printErr: (line: string) => void;
  instantiateWasm: (
    imports: WebAssembly.Imports,
    done: (instance: WebAssembly.Instance, module: WebAssembly.Module) => void,
  ) => void;
}

const FOLDER = new URL(url("cbmc/"), self.location.origin).href;

const compiled = WebAssembly.compileStreaming(fetch(`${FOLDER}cbmc.wasm`));
const script: Promise<{ default: (options: Options) => Promise<Instance> }> = import(
  /* @vite-ignore */ `${FOLDER}cbmc.mjs`
);

async function call(command: string[], files: Files) {
  const [module, { default: create }] = await Promise.all([compiled, script]);
  let stdout = "";
  let stderr = "";
  const instance = await create({
    print: (line) => {
      stdout += `${line}\n`;
    },
    printErr: (line) => {
      stderr += `${line}\n`;
    },
    instantiateWasm: (imports, done) => {
      WebAssembly.instantiate(module, imports).then((instance) => done(instance, module));
    },
  });
  for (const [path, content] of Object.entries(files)) instance.FS.writeFile(path, content);
  try {
    return { status: instance.callMain(command), stdout, stderr };
  } catch {
    // CBMC has explained on the error output why it gave up.
    return { status: 1, stdout: "", stderr };
  }
}

const cbmc: Program = {
  async version() {
    return (await call(["--version"], {})).stdout.trim();
  },
  /** The script maps each file to write to the command whose output it holds. */
  async run(script, files) {
    const calls: [string, string[]][] = Object.entries(JSON.parse(script));
    const results: Files = { stdout: "", stderr: "" };
    for (const [output, command] of calls) {
      const { status, stdout, stderr } = await call(command, files);
      results[output] = stdout;
      results.stderr += stderr;
      results.status ??= String(status);
    }
    return results;
  },
};

expose(cbmc);
