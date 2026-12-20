/** Done, in progress, waiting to start, or not planned yet (dashed). */
export type StepStatus = "done" | "active" | "waiting" | "unplanned";

export interface Step {
  id: string;
  label: string;
  /** Its place: steps in the same column can run side by side. */
  column: number;
  row: number;
  status: StepStatus;
  /** The steps it waits for. */
  after?: string[] | undefined;
}

const [WIDTH, HEIGHT, ACROSS, DOWN] = [96, 32, 136, 54];
const STROKE: Record<StepStatus, string> = {
  done: "var(--status-done)",
  active: "var(--status-active)",
  waiting: "var(--ink-muted)",
  unplanned: "var(--ink-muted)",
};
const place = (step: Step) => ({ x: 4 + step.column * ACROSS, y: 10 + step.row * DOWN });

/** A project's steps as a graph: what waits for what, and where each one is. */
export function TimelineGraph({ steps, label }: { steps: Step[]; label: string }) {
  const at = new Map(steps.map((step) => [step.id, place(step)]));
  const width = Math.max(...steps.map((step) => place(step).x)) + WIDTH + 4;
  const height = Math.max(...steps.map((step) => place(step).y)) + HEIGHT + 12;
  const edges = steps.flatMap((step) =>
    (step.after ?? []).map((from) => ({ from: at.get(from), to: place(step), step })),
  );
  return (
    <svg
      className="timeline w-full"
      viewBox={`0 0 ${String(width)} ${String(height)}`}
      role="img"
      aria-label={label}
    >
      <g fill="none" stroke="var(--ink-muted)" strokeWidth="1.5">
        {edges.map(({ from, to, step }) =>
          from ? (
            <path
              key={`${String(from.x)}-${String(from.y)}-${step.id}`}
              d={`M${String(from.x + WIDTH)} ${String(from.y + HEIGHT / 2)}h${String((to.x - from.x - WIDTH) / 2)}V${String(to.y + HEIGHT / 2)}H${String(to.x)}`}
              strokeDasharray={step.status === "unplanned" ? "4 4" : undefined}
            />
          ) : null,
        )}
      </g>
      {steps.map((step) => {
        const { x, y } = place(step);
        return (
          <g key={step.id} data-status={step.status}>
            <rect
              x={x}
              y={y}
              width={WIDTH}
              height={HEIGHT}
              rx="6"
              fill="var(--paper-raised)"
              stroke={STROKE[step.status]}
              strokeWidth="1.5"
              strokeDasharray={step.status === "unplanned" ? "4 4" : undefined}
            />
            <text x={x + 10} y={y + 21} fill="var(--ink)" className="small">
              {step.label}
            </text>
          </g>
        );
      })}
    </svg>
  );
}
