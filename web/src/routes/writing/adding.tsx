// Add a place or an audience to How you write: its name, where it holds, for whom, and how you write there.

import { useQuery } from "@tanstack/react-query";
import { type ReactNode, useId, useState } from "react";

import { Button } from "@/components/button";
import { Field } from "@/components/field";
import { Warning } from "@/components/surfaces";
import { connectionsQuery } from "@/routes/connect/data";
import { refusalText } from "@/routes/settings/data";
import { accountWords, type Channel, CHANNELS, type NewPart, overText, type Typed } from "./data";
import { REFUSED } from "./use-drafts";

const isChannel = (where: string): where is Channel => where in CHANNELS;

function partOf({ name, where, audience, text }: Typed): NewPart {
  // An account's emails: what leaves from it
  const place = isChannel(where)
    ? { channel: where, connection_id: null }
    : { channel: where ? ("email" as const) : null, connection_id: where || null };
  return {
    name: name.trim(),
    audience: audience.trim(),
    text,
    ...place,
    people: [],
    companies: [],
  };
}

function Where({ value, onPick }: { value: string; onPick: (where: string) => void }) {
  const id = useId();
  const { data: accounts = [] } = useQuery(connectionsQuery);
  const option = (key: string, words: ReactNode) => (
    <option key={key} value={key}>
      {words}
    </option>
  );
  return (
    <div className="grid gap-1">
      <label className="label" htmlFor={id}>
        Where
      </label>
      <select
        id={id}
        className="field"
        value={value}
        onChange={(event) => {
          onPick(event.target.value);
        }}
      >
        {option("", "Anywhere")}
        {Object.entries(CHANNELS).map(([channel, words]) => option(channel, words))}
        {accounts.map((each) => option(each.id, `Email, ${accountWords(each, accounts)}`))}
      </select>
    </div>
  );
}

/** What is typed is the page's, which asks before it is lost. */
export function AddPart({
  typed,
  cap,
  onType,
  onAdd,
  onClose,
}: {
  typed: Typed;
  cap: number;
  onType: (typed: Typed) => void;
  /** Throws the API's refusal. */
  onAdd: (part: NewPart) => Promise<void>;
  onClose: () => void;
}) {
  const id = useId();
  const [refused, setRefused] = useState("");
  const over = overText(typed.text, cap);
  const add = async () => {
    setRefused("");
    try {
      await onAdd(partOf(typed));
    } catch (error) {
      setRefused(refusalText(error, REFUSED));
    }
  };
  return (
    <form
      className="card"
      aria-label="Add a place or an audience"
      onSubmit={(event) => {
        event.preventDefault();
        if (typed.name.trim() && !over) void add();
      }}
    >
      <Field
        label="Its name"
        hint='Such as "Work email, clients"'
        value={typed.name}
        maxLength={60}
        required
        autoFocus
        onChange={(event) => {
          onType({ ...typed, name: event.target.value });
        }}
      />
      <Where
        value={typed.where}
        onPick={(where) => {
          onType({ ...typed, where });
        }}
      />
      <Field
        label="For whom"
        hint="In your words, such as people outside your company. Leave it empty for everyone"
        value={typed.audience}
        maxLength={200}
        onChange={(event) => {
          onType({ ...typed, audience: event.target.value });
        }}
      />
      <div className="grid gap-1">
        <label className="label" htmlFor={id}>
          How you write there
        </label>
        <textarea
          id={id}
          className="write"
          rows={4}
          value={typed.text}
          onChange={(event) => {
            onType({ ...typed, text: event.target.value });
          }}
        />
      </div>
      {over && <Warning>Too long to save. {over}</Warning>}
      {refused && <Warning>{refused}</Warning>}
      <div className="flex flex-wrap gap-2">
        <Button type="submit" action="add" disabled={!typed.name.trim() || over !== ""}>
          Add it
        </Button>
        <Button action="close" onClick={onClose}>
          Leave it
        </Button>
      </div>
    </form>
  );
}
