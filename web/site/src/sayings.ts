/**
 * What the bust of Theophrastus says.
 *
 * Characters: translated by R. C. Jebb, 1909, https://archive.org/details/cu31924026602171
 * Diogenes Laertius: Lives of Eminent Philosophers, book 5, translated by R. D. Hicks, 1925,
 * https://en.wikisource.org/wiki/Lives_of_the_Eminent_Philosophers/Book_V
 */

const DIOGENES = "Quoted by Diogenes Laertius";

export type Saying = [text: string, source: string];

export const SAYINGS: Saying[] = [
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
  // Diogenes Laertius 5.40, "He used constantly to say that in our expenditure"
  ["In our expenditure the item that costs most is time.", DIOGENES],
];
