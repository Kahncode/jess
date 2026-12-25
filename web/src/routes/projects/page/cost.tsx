// What a task or a project cost (features §21): so far, and for a project, this month against a limit of its own.

import { useQuery } from "@tanstack/react-query";

import { Line, Lines } from "@/components/surfaces";
import { itemCostQuery, limitOn, limitsQuery } from "@/routes/costs/data";
import { LimitField } from "@/routes/costs/limit-field";
import { useFormat } from "@/shell/format";
import { type Detail, isProject } from "../data";

function ProjectLimit({ item }: { item: Detail }) {
  const { data: limits } = useQuery(limitsQuery);
  if (!limits) return null;
  const target = { project_id: item.id };
  return (
    <Line
      main="Most a month"
      note="In dollars. At the limit, what I do here by myself stops."
      end={<LimitField target={target} name={item.title} amount={limitOn(limits, target)} />}
    />
  );
}

/** A project always, for its limit; anything else once it cost something. */
export function CostPart({ item }: { item: Detail }) {
  const format = useFormat();
  const { data: cost } = useQuery(itemCostQuery(item.id));
  const project = isProject(item);
  if (!cost || (!project && cost.total === 0)) return null;
  return (
    <section className="p-section" aria-label="Model and search costs">
      <h2>Model and search costs</h2>
      <Lines>
        <Line main="So far" end={<span className="num">{format.dollars(cost.total)}</span>} />
        {project && (
          <Line
            main="This month"
            end={<span className="num">{format.dollars(cost.this_month)}</span>}
          />
        )}
        {project && <ProjectLimit item={item} />}
      </Lines>
    </section>
  );
}
