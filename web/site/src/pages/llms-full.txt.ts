/** The whole documentation in one file, for language models. */

import type { APIRoute } from "astro";
import { docs, standalone } from "../docs";

export const GET: APIRoute = ({ site }) =>
  new Response(`${docs.map(({ markdown }) => standalone(markdown, site)).join("\n\n")}\n`);
