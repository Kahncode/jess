// Projects as a list or on a timeline (plan-base.js): the same view, filters and item open in both.

import { useNavigate } from "@tanstack/react-router";

import { Segmented } from "@/components/segmented";
import { parseSearch, type ProjectsSearch } from "./search";

export function ViewSwitch({
  view,
  search,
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
        const to = id === "timeline" ? "/projects/timeline" : "/projects";
        void navigate({ to, search: parseSearch({ ...search }) });
      }}
    />
  );
}
