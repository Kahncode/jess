// The windows editor (jess-1-windows.js), in Settings, Schedule rules and in the onboarding: the week with your windows
// on it, or one day at a time on a phone, the one open under it, and adding one. Every change saves at once, with Undo.

import { type ReactNode, useState } from "react";

import { Button, LinkButton } from "@/components/button";
import { Segmented } from "@/components/segmented";
import { Warning } from "@/components/surfaces";
import { type WindowBlock, type WindowLook, WindowsWeek } from "@/components/windows-week";
import { DAY_MINUTES, type Range, roomFor, shownHours } from "@/lib/hours";
import { usePhone } from "@/lib/phone";
import { useFormat } from "@/shell/format";
import { AddWindow } from "./adding";
import { type NewWindow, useWindows, type Window, type Windows } from "./data";
import { useDays } from "./typed";
import { OpenedWindow } from "./opened";
import { rangesOn, spotId, spotOf, withoutSpot, withSpot } from "./week";
import { useRangeText } from "./words";

// By their place in your list: Work, Deep work and Personal to start with, then the same again
const LOOKS: readonly WindowLook[] = ["plain", "accent", "dashed"];
const WHOLE_DAY: Range = { from: 0, to: DAY_MINUTES };
const ALL_DAYS = [0, 1, 2, 3, 4, 5, 6];

function blocksOn(windows: readonly Window[], day: number, shown: Range): WindowBlock[] {
  return windows.flatMap((window, at) =>
    rangesOn(window, day).map((range, nth, all) => ({
      ...range,
      id: spotId({ window: window.id, day, nth }),
      name: window.name,
      look: LOOKS[at % LOOKS.length] ?? "plain",
      room: roomFor(
        range,
        all.filter((each) => each !== range),
        shown,
      ),
    })),
  );
}

function useShown(windows: readonly Window[]) {
  const [whole, setWhole] = useState(false);
  const all = windows.flatMap((window) => ALL_DAYS.flatMap((day) => rangesOn(window, day)));
  const shown = whole ? WHOLE_DAY : shownHours(all);
  const isWhole = shown.from === 0 && shown.to === DAY_MINUTES;
  return { shown, whole, canWiden: whole || !isWhole, setWhole };
}

/** What a drag or a key changes, by the range's id. */
function changesOf({ windows = [], change, remove }: Windows, close: () => void) {
  const find = (id: string) => {
    const spot = spotOf(id);
    return { spot, window: windows.find((each) => each.id === spot.window) };
  };
  return {
    onChange: (id: string, range: Range) => {
      const { spot, window } = find(id);
      if (window) change(withSpot(window, spot, range));
    },
    onRemove: (id: string) => {
      const { spot, window } = find(id);
      if (!window) return;
      close();
      // Its last time: nothing of it would be left on the week
      if (window.hours.weekly.length === 1) remove(window.id);
      else change(withoutSpot(window, spot));
    },
  };
}

/** Which day a phone shows, which window is open under the week, and whether one is being added. */
function useOpened(held: Windows, windows: readonly Window[], firstDay: number) {
  // The week's first until you choose one: your formats may load after this
  const [chosen, setDay] = useState<number | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const spot = open === null ? undefined : spotOf(open);
  const window = windows.find((each) => each.id === spot?.window);
  const range = window && spot && rangesOn(window, spot.day)[spot.nth];
  const close = () => {
    setOpen(null);
  };
  return {
    day: chosen ?? firstDay,
    adding,
    opened: open !== null && window && spot && range ? { id: open, window, spot, range } : null,
    close,
    showDay: (next: number) => {
      setDay(next);
      close();
    },
    toggle: (id: string) => {
      setAdding(false);
      setOpen(id === open ? null : id);
    },
    setAdding: (on: boolean) => {
      close();
      setAdding(on);
    },
    add: async (added: NewWindow) => {
      const made = await held.add(added);
      if (!made) return;
      setAdding(false);
      const first = made.hours.weekly[0]?.day ?? 0;
      setDay(first);
      setOpen(spotId({ window: made.id, day: first, nth: 0 }));
    },
  };
}

type Opened = ReturnType<typeof useOpened>;

/** Under the week: the window open, then adding one. */
function Under({ held, view, children }: { held: Windows; view: Opened; children: ReactNode }) {
  const { opened, adding, close, setAdding } = view;
  return (
    <>
      {held.refused && <Warning>{held.refused}</Warning>}
      {opened && (
        <OpenedWindow
          key={opened.id}
          window={opened.window}
          spot={opened.spot}
          range={opened.range}
          onChange={held.change}
          onRemove={held.remove}
          onClose={close}
        />
      )}
      {adding ? (
        <AddWindow
          onAdd={(added) => void view.add(added)}
          onClose={() => {
            setAdding(false);
          }}
        />
      ) : (
        <div className="flex flex-wrap items-center gap-4">
          <Button
            action="add"
            small
            onClick={() => {
              setAdding(true);
            }}
          >
            Add a window
          </Button>
          {children}
        </div>
      )}
    </>
  );
}

function Week({ held, windows }: { held: Windows; windows: Window[] }) {
  const format = useFormat();
  const times = useRangeText();
  const phone = usePhone();
  const days = useDays();
  const view = useOpened(held, windows, days[0]?.day ?? 0);
  const { shown, whole, canWiden, setWhole } = useShown(windows);
  const drawn = days
    .filter((each) => !phone || each.day === view.day)
    .map((each) => ({ ...each, blocks: blocksOn(windows, each.day, shown) }));
  return (
    <>
      {phone && (
        <Segmented
          label="Day"
          segments={days.map((each) => ({ id: String(each.day), label: each.name }))}
          value={String(view.day)}
          onChange={(id) => {
            view.showDay(Number(id));
          }}
        />
      )}
      <WindowsWeek
        days={drawn}
        shown={shown}
        hour={(hour) => format.hour(hour)}
        times={times}
        open={view.opened?.id}
        onOpen={view.toggle}
        {...changesOf(held, view.close)}
      />
      <Under held={held} view={view}>
        {canWiden && (
          <LinkButton
            onClick={() => {
              setWhole(!whole);
            }}
          >
            {whole ? "Show fewer hours" : "Show the whole day"}
          </LinkButton>
        )}
      </Under>
    </>
  );
}

export function WindowsEditor() {
  const held = useWindows();
  if (!held.windows) return null;
  return (
    <div className="windows-edit">
      <Week held={held} windows={held.windows} />
    </div>
  );
}
