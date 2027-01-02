// A number over time: what it was, and the line from there to its target. Its words are for everyone: the last value and
// the target are written on it, and a screen reader gets a sentence, then each reading.

export interface ChartPoint {
  /** In ms since the epoch. */
  at: number;
  value: number;
  /** "6.5 km, Sun 13/12", for a screen reader. */
  text: string;
}

export interface MeasureChartProps {
  /** What it shows, in a sentence. */
  label: string;
  /** The oldest first; at least one. */
  points: ChartPoint[];
  /** The target and its day. Without a day, there is no line to it. */
  target: { at: number | null; value: number };
  /** Written beside the last point and the target: "6.5 now", "10 km by 30/06/27". */
  now: string;
  goal: string;
  /** What the axes go over, and what is written along them. */
  from: number;
  to: number;
  values: { value: number; text: string }[];
  days: { at: number; text: string }[];
  /** Beside a list or on a phone: drawn for that width, so its words keep their size. */
  narrow?: boolean | undefined;
}

const HEIGHT = 204;
const TOP = 26;
const BOTTOM = 176;
const LETTER = 8;
// A label nearer to the right edge than this is written on its left
const LABEL = 90;

/** Where a day and a value go. */
function scales({ from, to, values, narrow }: MeasureChartProps) {
  const width = narrow ? 360 : 640;
  const left = 12 + LETTER * Math.max(...values.map(({ text }) => text.length));
  const right = width - 14;
  const low = Math.min(...values.map(({ value }) => value));
  const high = Math.max(...values.map(({ value }) => value));
  return {
    width,
    left,
    right,
    x: (at: number) => left + ((at - from) / (to - from || 1)) * (right - left),
    y: (value: number) => BOTTOM - ((value - low) / (high - low || 1)) * (BOTTOM - TOP),
  };
}

export function MeasureChart(props: MeasureChartProps) {
  const { label, points, target, now, goal, values, days } = props;
  const { width, left, right, x, y } = scales(props);
  const last = points.at(-1);
  if (!last) return null;
  const [lastX, lastY] = [x(last.at), y(last.value)];
  const line = points.map(({ at, value }) => `${String(x(at))},${String(y(value))}`).join(" ");
  const atEnd = lastX > right - LABEL;
  // Away from the target's own words, which are over it
  const under = lastY + 20 < BOTTOM || target.value > last.value;
  return (
    <figure className="p-chart">
      <svg
        className="p-chartline"
        viewBox={`0 0 ${String(width)} ${String(HEIGHT)}`}
        style={{ maxWidth: width }}
        role="img"
        aria-label={label}
      >
        {values.map(({ value, text }) => (
          <g key={value}>
            <path className="rule" d={`M${String(left)} ${String(y(value))}H${String(right)}`} />
            <text x={left - 8} y={y(value) + 5} textAnchor="end">
              {text}
            </text>
          </g>
        ))}
        {days.map(({ at, text }) => (
          <text key={at} x={x(at)} y={198}>
            {text}
          </text>
        ))}
        {target.at !== null && (
          <line className="ahead" x1={lastX} y1={lastY} x2={x(target.at)} y2={y(target.value)} />
        )}
        <polyline className="been" points={line} />
        {/* By its place: two readings can be of the same time */}
        {points.map(({ at, value }, index) => (
          <circle key={index} className="reading" cx={x(at)} cy={y(value)} r="4" />
        ))}
        {target.at !== null && (
          <>
            <circle className="target" cx={x(target.at)} cy={y(target.value)} r="5" />
            <text className="strong" x={right} y={y(target.value) - 10} textAnchor="end">
              {goal}
            </text>
          </>
        )}
        <text
          className="strong"
          x={atEnd ? lastX - 2 : lastX + 10}
          y={lastY + (under ? 20 : -12)}
          textAnchor={atEnd ? "end" : undefined}
        >
          {now}
        </text>
      </svg>
      <ol className="sr-only">
        {points.map(({ text }, index) => (
          <li key={index}>{text}</li>
        ))}
      </ol>
    </figure>
  );
}
