/** Runs the Python code of Theophrastus, which decides which program to run. */

import { expose, type Remote, wrap } from "comlink";
import { loadPyodide } from "pyodide";
import type { Evidence, Run } from "../../../shared/types";
import { url } from "../links";
import { failure, type Program } from "./program";

type Chat = (request: string) => Promise<string>;

const PYTHON = new URL(url("python/"), self.location.origin).href;
const START = {
  cbmc: () => new Worker(new URL("./cbmc.worker.ts", import.meta.url), { type: "module" }),
  yosys: () => new Worker(new URL("./yosys.worker.ts", import.meta.url), { type: "module" }),
};

type Name = keyof typeof START;

interface Running {
  worker: Worker;
  program: Remote<Program>;
  /** Asked for once, because this loads the program. */
  version: Promise<string>;
}

// Comlink closes a connection when its proxy is collected, so it has to live with the worker.
const running = new Map<Name, Running>();

function open(name: Name): Running {
  const found = running.get(name);
  if (found) return found;
  const worker = START[name]();
  const program = wrap<Program>(worker);
  const opened = { worker, program, version: Promise.race([program.version(), failure(worker)]) };
  running.set(name, opened);
  return opened;
}

async function run(name: Name, script: string, files: string, seconds: number): Promise<string> {
  const { worker, program } = open(name);
  const timeout = new Promise<null>((resolve) => setTimeout(resolve, seconds * 1000, null));
  const results = await Promise.race([program.run(script, JSON.parse(files)), timeout]);
  if (!results) {
    worker.terminate();
    running.delete(name);
  }
  return JSON.stringify(results ?? {});
}

const versionOf = (name: Name) => open(name).version;

async function download(address: string): Promise<ArrayBuffer> {
  const reply = await fetch(address);
  if (!reply.ok) throw new Error("The engine did not arrive. Load the page again.");
  return reply.arrayBuffer();
}

async function load() {
  const [python, packages] = await Promise.all([
    loadPyodide({ indexURL: PYTHON }),
    download(`${PYTHON}packages.zip?${import.meta.env.BUILD}`),
  ]);
  const [folder] = python.runPython("import site; site.getsitepackages()").toJs();
  python.unpackArchive(packages, "zip", { extractDir: folder });
  return python.pyimport("theophrastus.browser").Page(run, versionOf);
}

const page = load();

const engine = {
  /** Resolves when everything is there to check a file. */
  async ready(file: string): Promise<void> {
    await Promise.all([page, versionOf(file.endsWith(".v") ? "yosys" : "cbmc")]);
  },
  async check(
    file: string,
    source: string,
    module: string | undefined,
    specification: string,
  ): Promise<Evidence> {
    return JSON.parse(await (await page).check(file, source, module ?? "", specification));
  },
  async investigate(
    file: string,
    source: string,
    objective: string,
    model: string,
    chat: Chat,
    report: (message: string, run: Run) => void,
  ): Promise<void> {
    const tell = (message: string, run: string) => report(message, JSON.parse(run));
    await (await page).investigate(file, source, objective, model, chat, tell);
  },
};

export type Engine = typeof engine;

expose(engine);
