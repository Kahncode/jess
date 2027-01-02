// The views beside the list (plan-projects.js): those of the app, then those you keep, each with how many tasks it
// finds, and the keys of the list. On a phone they are a menu under Views.

import { useQuery } from "@tanstack/react-query";
import { type ReactNode, useMemo } from "react";

import { Icon } from "@/components/icon";
import { resolveKeys } from "@/shell/keys";
import { settingsQuery } from "@/shell/queries";
import { useAssistant } from "@/lib/theme";
import { isSame, presets } from "@/routes/views/filter";
import type { View } from "@/routes/views/use-view";
import { type Entry as MenuEntry, MenuButton } from "./menu";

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

/** The one of the app's own that the address shows, in whatever space. */
function usePresets({ kept, filter }: View) {
  const all = presets(useAssistant().name);
  const at = { ...filter, space: undefined };
  return all.map((preset) => ({ ...preset, on: !kept && isSame(preset.filter, at) }));
}

function Entry({
  label,
  on,
  count,
  onOpen,
}: {
  label: string;
  on: boolean;
  count: ReactNode;
  onOpen: () => void;
}) {
  return (
    <button type="button" className="p-view" aria-pressed={on} onClick={onOpen}>
      <span className="min-w-0 grow wrap-anywhere">{label}</span>
      <span className="small muted num">{count}</span>
    </button>
  );
}

/** `counts`: by view. Null while there is nothing to count. */
export function Views({ view, counts }: { view: View; counts: Map<string, number> | null }) {
  return (
    <nav className="p-views p-scroller" aria-label="Views">
      <div>
        <span className="label">Views</span>
        {usePresets(view).map(({ id, label, filter, on }) => (
          <Entry
            key={id}
            label={label}
            on={on}
            count={counts?.get(id)}
            onOpen={() => {
              view.openPreset(filter);
            }}
          />
        ))}
      </div>
      {view.views.length > 0 && (
        <div>
          <span className="label">Yours</span>
          {view.views.map((kept) => (
            <Entry
              key={kept.id}
              label={kept.name}
              on={kept === view.kept}
              count={kept.kind === "week" ? "Week" : counts?.get(kept.id)}
              onOpen={() => {
                view.openKept(kept);
              }}
            />
          ))}
        </div>
      )}
      <Keys />
    </nav>
  );
}

export function PhoneViews({ view }: { view: View }) {
  const ships = usePresets(view);
  const entries: MenuEntry[] = ships.map(({ id, label, filter, on }) => ({
    key: id,
    label,
    checked: on,
    onChoose: () => {
      view.openPreset(filter);
    },
  }));
  if (view.views.length) entries.push("line");
  for (const kept of view.views)
    entries.push({
      key: kept.id,
      label: kept.kind === "week" ? `${kept.name}, week` : kept.name,
      checked: kept === view.kept,
      onChoose: () => {
        view.openKept(kept);
      },
    });
  return (
    <MenuButton
      label="Views"
      content={
        <>
          {view.kept?.name ?? ships.find(({ on }) => on)?.label ?? "Views"}
          <Icon name="down" />
        </>
      }
      entries={entries}
    />
  );
}
