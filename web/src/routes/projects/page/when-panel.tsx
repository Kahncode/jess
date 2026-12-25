// When it can happen (plan-item-1-when.js, features §7). A project's hours, which its tasks follow, or a task's: its own
// where they differ, and the other side's opening hours. All of it is saved at once, with one Undo.

import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { type ReactNode, type SubmitEvent, useEffect, useRef, useState } from "react";

import { Button, LinkButton } from "@/components/button";
import { Icon } from "@/components/icon";
import { Segmented } from "@/components/segmented";
import { Warning } from "@/components/surfaces";
import { deviceTimeZone } from "@/lib/format";
import { type Rule, rulesQuery } from "@/routes/rules/data";
import { Length, WindowPicks } from "@/routes/rules/fields";
import { STRENGTHS } from "@/routes/rules/words";
import { DayPicks } from "@/routes/windows/fields";
import { pressed } from "@/routes/windows/typed";
import { useFormat } from "@/shell/format";
import { settingsQuery } from "@/shell/queries";
import type { Detail } from "../data";
import { usePaused } from "../places";
import { type CanHappen, canHappenQuery, useTried } from "../when/data";
import { type Draft, draftOf, hoursOfDraft } from "../when/draft";
import { OpeningFields } from "../when/opening-fields";
import { canHappenText, saidBy, unknownText, unmetText } from "../when/words";
import { length } from "../words";
import type { More } from "./more";

const EVERY_DAY = [0, 1, 2, 3, 4, 5, 6];

interface PartProps {
  item: Detail;
  found: CanHappen;
  draft: Draft;
  set: (changes: Partial<Draft>) => void;
}

/** Where a part comes from, or, once it is the item's own, the way back to what it would inherit. */
function From(props: {
  item: Detail;
  own: boolean;
  from: string;
  back: string;
  onBack: () => void;
}) {
  const { item, own, from, back, onBack } = props;
  const only = `for this ${item.preset} only`;
  return (
    <span className="small muted">
      {own ? (
        <>
          Set {only}. <LinkButton onClick={onBack}>{back}</LinkButton>
        </>
      ) : (
        `${from} Change it ${only}.`
      )}
    </span>
  );
}

function Windows({ item, found, draft, set }: PartProps) {
  const above = found.above.windows;
  const by = saidBy(above.said_by);
  return (
    <div className="grid gap-1">
      <WindowPicks
        chosen={draft.windows ?? above.windows.map(({ id }) => id)}
        onChange={(windows) => {
          set({ windows });
        }}
      />
      <From
        item={item}
        own={draft.windows !== null}
        from={by ? `From ${by}.` : "Any of your hours."}
        back={by ? `Use the hours of ${by}` : "Use any of your hours"}
        onBack={() => {
          set({ windows: null });
        }}
      />
    </div>
  );
}

function Days({ item, found, draft, set }: PartProps) {
  const above = found.above.days;
  const by = saidBy(above?.said_by);
  const chosen = draft.days ?? above?.days ?? EVERY_DAY;
  return (
    <div className="grid gap-1">
      <DayPicks
        label="On"
        chosen={chosen}
        onToggle={(day) => {
          set({ days: pressed(chosen, day) });
        }}
      />
      <From
        item={item}
        own={draft.days !== null}
        from={by ? `From ${by}.` : "Any day."}
        back={by ? `Use the days of ${by}` : "Use any day"}
        onBack={() => {
          set({ days: null });
        }}
      />
    </div>
  );
}

function WeekLimit({ draft, set }: Pick<PartProps, "draft" | "set">) {
  const [editing, setEditing] = useState(false);
  const minutes = Number(draft.hours) * 60 + Number(draft.minutes);
  return (
    <div className="p-field" role="group" aria-label="At most">
      <span className="label">At most</span>
      <div>
        <button
          type="button"
          className="btn sm num p-value"
          aria-expanded={editing}
          onClick={() => {
            setEditing(!editing);
          }}
        >
          {minutes ? `${length(minutes)} a week` : "No limit"}
          <Icon name="down" />
        </button>
      </div>
      {editing && <Length draft={draft} set={set} most={168} />}
    </div>
  );
}

function ProjectParts(props: PartProps) {
  const { draft, set } = props;
  return (
    <>
      <Windows {...props} />
      <Days {...props} />
      <WeekLimit draft={draft} set={set} />
      <div className="p-field">
        <span className="label">How strict</span>
        <div>
          <Segmented
            label="How strict"
            segments={STRENGTHS}
            value={draft.strength}
            onChange={(id) => {
              set({ strength: STRENGTHS.find((each) => each.id === id)?.id ?? draft.strength });
            }}
          />
        </div>
        {draft.strength === null && (
          <span className="small muted">
            Its hours and its weekly limit differ, and each stays as it is. Choose one for both.
          </span>
        )}
      </div>
      <p className="small muted">
        Its tasks follow this. This and all your other rules are in{" "}
        <Link className="link" to="/settings/$page" params={{ page: "schedule-rules" }}>
          Schedule rules
        </Link>
        .
      </p>
    </>
  );
}

/** "So it can happen: weekdays, 09:00 to 16:00", for what the form says now. A project says only when it can't. */
function Result({ item, found, draft }: Omit<PartProps, "set">) {
  const format = useFormat();
  const hours = hoursOfDraft(draft, found);
  const asked = usePaused(typeof hours === "string" ? "" : JSON.stringify(hours));
  const { data, error } = useTried(item.id, format.dayKey(new Date()), asked || null);
  const project = item.preset === "project";
  let said: ReactNode = null;
  if (typeof hours !== "string" && error) said = `${unknownText(error)}.`;
  else if (typeof hours !== "string" && data) {
    const unmet = unmetText(format, data);
    if (unmet)
      said = (
        <>
          <b>So it can&apos;t happen:</b> {unmet}.
        </>
      );
    else if (!project)
      said = (
        <>
          <b>So it can happen:</b> {canHappenText(format, data, false)}.
        </>
      );
  }
  return <p role="status">{said}</p>;
}

/** The focus goes into the form when it opens, and back to where it was, the More button, when it closes. */
function useFocusInside() {
  const form = useRef<HTMLFormElement>(null);
  useEffect(() => {
    const before = document.activeElement;
    form.current?.querySelector("button")?.focus();
    return () => {
      if (before instanceof HTMLElement) before.focus();
    };
  }, []);
  return form;
}

interface FormProps {
  item: Detail;
  more: More;
  found: CanHappen;
  rules: Rule[];
  zone: string;
}

function WhenForm({ item, more, found, rules, zone }: FormProps) {
  const form = useFocusInside();
  const [draft, setDraft] = useState(() => draftOf(found, rules, zone));
  const [wrong, setWrong] = useState("");
  const set = (changes: Partial<Draft>) => {
    setDraft((now) => ({ ...now, ...changes }));
  };
  const close = () => {
    more.setPanel(null);
  };
  const save = (event: SubmitEvent) => {
    event.preventDefault();
    const hours = hoursOfDraft(draft, found);
    setWrong(typeof hours === "string" ? hours : "");
    if (typeof hours === "string") return;
    close();
    more.run((w) => w.hours(item.id, hours));
  };
  const parts = { item, found, draft, set };
  const project = item.preset === "project";
  const title = project ? `When can ${item.title} happen?` : "When can it happen?";
  return (
    // Its own words say what is wrong, on every device
    <form ref={form} className="card" aria-label={title} onSubmit={save} noValidate>
      <h3>{title}</h3>
      {project ? (
        <ProjectParts {...parts} />
      ) : (
        <>
          <Windows {...parts} />
          {draft.days && <Days {...parts} />}
          <OpeningFields item={item} found={found} draft={draft} set={set} yours={zone} />
        </>
      )}
      <Result item={item} found={found} draft={draft} />
      {wrong && <Warning>{wrong}</Warning>}
      <div className="flex flex-wrap gap-2">
        <Button type="submit" action="confirm">
          Save
        </Button>
        <Button action="close" onClick={close}>
          Leave it
        </Button>
      </div>
    </form>
  );
}

export function WhenPanel({ item, more }: { item: Detail; more: More }) {
  const format = useFormat();
  const { data: found, error } = useQuery(canHappenQuery(item.id, format.dayKey(new Date())));
  const { data: rules } = useQuery(rulesQuery);
  const { data: settings } = useQuery(settingsQuery);
  if (error && !found) return <Warning>{unknownText(error)}.</Warning>;
  if (!found || !rules || !settings) return null;
  return (
    <WhenForm
      item={item}
      more={more}
      found={found}
      rules={rules.filter((rule) => rule.applies_to.item_id === item.id)}
      zone={settings.home_time_zone ?? settings.time_zone ?? deviceTimeZone()}
    />
  );
}
