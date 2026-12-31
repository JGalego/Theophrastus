import fifo from "../../../../examples/verilog/fifo_level.v?raw";
import type { Scene } from "../../../shared/Trace";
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
    name: "Vending machine",
    module: "vending_machine",
    question: "Can you get a free drink?",
    design: vending,
    specification: vendingSpecification,
    objective: "Show that nobody gets a drink and a refund at once.",
    violated: "A free drink. Now fix the machine and check it again.",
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
    violated: "Java had this bug for years. Now fix the search and check it again.",
    proven: "It took Java nine years.",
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
    violated: "That is a crash. Now fix the lights and check them again.",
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
    violated:
      "The specification claims it is impossible. The engine disagrees and rows them across.",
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
    violated: "An entry is lost. Now fix the counter and check it again.",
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
