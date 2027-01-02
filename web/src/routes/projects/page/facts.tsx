// An item's facts (plan-item-2-page.js): only those it has, and Edit to change them. The form holds what you type: a
// change made elsewhere meanwhile shows once you save or cancel.

import { useQuery } from "@tanstack/react-query";
import { type ReactNode, type SubmitEvent, useState } from "react";

import type { Schemas } from "@/api/client";
import { Button } from "@/components/button";
import { Warning } from "@/components/surfaces";
import { useAssistant } from "@/lib/theme";
import { rulesQuery } from "@/routes/rules/data";
import { ruleFact } from "@/routes/rules/words";
import { windowsQuery } from "@/routes/windows/data";
import { useFormat } from "@/shell/format";
import { spacesQuery } from "@/shell/queries";
import type { Detail } from "../data";
import { PlaceName } from "../place-name";
import { placeText } from "../places";
import { lastDone, onDay, repeatsFact } from "../repeats";
import { OPEN, owners } from "../statuses";
import { canHappenQuery } from "../when/data";
import { canHappenFact, listed, unknownText } from "../when/words";
import { MeasurePart } from "../goals/facts";
import { useMeasureFacts } from "../goals/use-facts";
import { dueDay, ownerWord, takesWords } from "../words";
import { type Changes, useItemWrites } from "../writes";
import { hasHours, type More } from "./more";

type Priority = Schemas["Priority"];
const PRIORITIES: { id: Priority; label: string }[] = [
  { id: "urgent", label: "Urgent" },
  { id: "high", label: "High" },
  { id: "medium", label: "Medium" },
  { id: "low", label: "Low" },
];

const MISSED = { still_needed: "Still needed", skip: "Skipped" } as const;

/** When an open task or project can happen, or why it can't. */
function useCanHappen(item: Detail): [string, string][] {
  const format = useFormat();
  const { data, error } = useQuery({
    ...canHappenQuery(item.id, format.dayKey(new Date())),
    enabled: hasHours(item) && OPEN.includes(item.status),
  });
  if (data) return [["Can happen", canHappenFact(format, data, item.preset === "project")]];
  return error ? [["Can happen", unknownText(error)]] : [];
}

/** Its own rules but its hours, which Settings, Schedule rules lists and changes too. */
function useRuleFacts(item: Detail): [string, string][] {
  const format = useFormat();
  const { data: rules = [] } = useQuery(rulesQuery);
  const { data: windows = [] } = useQuery(windowsQuery);
  return rules
    .filter((rule) => rule.applies_to.item_id === item.id && rule.parameters.kind !== "hours")
    .map((rule) => ruleFact(format, rule.parameters, windows));
}

function Where({ place }: { place: NonNullable<Detail["place"]> }) {
  return (
    <PlaceName googleId={place.source === "google" ? place.id : null} words={placeText(place)} />
  );
}

function useFacts(item: Detail): [string, ReactNode][] {
  const { name } = useAssistant();
  const format = useFormat();
  const { data: spaces = [] } = useQuery(spacesQuery);
  const canHappen = useCanHappen(item);
  const rules = useRuleFacts(item);
  const measure = useMeasureFacts(item);
  const series = item.repeat.series;
  const last = series?.kind === "after_done" ? lastDone(format, item.repeat.occurrences) : null;
  const facts: [string, ReactNode][] = [
    ["Repeats", series ? repeatsFact(format, series) : null],
    ["If missed", series?.if_missed ? MISSED[series.if_missed] : null],
    ["Last done", last ? onDay(format, last) : null],
    ["With", listed(item.people.map((person) => person.name)) || null],
    ["Project", item.parent?.title ?? null],
    ["Space", spaces.find((s) => s.id === item.space_id)?.name ?? null],
    ...measure,
    // With a measure, the target says it
    measure.length > 1
      ? ["By", null]
      : [item.preset === "goal" ? "By" : "Due", item.due ? dueDay(format, item.due) : null],
    ["Takes", takesWords(item)],
    ...canHappen,
    ...rules,
    ["Where", item.place ? <Where place={item.place} /> : null],
    ["Priority", PRIORITIES.find((p) => p.id === item.priority)?.label ?? null],
    ["Who", ownerWord(item.owner, name)],
    ["Chase on", item.wait ? dueDay(format, item.wait.chase_on) : null],
    [
      item.labels.length > 1 ? "Labels" : "Label",
      item.labels.map((l) => l.name).join(", ") || null,
    ],
  ];
  return facts.filter(([, value]) => value !== null);
}

interface Values {
  title: string;
  due: string;
  takes: string;
  priority: string;
  owner: string;
}

/** What changed in the form, as the API takes it: a field emptied is cleared. */
function changes(item: Detail, values: Values): Changes {
  const found: Changes = {};
  const title = values.title.trim();
  if (title && title !== item.title) found.title = title;
  if (values.due !== (item.due ?? "")) found.due = values.due || null;
  const takes = values.takes ? Number(values.takes) : null;
  if (takes !== item.estimate_min) found.estimate_min = takes;
  if (values.priority !== (item.priority ?? ""))
    found.priority = (values.priority || null) as Priority | null;
  if (values.owner !== item.owner) found.owner = values.owner as Detail["owner"];
  return found;
}

function Input({
  label,
  onValue,
  ...input
}: { label: string; onValue: (value: string) => void } & React.ComponentProps<"input">) {
  return (
    <label className="p-field">
      <span className="label">{label}</span>
      <span className="field">
        <input
          {...input}
          onChange={(event) => {
            onValue(event.target.value);
          }}
        />
      </span>
    </label>
  );
}

interface SelectProps {
  label: string;
  value: string;
  options: { id: string; label: string }[];
  onValue: (value: string) => void;
}

function Select({ label, value, options, onValue }: SelectProps) {
  return (
    <label className="p-field">
      <span className="label">{label}</span>
      <select
        value={value}
        onChange={(event) => {
          onValue(event.target.value);
        }}
      >
        {options.map((o) => (
          <option key={o.id} value={o.id}>
            {o.label}
          </option>
        ))}
      </select>
    </label>
  );
}

/** The form's values, from the item as it was when Edit was pressed, and saving what changed. */
function useFactsForm(item: Detail, onDone: () => void) {
  const writes = useItemWrites();
  const [values, setValues] = useState<Values>({
    title: item.title,
    due: item.due ?? "",
    takes: item.estimate_min ? String(item.estimate_min) : "",
    priority: item.priority ?? "",
    owner: item.owner,
  });
  const [failed, setFailed] = useState(false);
  const set = (name: keyof Values) => (value: string) => {
    setValues({ ...values, [name]: value });
  };
  const save = (event: SubmitEvent) => {
    event.preventDefault();
    const found = changes(item, values);
    if (!Object.keys(found).length) {
      onDone();
      return;
    }
    writes.change(item.id, found).then(onDone, () => {
      setFailed(true);
    });
  };
  return { values, set, save, failed };
}

function FactsForm({ item, onDone }: { item: Detail; onDone: () => void }) {
  const { name } = useAssistant();
  const { values, set, save, failed } = useFactsForm(item, onDone);
  return (
    <form className="grid gap-3" aria-label="Facts" onSubmit={save}>
      <Input label="Name" value={values.title} required maxLength={500} onValue={set("title")} />
      <Input
        label={item.preset === "goal" ? "By" : "Due"}
        type="date"
        value={values.due}
        onValue={set("due")}
      />
      <Input
        label="Takes, in minutes"
        type="number"
        min={1}
        max={100000}
        value={values.takes}
        onValue={set("takes")}
      />
      <Select
        label="Priority"
        value={values.priority}
        options={[{ id: "", label: "Not set" }, ...PRIORITIES]}
        onValue={set("priority")}
      />
      <Select label="Who" value={values.owner} options={[...owners(name)]} onValue={set("owner")} />
      {failed && <Warning>I couldn&apos;t save these. Try again.</Warning>}
      <div className="flex flex-wrap gap-2">
        <Button type="submit" action="confirm">
          Save
        </Button>
        <Button action="close" onClick={onDone}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

export function Facts({ item, more }: { item: Detail; more: More }) {
  const facts = useFacts(item);
  const [editing, setEditing] = useState(false);
  const editable = item.status !== "dropped";
  return (
    <section className="p-section" aria-label="Facts">
      <div className="flex items-center gap-2">
        <h2 className="grow">Facts</h2>
        {editable && !editing && (
          <Button
            action="edit"
            small
            onClick={() => {
              setEditing(true);
            }}
          >
            Edit
          </Button>
        )}
      </div>
      {editing ? (
        <FactsForm
          item={item}
          onDone={() => {
            setEditing(false);
          }}
        />
      ) : (
        <dl className="p-facts">
          {facts.map(([name, value]) => (
            <div key={typeof value === "string" ? `${name} ${value}` : name}>
              <dt>{name}</dt>
              <dd>{value}</dd>
            </div>
          ))}
        </dl>
      )}
      {!editing && <MeasurePart item={item} more={more} />}
    </section>
  );
}
