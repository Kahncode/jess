// Beside a card that suggests a change of model (daily-1-items.js, "A better model"): the two side by side, by their
// public scores, their prices and what last month's use costs with each.

import { Part } from "@/routes/inbox/beside";
import type { Card } from "@/routes/inbox/data";
import { sideBySide } from "@/routes/inbox/model-words";
import { besideOf } from "@/routes/inbox/time-words";
import { useFormat } from "@/shell/format";

/** Beside the card open, when it is about a model. */
export function ModelAside({ card }: { card: Card }) {
  const format = useFormat();
  const beside = besideOf(card, "model");
  if (!beside) return null;
  const { heads, rows } = sideBySide(format, beside);
  const scored = beside.yours.score != null || beside.other.score != null;
  return (
    <aside className="inbox-aside">
      <Part title="Side by side">
        <table className="p-table inbox-models">
          <thead>
            <tr>
              <td />
              {heads.map((name, i) => (
                <th key={i} scope="col">
                  {name}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map(([name, yours, other]) => (
              <tr key={name}>
                <th scope="row">{name}</th>
                <td>{yours}</td>
                <td>{other}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Part>
      <p className="small muted">
        {scored && "The scores are public ones, from OpenRouter. "}I didn&apos;t test it on your
        tasks.
        {beside.yours.last_month != null &&
          " Both costs are what you used last month, at today's prices."}
        {!beside.ends_on && " You can change back in one tap."}
      </p>
    </aside>
  );
}
