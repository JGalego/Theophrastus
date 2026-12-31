/** Runs the Python code of Theophrastus. Yosys gets a worker of its own so that it can be stopped. */

import { expose, wrap } from "comlink";
import { loadPyodide } from "pyodide";
import type { Evidence, Run } from "../../../shared/types";
import { url } from "../links";
import type { Yosys } from "./yosys.worker";

export type Chat = (request: string) => Promise<string>;

const PYTHON = new URL(url("python/"), self.location.origin).href;
const DESIGN = "design.v";

let yosys = open();

function open() {
  const worker = new Worker(new URL("./yosys.worker.ts", import.meta.url), { type: "module" });
  // Comlink closes the connection when this proxy is collected, so it has to live with the worker.
  return { worker, remote: wrap<Yosys>(worker) };
}

async function runYosys(script: string, files: string, seconds: number): Promise<string> {
  const timeout = new Promise<null>((resolve) => setTimeout(resolve, seconds * 1000, null));
  const results = await Promise.race([yosys.remote.run(script, JSON.parse(files)), timeout]);
  if (!results) {
    yosys.worker.terminate();
    yosys = open();
  }
  return JSON.stringify(results ?? {});
}

async function load() {
  const [python, packages, version] = await Promise.all([
    loadPyodide({ indexURL: PYTHON }),
    fetch(`${PYTHON}packages.zip`).then((reply) => reply.arrayBuffer()),
    yosys.remote.version,
  ]);
  const [folder] = python.runPython("import site; site.getsitepackages()").toJs();
  python.unpackArchive(packages, "zip", { extractDir: folder });
  return python.pyimport("theophrastus.browser").Page(runYosys, version);
}

const page = load();

const engine = {
  async ready(): Promise<void> {
    await page;
  },
  async check(design: string, module: string, specification: string): Promise<Evidence> {
    return JSON.parse(await (await page).check(DESIGN, design, module, specification));
  },
  async investigate(
    design: string,
    objective: string,
    chat: Chat,
    report: (message: string, run: Run) => void,
  ): Promise<void> {
    await (await page).investigate(
      DESIGN,
      design,
      objective,
      chat,
      (message: string, run: string) => report(message, JSON.parse(run)),
    );
  },
};

export type Engine = typeof engine;

expose(engine);
