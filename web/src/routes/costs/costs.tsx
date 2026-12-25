// Model and search costs (features §21, jess-activity.js): what this month went to, by use, by space and by model. The
// meter in the header opens it.

import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";

import { Icon } from "@/components/icon";
import { Line, Lines, Warning } from "@/components/surfaces";
import { Section } from "@/routes/settings/section";
import { useFormat } from "@/shell/format";
import { breakdownQuery, type CostLine, meterQuery } from "./data";
import { LIMIT_REACHED, lineName } from "./words";

function By({ title, lines }: { title: string; lines: readonly CostLine[] }) {
  const format = useFormat();
  return (
    <Section title={title}>
      <Lines>
        {lines.map((line) => (
          <Line
            key={`${line.kind} ${line.key ?? ""}`}
            main={lineName(line)}
            end={<span className="num">{format.dollars(line.cost)}</span>}
          />
        ))}
      </Lines>
    </Section>
  );
}

function Spent() {
  const format = useFormat();
  const { data: spent, isError } = useQuery(breakdownQuery);
  if (isError) return <Warning>I can&apos;t read what this month cost. Try again later.</Warning>;
  if (!spent) return null;
  if (!spent.by_use.length)
    return <p className="muted">Nothing yet in {format.month(spent.month)}.</p>;
  return (
    <>
      <By title="Cost by use" lines={spent.by_use} />
      <By title="Cost by space" lines={spent.by_space} />
      <By title="Cost by model or service" lines={spent.by_model} />
    </>
  );
}

export function CostsScreen() {
  const format = useFormat();
  const { data: meter } = useQuery(meterQuery);
  return (
    <div className="narrow">
      <div className="page">
        <Link className="link back" to="/activity">
          <Icon name="left" />
          Activity
        </Link>
        <div>
          <h1>Model and search costs</h1>
          {meter && (
            <p className="muted num">
              {format.dollars(meter.used)} of {format.dollars(meter.limit)} in{" "}
              {format.month(meter.month)}
            </p>
          )}
        </div>
        {meter?.level === "reached" && <Warning>{LIMIT_REACHED}</Warning>}
        <Spent />
        <p className="small muted">
          The limits are in{" "}
          <Link className="link" to="/settings/$page" params={{ page: "tools-and-models" }}>
            Tools and models
          </Link>
          .
        </p>
      </div>
    </div>
  );
}
