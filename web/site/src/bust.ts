/** Lets the bust on the front page speak. */

import { SAYINGS, type Saying } from "./sayings";

const bust = document.querySelector("#intro .portrait") as HTMLButtonElement;
const saying = document.querySelector(".saying") as HTMLElement;
let next = 0;

function say([text, source]: Saying) {
  const quote = document.createElement("q");
  quote.textContent = text;
  const origin = document.createElement("cite");
  origin.textContent = source;
  const bubble = document.createElement("p");
  bubble.className = "bubble";
  bubble.append(quote, origin);
  saying.replaceChildren(bubble);
}

bust.addEventListener("click", () => {
  say(SAYINGS[next] as Saying);
  next = (next + 1) % SAYINGS.length;
});

document.addEventListener("click", ({ target }) => {
  if (![bust, saying].some((part) => part.contains(target as Node))) saying.replaceChildren();
});
