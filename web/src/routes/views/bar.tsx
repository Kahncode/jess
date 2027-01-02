// Over the list, the week and the timeline (plan-projects.js): the view's filters, keeping them as a view, and what is done with the
// view open: renamed, moved, deleted. On a phone the filters are behind a button that says what is set.

import { type ReactNode, useState } from "react";

import { Button } from "@/components/button";
import { Field } from "@/components/field";
import { Icon } from "@/components/icon";
import { Warning } from "@/components/surfaces";
import { useAssistant } from "@/lib/theme";
import type { Item } from "@/routes/projects/data";
import { type Entry, MenuButton } from "@/routes/projects/menu";
import { useViewWrites, whyNot } from "./data";
import { isSame, isSet, type KeptView, presets } from "./filter";
import { Filters } from "./filters";
import { goneOf, setWords, useKinds } from "./kinds";
import type { View } from "./use-view";

/** A view's name, to keep it or to change it. */
function Naming({
  name: given,
  action,
  onName,
  onClose,
}: {
  name: string;
  action: string;
  onName: (name: string) => Promise<unknown>;
  onClose: () => void;
}) {
  const [name, setName] = useState(given);
  const [refused, setRefused] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const save = async () => {
    if (!name.trim() || busy) return;
    setBusy(true);
    try {
      await onName(name.trim());
      onClose();
    } catch (error) {
      setRefused(whyNot(error));
      setBusy(false);
    }
  };
  return (
    <form
      className="card"
      aria-label={action}
      onSubmit={(event) => {
        event.preventDefault();
        void save();
      }}
    >
      <Field
        label="Name of the view"
        value={name}
        maxLength={60}
        autoFocus
        onChange={(event) => {
          setName(event.target.value);
        }}
      />
      {refused && <Warning>{refused}</Warning>}
      <div className="row">
        <Button type="submit" variant="primary" action="confirm" disabled={!name.trim() || busy}>
          {action}
        </Button>
        <Button action="close" onClick={onClose}>
          Close
        </Button>
      </div>
    </form>
  );
}

/** What is done with the kept view open. */
function Manage({
  view,
  kept,
  onRename,
  onFailed,
}: {
  view: View;
  kept: KeptView;
  onRename: () => void;
  onFailed: (error: unknown) => void;
}) {
  const writes = useViewWrites();
  const at = view.views.indexOf(kept);
  const move = (to: number) => () => {
    writes.move(kept.id, to).catch(onFailed);
  };
  const entries: Entry[] = [
    { key: "rename", label: "Rename", icon: "edit", onChoose: onRename },
    ...(at > 0 ? [{ key: "up", label: "Move up", onChoose: move(at - 1) }] : []),
    ...(at < view.views.length - 1
      ? [{ key: "down", label: "Move down", onChoose: move(at + 1) }]
      : []),
    "line",
    {
      key: "delete",
      label: "Delete the view",
      icon: "trash",
      onChoose: () => {
        writes.remove(kept.id).then(view.leave, onFailed);
      },
    },
  ];
  return (
    <MenuButton
      label="This view"
      ariaLabel={`Change the view ${kept.name}`}
      className="btn sm p-square"
      content={<Icon name="more" />}
      entries={entries}
    />
  );
}

/** Keeping what is shown: in the view it was changed from, or as a new one. */
function Keep({
  view,
  onKeep,
  onFailed,
}: {
  view: View;
  onKeep: () => void;
  onFailed: (error: unknown) => void;
}) {
  const writes = useViewWrites();
  const { name } = useAssistant();
  const { kept, changed, filter } = view;
  const ships = presets(name).some((preset) => isSame(preset.filter, filter));
  if (kept ? !changed : !isSet(filter) || ships) return null;
  return (
    <>
      {kept && (
        <Button
          small
          onClick={() => {
            writes.change(kept.id, filter).then(view.settle, onFailed);
          }}
        >
          Save in {kept.name}
        </Button>
      )}
      <Button small onClick={onKeep}>
        Keep as a view
      </Button>
    </>
  );
}

function listed(names: readonly string[]): string {
  const last = names.at(-1) ?? "";
  return names.length > 1 ? `${names.slice(0, -1).join(", ")} and ${last}` : last;
}

/** What it filters by is gone, or the view itself. */
function Gone({ view, names }: { view: View; names: readonly string[] }) {
  if (view.gone)
    return <Warning>This view was deleted. Here is everything, or pick another view.</Warning>;
  if (!names.length) return null;
  const are = names.length > 1 ? "are" : "is";
  return (
    <Warning>
      The {listed(names)} this view looks for {are} gone. Take the filter off, or pick another.
    </Warning>
  );
}

export interface ViewBarProps {
  view: View;
  /** What a view kept from here opens as. Left out: none is kept or changed here. */
  kind?: KeptView["kind"];
  /** Null until they are read. */
  items: readonly Item[] | undefined;
  /** On a phone, before the Filter button. */
  children?: ReactNode;
}

export function ViewBar({ view, kind, items, children }: ViewBarProps) {
  const [shown, setShown] = useState(false);
  const [naming, setNaming] = useState<"keep" | "rename" | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  const writes = useViewWrites();
  const { filter, kept } = view;
  const kinds = useKinds(filter, items);
  const set = setWords(filter, kinds);
  const close = () => {
    setNaming(null);
  };
  const onFailed = (error: unknown) => {
    setFailed(whyNot(error));
  };
  return (
    <>
      <div className="p-phone">
        {children}
        <button
          type="button"
          className={set.length ? "btn sm p-on" : "btn sm"}
          aria-expanded={shown}
          onClick={() => {
            setShown(!shown);
          }}
        >
          <Icon name="filter" />
          {set.length > 1 ? `${String(set.length)} filters` : (set[0] ?? "Filter")}
        </button>
      </div>
      <div className="p-filters" role="group" aria-label="Filters" data-shown={shown}>
        <Filters filter={filter} kinds={kinds} onFilter={view.set} />
        {kind && (
          <Keep
            view={view}
            onKeep={() => {
              setNaming("keep");
            }}
            onFailed={onFailed}
          />
        )}
        {kind && kept && (
          <Manage
            view={view}
            kept={kept}
            onRename={() => {
              setNaming("rename");
            }}
            onFailed={onFailed}
          />
        )}
      </div>
      {kind && naming === "keep" && (
        <Naming
          name={view.called ?? ""}
          action="Keep the view"
          onName={async (name) => {
            view.openKept(await writes.keep({ name, kind, filter, asked: view.asked ?? null }));
          }}
          onClose={close}
        />
      )}
      {naming === "rename" && kept && (
        <Naming
          name={kept.name}
          action="Rename"
          onName={(name) => writes.rename(kept.id, name)}
          onClose={close}
        />
      )}
      {failed && <Warning>{failed}</Warning>}
      <Gone view={view} names={goneOf(filter, kinds)} />
    </>
  );
}
