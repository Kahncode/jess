// Who a task is with (plan-item-1-with.js, features §3, D140): its people with their hours, adding and removing one, and
// whether it is planned when they can be reached. All of it is saved at once, with one Undo.

import { useQuery } from "@tanstack/react-query";
import { type RefObject, type SubmitEvent, useRef, useState } from "react";

import { Button } from "@/components/button";
import { Icon } from "@/components/icon";
import { Warning } from "@/components/surfaces";
import { Switch } from "@/components/switch";
import { peopleQuery, type Person, useYourZone } from "@/routes/people/data";
import { reachText } from "@/routes/people/words";
import { usePeopleWrites, useSending } from "@/routes/people/writes";
import { useFocusInside } from "@/shell/focus";
import { useFormat } from "@/shell/format";
import type { Detail } from "../data";
import type { More } from "./more";

const SHOWN = 6;

const fullName = ({ name, company }: Person) => (company ? `${name}, ${company.name}` : name);
/** Tells two people of the same name apart. */
const known = ({ addresses }: Person) => addresses.find((each) => !each.claimed_by)?.address;

interface AddingProps {
  /** Those it isn't with yet. */
  others: Person[];
  everyone: Person[];
  field: RefObject<HTMLInputElement | null>;
  onAdd: (id: string) => void;
}

/** Someone you know, by a part of their name, or someone new. Enter takes the first. */
function Adding({ others, everyone, field, onAdd }: AddingProps) {
  const writes = usePeopleWrites();
  const { busy, refused, send } = useSending();
  const [typed, setTyped] = useState("");
  const name = typed.trim();
  const words = name.toLowerCase();
  const found = name
    ? others.filter((each) => fullName(each).toLowerCase().includes(words)).slice(0, SHOWN)
    : [];
  const isNew = name !== "" && !everyone.some((each) => each.name.toLowerCase() === words);
  const add = (id: string) => {
    onAdd(id);
    setTyped("");
    field.current?.focus();
  };
  const addNew = () => {
    void send(async () => {
      add((await writes.add(name)).value.id);
    });
  };
  return (
    <div className="grid gap-1">
      <div className="field">
        <Icon name="search" />
        <input
          ref={field}
          aria-label="Add a person"
          placeholder="Add a person"
          maxLength={100}
          autoComplete="off"
          value={typed}
          onChange={(event) => {
            setTyped(event.target.value);
          }}
          onKeyDown={(event) => {
            if (event.key !== "Enter") return;
            // It adds, and never saves the form
            event.preventDefault();
            const [first] = found;
            if (first) add(first.id);
            else if (isNew && !busy) addNew();
          }}
        />
      </div>
      <div role="group" aria-label="People found">
        {found.map((each) => (
          <div key={each.id} className="p-line">
            <span className="grow">
              {fullName(each)}
              <br />
              <span className="small muted">{known(each)}</span>
            </span>
            <Button
              action="add"
              small
              aria-label={`Add ${[fullName(each), known(each)].filter(Boolean).join(", ")}`}
              onClick={() => {
                add(each.id);
              }}
            >
              Add
            </Button>
          </div>
        ))}
        {isNew && (
          <div className="p-line">
            <span className="grow">
              {name}
              <br />
              <span className="small muted">Someone new</span>
            </span>
            <Button
              action="add"
              small
              disabled={busy}
              aria-label={`Add ${name}, someone new`}
              onClick={addNew}
            >
              Add
            </Button>
          </div>
        )}
      </div>
      {refused && <Warning>{refused}</Warning>}
    </div>
  );
}

interface FormProps {
  item: Detail;
  more: More;
  everyone: Person[];
  yours: string;
}

function PeopleForm({ item, more, everyone, yours }: FormProps) {
  const format = useFormat();
  const form = useFocusInside();
  const field = useRef<HTMLInputElement>(null);
  const [ids, setIds] = useState(() => item.people.map(({ id }) => id));
  const [reach, setReach] = useState(item.reach_people);
  // Whoever was removed meanwhile is left out
  const chosen = ids.flatMap((id) => everyone.find((each) => each.id === id) ?? []);
  const close = () => {
    more.setPanel(null);
  };
  const save = (event: SubmitEvent) => {
    event.preventDefault();
    close();
    const body = { person_ids: chosen.map(({ id }) => id), reach_people: reach };
    const names = chosen.map(({ name }) => name);
    more.run((w) => w.people(item.id, body, names));
  };
  return (
    <form ref={form} className="card" aria-label="Who is it with?" onSubmit={save}>
      <h3>Who is it with?</h3>
      {chosen.length > 0 && (
        <div>
          {chosen.map((each) => (
            <div key={each.id} className="p-line">
              <span className="grow">
                {fullName(each)}
                <br />
                <span className="small muted">{reachText(format, each.hours, yours)}</span>
              </span>
              <Button
                action="delete"
                small
                aria-label={`Remove ${fullName(each)}`}
                onClick={() => {
                  setIds(ids.filter((id) => id !== each.id));
                  field.current?.focus();
                }}
              >
                Remove
              </Button>
            </div>
          ))}
        </div>
      )}
      <Adding
        others={everyone.filter(({ id }) => !ids.includes(id))}
        everyone={everyone}
        field={field}
        onAdd={(id) => {
          setIds((now) => [...now, id]);
        }}
      />
      <div className="flex items-center gap-2">
        <span className="grow">Plan it when they can be reached</span>
        <Switch label="Plan it when they can be reached" on={reach} onChange={setReach} />
      </div>
      <p className="small muted">
        Their hours are on their page in the Brain. Someone without hours can be reached any time.
      </p>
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

export function PeoplePanel({ item, more }: { item: Detail; more: More }) {
  const { data: everyone, error } = useQuery(peopleQuery);
  const yours = useYourZone();
  if (error && !everyone) return <Warning>I can&apos;t read who you know right now.</Warning>;
  if (!everyone || !yours) return null;
  return <PeopleForm item={item} more={more} everyone={everyone} yours={yours} />;
}
