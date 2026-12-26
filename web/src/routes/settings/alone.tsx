// Settings, What I can do alone (setup-alone.js): the connections, each with how much it does without asking, beside the
// actions of the one open (alone-pane.tsx).

import { useQuery } from "@tanstack/react-query";
import { useNavigate, useSearch } from "@tanstack/react-router";

import { Icon } from "@/components/icon";
import { Warning } from "@/components/surfaces";
import {
  ALONE,
  type ConnectionActions,
  countOf,
  titleOf,
  trustQuery,
  useAllow,
  useOpened,
} from "@/routes/settings/alone-data";
import { AlonePane } from "@/routes/settings/alone-pane";
import { spacesQuery } from "@/shell/queries";
import type { SettingsSearch } from "@/shell/settings-routes";

function Row({ of, on, onOpen }: { of: ConnectionActions; on: boolean; onOpen: () => void }) {
  return (
    <button
      type="button"
      className="list-row"
      aria-current={on ? "true" : undefined}
      onClick={onOpen}
    >
      <span>
        {titleOf(of)}
        <br />
        <span className="small muted">{countOf(of)}</span>
      </span>
    </button>
  );
}

export function AlonePage() {
  const { data } = useQuery(trustQuery);
  const { data: spaces } = useQuery(spacesQuery);
  const { open }: SettingsSearch = useSearch({ strict: false });
  const navigate = useNavigate();
  const allow = useAllow();
  const connections = (data ?? []).filter(({ actions }) => actions.length);
  const chosen = useOpened(connections, open);
  if (!data || !spaces) return null;
  const shown = chosen ?? connections[0];
  const show = (connection?: string) => {
    void navigate({
      to: "/settings/$page",
      params: { page: ALONE },
      search: connection ? { open: connection } : {},
    });
  };
  return (
    <div className="panes" data-open={chosen ? "entry" : "list"}>
      <div className="pane-list">
        <p className="small muted none">
          What only affects you and can be undone, I do when you ask for it in a chat. Everything
          else asks first, unless you allow it here or tick &quot;Don&apos;t ask again&quot; on a
          card.
        </p>
        <div>
          {connections.map((of) => (
            <Row
              key={of.connection}
              of={of}
              on={of === shown}
              onOpen={() => {
                show(of.connection);
              }}
            />
          ))}
        </div>
      </div>
      <div className="pane">
        <button
          type="button"
          className="link back"
          onClick={() => {
            show();
          }}
        >
          <Icon name="left" />
          All connections
        </button>
        {allow.refused && <Warning>{allow.refused}</Warning>}
        {shown && (
          <AlonePane
            key={shown.connection}
            of={shown}
            spaces={spaces}
            allow={allow}
            rule={chosen && open !== chosen.connection ? open : undefined}
          />
        )}
      </div>
    </div>
  );
}
