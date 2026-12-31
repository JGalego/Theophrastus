import fifo from "../../../../examples/verilog/fifo_level.v?raw";
import type { Scene } from "../../../shared/Trace";
import averageSpecification from "./examples/average.spec.v?raw";
import average from "./examples/average.v?raw";
import searchSpecification from "./examples/binary_search.spec.v?raw";
import search from "./examples/binary_search.v?raw";
import fifoSpecification from "./examples/fifo_level.spec.v?raw";
import riverSpecification from "./examples/river_crossing.spec.v?raw";
import river from "./examples/river_crossing.v?raw";
import lightsSpecification from "./examples/traffic_lights.spec.v?raw";
import lights from "./examples/traffic_lights.v?raw";
import vendingSpecification from "./examples/vending_machine.spec.v?raw";
import vending from "./examples/vending_machine.v?raw";

export interface Example {
  name: string;
  module: string;
  question: string;
  design: string;
  specification: string;
  objective: string;
  scene: Scene;
  /** What to say when the property is violated and when it is proven. */
  violated: string;
  proven?: string;
  /** A piece of the design and what corrects it. */
  correction?: [from: string, to: string];
}

const NOTHING = "–";
const coins = (count?: string) => "🪙".repeat(Number(count ?? 0));
const range = (from: number, to: number, picture: (index: number) => string) =>
  Array.from({ length: to - from }, (_, index) => picture(from + index)).join("");
const join = (...pictures: (string | false)[]) => pictures.filter(Boolean).join(" ") || NOTHING;

export const EXAMPLES: [Example, ...Example[]] = [
  {
    name: "Average",
    module: "average",
    question: "Can you break it? Find two numbers whose average does not lie between them.",
    design: average,
    specification: averageSpecification,
    objective: "Show that the average of two numbers lies between them.",
    violated: "The sum does not fit into eight bits. Can you fix it?",
    proven: "Now nobody can break it.",
    correction: [
      "assign result = (first + second) >> 1;",
      "wire [8:0] sum = first + second;\n    assign result = sum >> 1;",
    ],
    scene: ({ first, second, result }) => [
      ["First", first ?? NOTHING],
      ["Second", second ?? NOTHING],
      ["Average", result ?? NOTHING],
    ],
  },
  {
    name: "Vending machine",
    module: "vending_machine",
    question: "Can you get a free drink?",
    design: vending,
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
    name: "Binary search",
    module: "binary_search",
    question: "Can the search leave its range?",
    design: search,
    specification: searchSpecification,
    objective: "Show that middle always lies between low and high.",
    violated: "Java had this bug for nine years. Can you fix it?",
    proven: "Quicker than Java.",
    correction: ["(low + high) >> 1", "low + ((high - low) >> 1)"],
    scene: ({ low, middle, high }) => {
      const within = (index: number) => Number(low) <= index && index <= Number(high);
      const cell = (index: number) => {
        if (index === Number(middle)) return within(index) ? "🟦" : "🟥";
        return within(index) ? "🟩" : "⬜";
      };
      return [["Table", range(0, 16, cell)]];
    },
  },
  {
    name: "Traffic lights",
    module: "traffic_lights",
    question: "Can both roads get green?",
    design: lights,
    specification: lightsSpecification,
    objective: "Show that both roads never have green at once.",
    violated: "That is a crash. Can you fix it?",
    proven: "Everyone gets home.",
    correction: [
      "main_green <= 1;\n        end else begin",
      "main_green <= 1;\n            side_green <= 0;\n        end else begin",
    ],
    scene: ({ main_green, side_green, car, ambulance }) => [
      ["Main road", join(main_green === "1" ? "🟢" : "🔴", ambulance === "1" && "🚑")],
      ["Side road", join(side_green === "1" ? "🟢" : "🔴", car === "1" && "🚗")],
    ],
  },
  {
    name: "River crossing",
    module: "river_crossing",
    question: "Can everyone get across?",
    design: river,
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
    module: "fifo_level",
    question: "Can it count past eight?",
    design: fifo,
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
