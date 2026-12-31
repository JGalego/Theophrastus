/** An index of the documentation for language models, as described at https://llmstxt.org. */

import type { APIRoute } from "astro";
import { sections } from "../docs";
import { REPOSITORY, SUMMARY, url } from "../links";

export const GET: APIRoute = ({ site }) => {
  const link = (title: string, address: string, about: string) =>
    `- [${title}](${address}): ${about}`;
  const here = (path: string) => String(new URL(url(path), site));
  const parts = [
    "# Theophrastus",
    `> ${SUMMARY}`,
    ...sections.map(({ title, docs }) =>
      [
        `## ${title}`,
        "",
        ...docs.map((doc) => link(doc.title, here(`docs/${doc.name}.md`), doc.summary)),
      ].join("\n"),
    ),
    [
      "## Optional",
      "",
      link("Everything in one file", here("llms-full.txt"), "All pages above."),
      link("Source code", REPOSITORY, "The repository, with examples to try."),
    ].join("\n"),
  ];
  return new Response(`${parts.join("\n\n")}\n`);
};
