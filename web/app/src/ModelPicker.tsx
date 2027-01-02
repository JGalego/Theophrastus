/** Which of the server's models to ask. The browser only ever sends its name. */

import { useState } from "react";
import type { Health } from "./api";

const KEY = "theophrastus.model";

export type Choice = ReturnType<typeof useModel>;

/** The model chosen last, or the server's default one. */
export function useModel(health?: Health) {
  const [stored, setStored] = useState(() => localStorage.getItem(KEY) ?? "");
  const models = health?.models ?? [];
  const model = models.find(({ id }) => id === stored) ?? models[0];
  function choose(id: string) {
    localStorage.setItem(KEY, id);
    setStored(id);
  }
  // Until the server has listed its models, what was chosen before still counts.
  const id = health ? (model?.id ?? "") : stored;
  return { models, model, id, choose };
}

/** Shows nothing if there is nothing to choose. */
export function ModelPicker({ models, model, choose }: Choice) {
  if (!model || models.length < 2) return null;
  return (
    <label className="picker">
      Model
      <select value={model.id} onChange={(event) => choose(event.target.value)}>
        {models.map(({ id, name, problem }) => (
          <option key={id} value={id}>
            {id}
            {name !== id && ` (${name})`}
            {problem && ", not ready"}
          </option>
        ))}
      </select>
    </label>
  );
}
