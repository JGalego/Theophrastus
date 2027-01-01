import { Gpu, HardDrive, MemoryStick } from "lucide-react";
import { useEffect, useState } from "react";
import { inspect, isDownloaded, type Machine, obstacle } from "./machine";
import { gigabytes, type LocalModel, MODELS } from "./models";

interface Props {
  chosen: LocalModel | undefined;
  onChoose: (model: LocalModel | undefined) => void;
}

/** Offers the models that fit the machine of the visitor and says why the others do not. */
export function ModelPicker({ chosen, onChoose }: Props) {
  const [machine, setMachine] = useState<Machine>();

  useEffect(() => {
    inspect().then(setMachine);
  }, []);

  useEffect(() => {
    if (machine && !(chosen && fits(chosen, machine))) onChoose(suggest(machine));
  }, [machine, chosen, onChoose]);

  return (
    <fieldset className="models">
      <legend className="hidden">Model</legend>
      {MODELS.map((model) => (
        <label key={model.name} className="choice">
          <input
            type="radio"
            name="model"
            checked={model === chosen}
            disabled={!machine || !fits(model, machine)}
            onChange={() => onChoose(model)}
          />
          {model.name}
          <span className="muted">{machine && describe(model, machine)}</span>
        </label>
      ))}
      {machine && (
        <ul className="machine muted" aria-label="Your machine">
          <li>
            <MemoryStick />
            {machine.memory ? `${machine.memory} GB of memory` : "Memory unknown to this browser"}
          </li>
          <li>
            <HardDrive />
            {gigabytes(machine.storage)} GB of free storage
          </li>
          <li>
            <Gpu />
            {machine.graphics ? "Graphics card" : "No usable graphics card"}
          </li>
        </ul>
      )}
    </fieldset>
  );
}

function fits(model: LocalModel, machine: Machine): boolean {
  return !obstacle(model, machine);
}

function describe(model: LocalModel, machine: Machine): string {
  const size = `${gigabytes(model.bytes)} GB`;
  return obstacle(model, machine) || (isDownloaded(model, machine) ? "Downloaded" : size);
}

/**
 * Prefers what is downloaded already, and otherwise a size that most machines can run, or the
 * smallest if the browser does not tell the memory.
 */
function suggest(machine: Machine): LocalModel | undefined {
  const fitting = MODELS.filter((model) => fits(model, machine));
  return (
    fitting.findLast((model) => isDownloaded(model, machine)) ??
    (machine.memory ? fitting.findLast(({ memory }) => memory <= 8) : fitting[0])
  );
}
