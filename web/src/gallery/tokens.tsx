import tokens from "../../design/tokens.json";

import { contrast } from "@/gallery/contrast";

type Mode = "light" | "dark";

const COLORS = tokens.color as Record<string, { light: string; dark: string; role: string }>;

/** Every color, with its value in this mode and its role. */
export function Colors({ mode }: { mode: Mode }) {
  return (
    <div className="grid grid-cols-[repeat(auto-fill,minmax(150px,1fr))] gap-x-3 gap-y-4">
      {Object.entries(COLORS).map(([name, color]) => (
        <div key={name}>
          <i
            className="mb-1.5 h-12 block rounded border border-line"
            style={{ background: `var(--${name})` }}
          />
          <b>{name}</b>
          <br />
          <span className="code muted">{color[mode]}</span>
          <br />
          <span className="small muted">{color.role}</span>
        </div>
      ))}
    </div>
  );
}

const TYPE = [
  ["h1", "Title", "text-title", "Besley 600"],
  ["h2", "Section", "text-section", "Besley 600"],
  ["h3", "Question", "text-question", "Besley 600"],
  ["p", "Body", "text-body", "Source Sans 3"],
  ["small", "Small", "text-small", "Source Sans 3"],
] as const;
const SAMPLE = "Nothing needs you before 18:00.";

/** The type styles. */
export function Type() {
  return (
    <div className="grid gap-4">
      {TYPE.map(([tag, name, size, font]) => (
        <div key={name}>
          <span className="small muted">
            {name} · {tokens.shared[size]} · {font}
          </span>
          {tag === "h1" ? (
            <h1>{SAMPLE}</h1>
          ) : tag === "h2" ? (
            <h2>{SAMPLE}</h2>
          ) : tag === "h3" ? (
            <h3>{SAMPLE}</h3>
          ) : (
            <p className={tag === "small" ? "small" : undefined}>{SAMPLE}</p>
          )}
        </div>
      ))}
    </div>
  );
}

/** Each contrast pair of tokens.json, measured in this mode. */
export function Contrast({ mode }: { mode: Mode }) {
  return (
    <table className="small contrast w-full border-collapse">
      <thead>
        <tr>
          <th className="text-left text-ink-muted">Contrast, this mode</th>
          <th className="text-left text-ink-muted">Measured</th>
          <th className="text-left text-ink-muted">Needs</th>
        </tr>
      </thead>
      <tbody>
        {tokens.contrast.map((pair) => {
          const front = COLORS[pair.front]?.[mode] ?? "#000000";
          const back = COLORS[pair.back]?.[mode] ?? "#000000";
          return (
            <tr key={pair.what} className="border-b border-line">
              <td className="py-1.5">{pair.what}</td>
              <td className="num">{contrast(front, back).toFixed(2)}</td>
              <td className="num muted">{pair.min}</td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}
