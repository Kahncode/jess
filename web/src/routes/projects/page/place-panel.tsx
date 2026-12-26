// Choose a place (plan-item-1-where.js, features §3): what Google Maps finds, then yours, home and your contacts. What you
// type is always good enough: without a key, or when nothing is found, it is kept as it is.

import { useRouter } from "@tanstack/react-router";
import { type ReactNode, type SubmitEvent, useState } from "react";

import { Button } from "@/components/button";
import { Icon } from "@/components/icon";
import { MAPS_SETUP } from "@/routes/settings/connections-data";
import { useFormat } from "@/shell/format";
import type { Detail } from "../data";
import { PlaceName } from "../place-name";
import {
  type Choice,
  type Place,
  placeText,
  suggestedNote,
  suggestedText,
  usePlaces,
} from "../places";
import type { More } from "./more";

interface Option {
  key: string;
  name: string;
  /** A place from Google Maps you used: what it is called now is shown for `name`, your words. */
  googleId?: string | null;
  note: string;
  on?: boolean;
  choice: Choice;
}

const fromGoogle = (choice: Choice) => "source" in choice && choice.source === "google";

type Choose = (choice: Choice, name: string) => void;
type Places = ReturnType<typeof usePlaces>;

function Group({ label, options, choose }: { label: string; options: Option[]; choose: Choose }) {
  if (!options.length) return null;
  return (
    <div className="p-field" role="group" aria-label={label}>
      <span className="label">{label}</span>
      <div className="opts">
        {options.map(({ key, name, googleId = null, note, on = false, choice }) => (
          <button
            key={key}
            type="button"
            className="opt"
            aria-pressed={on}
            onClick={() => {
              choose(choice, fromGoogle(choice) ? `${name}, from Google Maps` : name);
            }}
          >
            <i />
            <span>
              <PlaceName googleId={googleId} words={name} />
              {note && (
                <>
                  <br />
                  <span className="small muted">{note}</span>
                </>
              )}
            </span>
          </button>
        ))}
      </div>
    </div>
  );
}

function useFound({ found, typed }: Places, lookup: string): Option[] {
  const format = useFormat();
  return found.map((each) => ({
    key: each.ref,
    name: suggestedText(each),
    note: suggestedNote(format, each),
    choice: { source: "google", ref: each.ref, typed, lookup },
  }));
}

function usedOption(place: Place, now: Place | null): Option {
  const contact = place.source === "contact";
  return {
    key: place.id,
    name: contact ? (place.name ?? place.address) : placeText(place),
    googleId: place.source === "google" ? place.id : null,
    note: contact ? "From your contacts" : "",
    on: place.id === now?.id,
    choice: { place_id: place.id },
  };
}

/** Home, the places you used, then your contacts: one with several addresses says which. */
function yourOptions({ yours, contacts }: Places, now: Place | null): Option[] {
  const home: Option[] = yours?.home
    ? [
        {
          key: "home",
          name: "Home",
          note: yours.home,
          on: now?.source === "home",
          choice: { source: "home" },
        },
      ]
    : [];
  const used = yours?.used ?? [];
  const isUsed = (name: string, address: string) =>
    used.some((place) => place.name === name && place.address === address);
  const several = (ref: string) => contacts.filter((each) => each.ref === ref).length > 1;
  const found = contacts
    .filter(({ name, address }) => !isUsed(name, address))
    .map(({ ref, name, address }) => ({
      key: `${ref} ${address}`,
      name,
      note: several(ref) ? `From your contacts. ${address}` : "From your contacts",
      choice: { source: "contact" as const, ref, name, address },
    }));
  return [...home, ...used.map((place) => usedOption(place, now)), ...found];
}

/** Whether places are looked up; when they aren't, why, and the way to change it. */
function Note({ places }: { places: Places }) {
  const router = useRouter();
  const setUp = (label: string) => (
    <button
      type="button"
      className="link"
      onClick={() => void router.navigate({ href: MAPS_SETUP })}
    >
      {label}
    </button>
  );
  const words: Record<NonNullable<Places["maps"]>, ReactNode> = {
    worked: "Places from Google Maps.",
    no_key: (
      <>
        I keep the address as you type it. To look places up, I need a Google Maps key.{" "}
        {setUp("Set it up")}
      </>
    ),
    key_refused: (
      <>
        I keep the address as you type it. Google refuses my Maps key, so I can&apos;t look places
        up. {setUp("Check the key")}
      </>
    ),
    no_answer: "I keep the address as you type it. Google Maps doesn't answer right now.",
  };
  if (!places.maps) return null;
  return (
    <p className="small muted" role="status">
      {words[places.maps]}
      {places.contactsUnread && " I couldn't read all your contacts."}
    </p>
  );
}

function SearchField({ typed, onType }: { typed: string; onType: (typed: string) => void }) {
  return (
    <div className="field">
      <Icon name="search" />
      <input
        aria-label="Place or address"
        value={typed}
        required
        maxLength={200}
        autoFocus
        autoComplete="off"
        onChange={(event) => {
          onType(event.target.value);
        }}
      />
    </div>
  );
}

interface AnswersProps {
  asTyped: boolean;
  onRemove: (() => void) | null;
  onClose: () => void;
}

function Answers({ asTyped, onRemove, onClose }: AnswersProps) {
  return (
    <div className="flex flex-wrap gap-2">
      {asTyped && (
        <Button type="submit" action="confirm">
          Use this address
        </Button>
      )}
      {onRemove && (
        <Button action="delete" onClick={onRemove}>
          Remove it
        </Button>
      )}
      <Button action="close" onClick={onClose}>
        Leave it
      </Button>
    </div>
  );
}

export function PlacePanel({ item, more }: { item: Detail; more: More }) {
  const [typed, setTyped] = useState("");
  const [lookup] = useState(() => crypto.randomUUID());
  const places = usePlaces(typed, lookup);
  const found = useFound(places, lookup);
  const close = () => {
    more.setPanel(null);
  };
  const choose: Choose = (choice, name) => {
    close();
    more.run((w) => w.place(item.id, choice, name));
  };
  const keep = (event: SubmitEvent) => {
    event.preventDefault();
    const address = typed.trim();
    if (address) choose({ source: "typed", address }, address);
  };
  const nothing = places.settled && typed.trim() !== "" && !found.length;
  const asTyped = places.maps !== undefined && (places.maps !== "worked" || nothing);
  const remove = () => {
    choose({ place_id: null }, "");
  };
  return (
    <form className="card" aria-label="Where is it?" onSubmit={keep}>
      <h3>Where is it?</h3>
      <SearchField typed={typed} onType={setTyped} />
      <Group label="Found" options={found} choose={choose} />
      <Group label="Yours" options={yourOptions(places, item.place)} choose={choose} />
      <Note places={places} />
      <Answers asTyped={asTyped} onRemove={item.place && remove} onClose={close} />
    </form>
  );
}
