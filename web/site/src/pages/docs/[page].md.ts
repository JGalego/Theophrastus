import type { APIRoute } from "astro";
import { type Doc, docs, standalone } from "../../docs";

export const getStaticPaths = () =>
  docs.map((doc) => ({ params: { page: doc.name }, props: { doc } }));

export const GET: APIRoute<{ doc: Doc }> = ({ props, site }) =>
  new Response(`${standalone(props.doc.markdown, site)}\n`);
