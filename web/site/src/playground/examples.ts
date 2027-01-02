import heartbleed from "../../../../examples/c/heartbleed.c?raw";
import transfer from "../../../../examples/cpp/transfer.cpp?raw";
import orderBook from "../../../../examples/rust/order_book.rs?raw";
import fifo from "../../../../examples/verilog/fifo_level.v?raw";
import type { Language } from "../../../shared/Editor";
import type { Scene } from "../../../shared/Trace";
import type { Evidence } from "../../../shared/types";
import search from "./examples/binary_search.c?raw";
import searchSpecification from "./examples/binary_search.spec.c?raw";
import fifoSpecification from "./examples/fifo_level.spec.v?raw";
import heartbleedSpecification from "./examples/heartbleed.spec.c?raw";
import leapYear from "./examples/leap_year.c?raw";
import leapYearSpecification from "./examples/leap_year.spec.c?raw";
import orderBookRecording from "./examples/order_book.json";
import orderBookSpecification from "./examples/order_book.spec.rs?raw";
import riverSpecification from "./examples/river_crossing.spec.v?raw";
import river from "./examples/river_crossing.v?raw";
import sorting from "./examples/sorting.c?raw";
import sortingSpecification from "./examples/sorting.spec.c?raw";
import lightsSpecification from "./examples/traffic_lights.spec.v?raw";
import lights from "./examples/traffic_lights.v?raw";
import transferSpecification from "./examples/transfer.spec.cpp?raw";
import vendingSpecification from "./examples/vending_machine.spec.v?raw";
import vending from "./examples/vending_machine.v?raw";

type Change = [from: string, to: string];

export interface Example {
  name: string;
  file: string;
  language: Language;
  /** The module the specification is about. Only Verilog does not say it in the specification. */
  module?: string;
  /** The function the specification is about, for the server to check. */
  symbol?: string;
  question: string;
  source: string;
  specification: string;
  objective: string;
  scene?: Scene;
  /** What to say when the property is violated and when the check passes. */
  violated: string;
  proven?: string;
  /** A piece of the source and what corrects it. */
  correction?: Change;
  /** The same for an example that is correct, to see it fail. */
  sabotage?: Change;
  /** The evidence before and after the correction, if the engine cannot run in a browser. */
  recorded?: { violated: Evidence; proven: Evidence };
}

const NOTHING = "–";
const coins = (count?: string) => "🪙".repeat(Number(count ?? 0));
const range = (from: number, to: number, picture: (index: number) => string) =>
  Array.from({ length: to - from }, (_, index) => picture(from + index)).join("");
const join = (...pictures: (string | false)[]) => pictures.filter(Boolean).join(" ") || NOTHING;
/** Shows a number of C, which can end in letters for its type. */
const amount = (number: number, unit = "") =>
  Number.isNaN(number) ? NOTHING : `${number.toLocaleString("en")}${unit}`;
const parse = (value = "") => Number.parseInt(value, 10);
/** Shows what C says about a year, which is `TRUE` if it is a leap year. */
const days = (leap?: string) => (leap ? `${leap === "TRUE" ? 366 : 365} days` : NOTHING);

export const EXAMPLES: [Example, ...Example[]] = [
  {
    name: "Heartbleed",
    file: "heartbleed.c",
    symbol: "heartbeat",
    language: "c",
    question: "Can a stranger read your memory?",
    source: heartbleed,
    specification: heartbleedSpecification,
    objective: "Show that the response never contains more than the request.",
    violated: "Half a million websites had this bug. Can you fix it?",
    proven: "Your secrets are safe.",
    correction: [
      "    memcpy(",
      "    if (length > received) {\n        return 0;\n    }\n    memcpy(",
    ],
    scene: ({ received, length }) => [
      ["You send", amount(parse(received), " bytes")],
      ["You get", amount(parse(length), " bytes")],
      ["Not yours", amount(Math.max(0, parse(length) - parse(received)), " bytes")],
    ],
  },
  {
    name: "Leap year",
    file: "leap_year.c",
    symbol: "is_leap_year_fast",
    language: "c",
    question: "Do both versions agree on every year?",
    source: leapYear,
    specification: leapYearSpecification,
    objective: "Show that both versions agree on every year from 1583 to 9999.",
    violated: "Excel makes the same mistake about 1900.",
    proven: "It looks wrong, yet it holds for every year. Can you break it?",
    sabotage: [" && (year % 25 != 0 || (year & 15) == 0)", ""],
    scene: ({ year, calendar, fast }) => [
      ["Year", year ?? NOTHING],
      ["Calendar", days(calendar)],
      ["Fast version", days(fast)],
    ],
  },
  {
    name: "Sorting",
    file: "sorting.c",
    symbol: "sort",
    language: "c",
    question: "Does it sort every hand?",
    source: sorting,
    specification: sortingSpecification,
    objective: "Show that the values ascend and that no card is lost.",
    violated: "The first card never moves.",
    proven: "Every hand of up to four cards, that is. Can you break it?",
    sabotage: ["place > 0", "place > 1"],
  },
  {
    name: "Binary search",
    file: "binary_search.c",
    symbol: "middle",
    language: "c",
    question: "Can the search leave its range?",
    source: search,
    specification: searchSpecification,
    objective: "Show that middle always lies between low and high.",
    violated: "Java had this bug for nine years. Can you fix it?",
    proven: "Quicker than Java.",
    correction: ["(low + high) / 2", "low + (high - low) / 2"],
    scene: ({ low, high }) => [
      ["Low", amount(parse(low))],
      ["High", amount(parse(high))],
      ["Low + high", amount((parse(low) + parse(high)) | 0)],
    ],
  },
  {
    name: "Bank transfer",
    file: "transfer.cpp",
    symbol: "transfer",
    language: "cpp",
    question: "Can you make money out of nothing?",
    source: transfer,
    specification: transferSpecification,
    objective: "Show that a transfer neither makes nor loses money.",
    violated: "Sending money to yourself pays. Can you fix it?",
    proven: "You have to earn it after all.",
    correction: [
      `    std::uint32_t remaining = from.balance - amount;
    std::uint32_t increased = to.balance + amount;
    from.balance = remaining;
    to.balance = increased;`,
      "    from.balance -= amount;\n    to.balance += amount;",
    ],
    scene: ({ first, "first.balance": balance, amount: sent, same }) => [
      ["You have", amount(parse(first?.match(/\d+/)?.[0]), " 🪙")],
      [same === "TRUE" ? "You send yourself" : "You send", amount(parse(sent), " 🪙")],
      ["Now you have", amount(parse(balance), " 🪙")],
    ],
  },
  {
    name: "Order book",
    file: "order_book.rs",
    symbol: "cost",
    language: "rust",
    question: "Can you get shares for free?",
    source: orderBook,
    specification: orderBookSpecification,
    objective: "Show that nobody gets shares for free.",
    violated: "Small orders cost nothing.",
    proven: "Everybody pays.",
    correction: orderBookRecording.correction as Change,
    recorded: orderBookRecording as unknown as Example["recorded"],
    scene: ({ shares, price }) => [
      ["Shares", shares ?? NOTHING],
      ["Price of 100", amount(parse(price), " cent")],
    ],
  },
  {
    name: "Vending machine",
    file: "vending_machine.v",
    language: "verilog",
    module: "vending_machine",
    question: "Can you get a free drink?",
    source: vending,
    specification: vendingSpecification,
    objective: "Show that nobody gets a drink and a refund at once.",
    violated: "A free drink! Can you fix it?",
    proven: "No more free drinks.",
    correction: ["            if (refund)", "            else if (refund)"],
    scene: ({ coin, buy, refund, credit, drink, returned }) => [
      ["You", join(coin === "1" && "🪙", buy === "1" && "buy", refund === "1" && "refund")],
      ["Credit", join(coins(credit))],
      ["You get", join(drink === "1" && "🥤", coins(returned))],
    ],
  },
  {
    name: "Traffic lights",
    file: "traffic_lights.v",
    language: "verilog",
    module: "traffic_lights",
    question: "Can both roads get green?",
    source: lights,
    specification: lightsSpecification,
    objective: "Show that both roads never have green at once.",
    violated: "That is a crash.",
    proven: "Everyone gets home. Can you break it?",
    sabotage: [
      "main_green <= 1;\n            side_green <= 0;\n        end else begin",
      "main_green <= 1;\n        end else begin",
    ],
    scene: ({ main_green, side_green, car, ambulance }) => [
      ["Main road", join(main_green === "1" ? "🟢" : "🔴", ambulance === "1" && "🚑")],
      ["Side road", join(side_green === "1" ? "🟢" : "🔴", car === "1" && "🚗")],
    ],
  },
  {
    name: "River crossing",
    file: "river_crossing.v",
    language: "verilog",
    module: "river_crossing",
    question: "Can everyone get across?",
    source: river,
    specification: riverSpecification,
    objective: "Show that the wolf, the goat and the cabbage never all get across.",
    violated: "We claimed it was impossible. The engine found the way.",
    scene: ({ farmer, wolf, goat, cabbage }) => {
      const on = (bank: string) =>
        join(
          farmer === bank && "🧑‍🌾",
          wolf === bank && "🐺",
          goat === bank && "🐐",
          cabbage === bank && "🥬",
        );
      return [
        ["This bank", on("0")],
        ["Far bank", on("1")],
      ];
    },
  },
  {
    name: "FIFO counter",
    file: "fifo_level.v",
    language: "verilog",
    module: "fifo_level",
    question: "Can it count past eight?",
    source: fifo,
    specification: fifoSpecification,
    objective: "Show that the level never goes past eight.",
    violated: "That entry is lost. Can you fix it?",
    proven: "Every entry has a place.",
    correction: ["write && !(read", "write && !full && !(read"],
    scene: ({ write, read, level }) => [
      ["Request", join(write === "1" && "write", read === "1" && "read")],
      ["Entries", range(0, Number(level), (index) => (index < 8 ? "🟩" : "🟥")) || NOTHING],
    ],
  },
];

/** The name of an example in the address of the page. */
export const slug = ({ name }: Example) => name.toLowerCase().replaceAll(" ", "-");
