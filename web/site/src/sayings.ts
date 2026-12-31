/**
 * Lets the bust on the front page speak.
 *
 * Characters: translated by R. C. Jebb, 1909, https://archive.org/details/cu31924026602171
 * Diogenes Laertius: Lives of Eminent Philosophers, book 5, translated by R. D. Hicks, 1925,
 * https://en.wikisource.org/wiki/Lives_of_the_Eminent_Philosophers/Book_V
 */

const DIOGENES = "Quoted by Diogenes Laertius";
const SAYINGS: [text: string, source: string][] = [
  // Diogenes Laertius 5.39
  ["An unbridled horse ought to be trusted sooner than a badly-arranged discourse.", DIOGENES],
  // Characters 2, page 39
  [
    "Flattery may be considered as a mode of companionship degrading but profitable to him who flatters.",
    "Characters, on the flatterer",
  ],
  // Characters 14, page 83
  [
    "The Stupid man is one who, after doing a sum and setting down the total, will ask the person sitting next him ‘What does it come to?’",
    "Characters, on the stupid man",
  ],
  // Diogenes Laertius 5.40, "He used constantly to say that in our expenditure"
  ["In our expenditure the item that costs most is time.", DIOGENES],
  // Characters 7, page 103
  [
    "Loquacity, if one should wish to define it, would seem to be an incontinence of talk.",
    "Characters, on the loquacious man",
  ],
  // Characters 18, page 117
  [
    "He will carry his money himself, and sit down every two-hundred yards to count it.",
    "Characters, on the distrustful man",
  ],
];

const bust = document.querySelector("#intro .portrait") as HTMLButtonElement;
const saying = document.querySelector(".saying") as HTMLElement;
let next = 0;

function say([text, source]: [string, string]) {
  const quote = document.createElement("q");
  quote.textContent = text;
  const origin = document.createElement("cite");
  origin.textContent = source;
  const bubble = document.createElement("p");
  bubble.append(quote, origin);
  saying.replaceChildren(bubble);
}

bust.addEventListener("click", () => {
  say(SAYINGS[next] as [string, string]);
  next = (next + 1) % SAYINGS.length;
});

document.addEventListener("click", ({ target }) => {
  if (![bust, saying].some((part) => part.contains(target as Node))) saying.replaceChildren();
});
