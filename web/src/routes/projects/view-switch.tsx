// Projects as a list or on a timeline (plan-base.js): the same space, project and item open in both.

import { useNavigate } from "@tanstack/react-router";

import { Segmented } from "@/components/segmented";
import type { ProjectsSearch } from "./search";

export function ViewSwitch({
  view,
  search: { space, project, open },
}: {
  view: "list" | "timeline";
  search: ProjectsSearch;
}) {
  const navigate = useNavigate();
  return (
    <Segmented
      label="Show as"
      segments={[
        { id: "list", label: "List" },
        { id: "timeline", label: "Timeline" },
      ]}
      value={view}
      onChange={(id) => {
        const search = {
          ...(space && { space }),
          ...(project && { project }),
          ...(open && { open }),
        };
        void navigate({ to: id === "timeline" ? "/projects/timeline" : "/projects", search });
      }}
    />
  );
}
