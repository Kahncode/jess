// How a goal is measured, in a form (features §3): how its number is known, what it is, and where it goes. On the goal's
// page, and when adding one.

import type { ComponentProps, ReactNode } from "react";

import { type How, type MeasureDraft } from "./measure-draft";
import { ASKED, LOOKS, looksText } from "./words";

const WAYS: { id: How; label: string }[] = [
  { id: "asked", label: "Ask me" },
  { id: "derived", label: "Count the tasks I finish" },
  { id: "page", label: "Read it from a page" },
  { id: "work", label: "Count the work done on its tasks" },
];

function Labelled({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="p-field">
      <span className="label">{label}</span>
      {children}
    </label>
  );
}

interface TextProps extends Omit<ComponentProps<"input">, "onChange"> {
  label: string;
  onText: (text: string) => void;
}

export function TextField({ label, onText, ...input }: TextProps) {
  return (
    <Labelled label={label}>
      <span className="field">
        <input
          {...input}
          onChange={(event) => {
            onText(event.target.value);
          }}
        />
      </span>
    </Labelled>
  );
}

interface PickProps {
  label: string;
  value: string;
  options: readonly { id: string; label: string }[];
  onPick: (id: string) => void;
}

function Pick({ label, value, options, onPick }: PickProps) {
  return (
    <Labelled label={label}>
      <select
        value={value}
        onChange={(event) => {
          onPick(event.target.value);
        }}
      >
        {options.map(({ id, label: words }) => (
          <option key={id} value={id}>
            {words}
          </option>
        ))}
      </select>
    </Labelled>
  );
}

/** How often a script looks: the usual ones, and the one it has. */
function looks(every: number) {
  const usual = LOOKS.some(({ id }) => id === every);
  const all = [...LOOKS, ...(usual ? [] : [{ id: every, label: looksText(every) }])];
  return all.map(({ id, label }) => ({ id: String(id), label }));
}

interface FieldsProps {
  draft: MeasureDraft;
  onDraft: (draft: MeasureDraft) => void;
}

/** What the number is, and its way from a start to a target. */
function NumberFields({ draft, onDraft }: FieldsProps) {
  const set = (name: "name" | "unit" | "start" | "target") => (text: string) => {
    onDraft({ ...draft, [name]: text });
  };
  const number = { type: "number", step: "any", inputMode: "decimal" } as const;
  return (
    <>
      <TextField
        label="What counts"
        placeholder="Longest run"
        value={draft.name}
        required
        maxLength={200}
        onText={set("name")}
      />
      <div className="p-fields p-measure">
        <TextField
          label="From"
          placeholder={draft.how === "derived" ? "0" : "Where it is now"}
          {...number}
          value={draft.start}
          onText={set("start")}
        />
        <TextField label="To" {...number} required value={draft.target} onText={set("target")} />
        <TextField
          label="In"
          placeholder="km"
          maxLength={40}
          value={draft.unit}
          onText={set("unit")}
        />
      </div>
    </>
  );
}

export function MeasureFields({ draft, onDraft }: FieldsProps) {
  const ways = draft.tool
    ? [...WAYS, { id: "tool" as const, label: "Read it from your connected app" }]
    : WAYS;
  const reads = draft.how === "page" || draft.how === "tool";
  return (
    <>
      <Pick
        label="How I know"
        value={draft.how}
        options={ways}
        onPick={(how) => {
          onDraft({ ...draft, how: how as How });
        }}
      />
      {draft.how === "page" && (
        <TextField
          label="Page"
          type="url"
          placeholder="https://"
          required
          maxLength={2000}
          value={draft.page}
          onText={(page) => {
            onDraft({ ...draft, page });
          }}
        />
      )}
      {draft.how === "asked" && (
        <Pick
          label="How often"
          value={draft.asked}
          options={ASKED}
          onPick={(asked) => {
            onDraft({ ...draft, asked: asked as MeasureDraft["asked"] });
          }}
        />
      )}
      {reads && (
        <Pick
          label="How often"
          value={String(draft.every)}
          options={looks(draft.every)}
          onPick={(every) => {
            onDraft({ ...draft, every: Number(every) });
          }}
        />
      )}
      {draft.how !== "work" && <NumberFields draft={draft} onDraft={onDraft} />}
    </>
  );
}
