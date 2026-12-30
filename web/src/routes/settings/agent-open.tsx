// Settings, Connections: another agent of yours, open beside the list (connections.tsx).

import { NewAgentPane } from "@/routes/settings/agent-new";
import { AgentPane } from "@/routes/settings/agent-pane";
import type { AgentKey } from "@/routes/settings/agents-data";
import type { SettingsSearch } from "@/shell/settings-routes";

/** Another agent of yours, or the form that lets one in. */
export function OpenAgent({
  agent,
  onShow,
}: {
  agent: AgentKey | undefined;
  onShow: (next?: SettingsSearch) => void;
}) {
  if (agent)
    return (
      <AgentPane
        key={agent.id}
        id={agent.id}
        onRemoved={() => {
          onShow();
        }}
      />
    );
  return (
    <NewAgentPane
      onMade={(id) => {
        onShow({ open: id });
      }}
    />
  );
}
