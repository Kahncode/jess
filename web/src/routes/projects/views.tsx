// The views that need no planned time (plan-projects.js), each with how many it finds, and the keys of the list. On a
// phone they are a menu under Views.

import { useQuery } from "@tanstack/react-query";
import { useMemo } from "react";

import { Icon } from "@/components/icon";
import { resolveKeys } from "@/shell/keys";
import { settingsQuery } from "@/shell/queries";
import { useAssistant } from "@/lib/theme";
import { MenuButton } from "./menu";
import { type ViewId, views } from "./search";

interface ViewsProps {
  view: ViewId;
  counts: Record<ViewId, number> | null;
  onView: (view: ViewId) => void;
}

function Keys() {
  const { data: settings } = useQuery(settingsQuery);
  const keys = useMemo(() => resolveKeys(settings?.shortcuts ?? {}), [settings?.shortcuts]);
  const kbd = (action: string) => keys[action] && <kbd>{keys[action]}</kbd>;
  return (
    <p className="p-keys small muted">
      {kbd("next")}
      {kbd("previous")}move
      <br />
      {kbd("done")}done
      <br />
      {kbd("open")}open page
    </p>
  );
}

export function Views({ view, counts, onView }: ViewsProps) {
  const entries = views(useAssistant().name);
  return (
    <nav className="p-views p-scroller" aria-label="Views">
      <div>
        <span className="label">Views</span>
        {entries.map((entry) => (
          <button
            key={entry.id}
            type="button"
            className="p-view"
            aria-pressed={entry.id === view}
            onClick={() => {
              onView(entry.id);
            }}
          >
            <span className="grow">{entry.label}</span>
            <span className="small muted num">{counts?.[entry.id]}</span>
          </button>
        ))}
      </div>
      <Keys />
    </nav>
  );
}

export function PhoneViews({ view, onView }: Omit<ViewsProps, "counts">) {
  const entries = views(useAssistant().name);
  return (
    <MenuButton
      label="Views"
      content={
        <>
          {entries.find((entry) => entry.id === view)?.label ?? "Views"}
          <Icon name="down" />
        </>
      }
      entries={entries.map((entry) => ({
        key: entry.id,
        label: entry.label,
        checked: entry.id === view,
        onChoose: () => {
          onView(entry.id);
        },
      }))}
    />
  );
}
