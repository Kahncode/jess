// Settings, Skills and scripts, Keeping things in order (setup-skills.js): how often Jess goes through its skills and
// scripts, and whether it looks back on its own work.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";

import { api, type Schemas } from "@/api/client";
import { Segmented } from "@/components/segmented";
import { Line, Lines, Warning } from "@/components/surfaces";
import { Section } from "@/routes/settings/parts";
import { useSending } from "@/routes/settings/use-sending";
import { readAgain } from "@/shell/live";
import { settingsQuery } from "@/shell/queries";
import { useWrite } from "@/shell/undo-context";

type Upkeep = Schemas["Upkeep"];

const OFTEN: { id: Upkeep; label: string; when: string }[] = [
  { id: "weekly", label: "Weekly", when: "Early on Sundays. " },
  { id: "monthly", label: "Monthly", when: "Early on the first Sunday of the month. " },
  { id: "off", label: "Off", when: "" },
];
const ON_OFF = [
  { id: "on", label: "On" },
  { id: "off", label: "Off" },
];

export function InOrder() {
  const { data: settings } = useQuery(settingsQuery);
  const write = useWrite();
  const queryClient = useQueryClient();
  const { refused, send } = useSending();
  if (!settings) return null;
  const change = (body: Partial<Schemas["ChangeSettings"]>) =>
    void send(async () => {
      await write((init) =>
        // Only what changes: the generated type calls a field with a default required, the API doesn't
        api.PATCH("/api/settings", { body: body as Schemas["ChangeSettings"], ...init }),
      );
      await readAgain(queryClient, settingsQuery.queryKey);
    });
  const often = OFTEN.find(({ id }) => id === settings.upkeep);
  return (
    <Section title="Keeping things in order">
      {refused && <Warning>{refused}</Warning>}
      <Lines>
        <Line
          wrap
          main="Skills and scripts"
          note={`${often?.when ?? ""}I merge what is double, update and test. Activity says what changed`}
          end={
            <Segmented
              label="Skills and scripts"
              segments={OFTEN}
              value={settings.upkeep}
              onChange={(id) => {
                if (id !== settings.upkeep) change({ upkeep: id as Upkeep });
              }}
            />
          }
        />
        <Line
          wrap
          main="Learn from our work"
          note="When you correct me, or when something took several tries"
          end={
            <Segmented
              label="Learn from our work"
              segments={ON_OFF}
              value={settings.looks_back ? "on" : "off"}
              onChange={(id) => {
                if ((id === "on") !== settings.looks_back) change({ looks_back: id === "on" });
              }}
            />
          }
        />
      </Lines>
      <p className="small muted">
        <Link className="link" to="/activity">
          See what changed
        </Link>
      </p>
    </Section>
  );
}
