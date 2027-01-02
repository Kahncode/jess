// The people of a task can't be reached at a time that suits it (plan-item-1-with.js, D140): each one's hours, and the
// two ways on.

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { Button } from "@/components/button";
import { Card } from "@/components/surfaces";
import { useYourZone } from "@/routes/people/data";
import { reachText } from "@/routes/people/words";
import { capital } from "@/routes/rules/words";
import { useFormat } from "@/shell/format";
import type { Detail } from "../data";
import { OPEN } from "../statuses";
import { canHappenQuery } from "../when/data";
import { unmetText } from "../when/words";
import type { More } from "./more";

export function NoTime({ item, more }: { item: Detail; more: More }) {
  const format = useFormat();
  const yours = useYourZone();
  // Back from changing who it is with, the focus returns to the button that opened it
  const [left, setLeft] = useState(false);
  const { data: found } = useQuery({
    ...canHappenQuery(item.id, format.dayKey(new Date())),
    enabled: item.preset === "task" && item.reach_people && OPEN.includes(item.status),
  });
  // The last answer stays while its people change
  const people = item.reach_people && OPEN.includes(item.status) ? found?.unmet?.people : null;
  if (!found || !people?.length || !yours || more.panel === "people") return null;
  const title = capital(unmetText(format, found) ?? "");
  return (
    <Card label={title}>
      <div>
        <h3>{title}</h3>
        <p className="muted">
          {item.status === "planned" ? "So I can't plan this again." : "So I haven't planned this."}
        </p>
      </div>
      <div>
        {people.map((person) => (
          <div key={person.id} className="p-line">
            <span className="grow">{person.name}</span>
            <span className="small muted">{reachText(format, person, yours)}</span>
          </div>
        ))}
      </div>
      <div className="flex flex-wrap gap-2">
        <Button
          action="edit"
          autoFocus={left}
          onClick={() => {
            setLeft(true);
            more.setPanel("people");
          }}
        >
          Change who it&apos;s with
        </Button>
        <Button
          action="plan"
          onClick={() => {
            more.run((w) => w.planAnyway(item.id));
          }}
        >
          Plan it anyway
        </Button>
      </div>
    </Card>
  );
}
