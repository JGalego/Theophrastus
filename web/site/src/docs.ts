/** The documentation, which lives in `docs` so that it can also be read on GitHub. */

import type { MarkdownInstance } from "astro";
import {
  AppWindow,
  Bot,
  Braces,
  Bug,
  CircleQuestionMark,
  Cog,
  Cpu,
  Download,
  FileCheck,
  Handshake,
  Landmark,
  ListChecks,
  type LucideIcon,
  MessageCircle,
  Paperclip,
  Pencil,
  Repeat,
  Settings,
  ShieldCheck,
  Sigma,
  Target,
  Terminal,
  Webhook,
  Wrench,
  ZoomIn,
} from "lucide-react";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { url } from "./links";

export interface Doc {
  name: string;
  title: string;
  /** The first paragraph without its markup. */
  summary: string;
  icon: LucideIcon;
  /** The address of the page, below that of the site. */
  path: string;
  markdown: string;
  html: string;
}

interface Section {
  title: string;
  docs: Doc[];
}

const LINK = /\b([\w-]+)\.md(#[\w-]+)?/;
/** Icons for headings, by their anchor. */
const ILLUSTRATIONS: Record<string, LucideIcon> = {
  "prove-properties": ShieldCheck,
  "find-counterexamples": Bug,
  "propose-corrections": Wrench,
  "say-what-it-does-not-know": CircleQuestionMark,
  "say-what-the-code-should-do": Target,
  "state-one-requirement-at-a-time": ListChecks,
  "mention-what-callers-guarantee": Handshake,
  "start-small": ZoomIn,
  "attach-your-documents": Paperclip,
  "answer-the-questions": MessageCircle,
};

const files = import.meta.glob<MarkdownInstance<object>>("../../../docs/*.md", { eager: true });

export const sections: Section[] = [
  await section("Get started", {
    overview: Landmark,
    installation: Download,
    objectives: Pencil,
    reports: FileCheck,
  }),
  await section("Ways to use it", {
    "web-app": AppWindow,
    "command-line": Terminal,
    "coding-agents": Bot,
    ci: Repeat,
    api: Webhook,
  }),
  await section("Languages", { "c-and-cpp": Braces, rust: Cog, verilog: Cpu, lean: Sigma }),
  await section("Reference", { configuration: Settings }),
];
export const docs = sections.flatMap((section) => section.docs);

async function section(title: string, icons: Record<string, LucideIcon>): Promise<Section> {
  const read = Object.entries(icons).map(([name, icon]) => doc(name, icon));
  return { title, docs: await Promise.all(read) };
}

async function doc(name: string, icon: LucideIcon): Promise<Doc> {
  const file = files[`../../../docs/${name}.md`];
  if (!file) throw new Error(`docs/${name}.md does not exist.`);
  const markdown = file.rawContent().trim();
  const [heading = "", summary = ""] = markdown.split("\n\n");
  const html = await file.compiledContent();
  return {
    name,
    title: heading.replace("# ", ""),
    summary: summary.replace(/\[(.+?)\]\(.+?\)/g, "$1").replaceAll("`", ""),
    icon,
    path: address(name),
    markdown,
    html: html
      .replace(new RegExp(`href="${LINK.source}"`, "g"), (_, page, anchor = "") => {
        return `href="${url(address(page))}${anchor}"`;
      })
      .replace(/<h[23] id="([\w-]+)">/g, (tag, anchor) => {
        const illustration = ILLUSTRATIONS[anchor];
        return illustration ? tag + renderToStaticMarkup(createElement(illustration)) : tag;
      }),
  };
}

function address(name: string): string {
  return name === "overview" ? "docs/" : `docs/${name}/`;
}

/** Replaces links between pages by the full address of the Markdown they lead to. */
export function standalone(markdown: string, site: URL | undefined): string {
  return markdown.replace(new RegExp(`\\]\\(${LINK.source}\\)`, "g"), (_, page, anchor = "") => {
    return `](${new URL(url(`docs/${page}.md`), site)}${anchor})`;
  });
}
