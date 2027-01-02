// Picking a model: a line with the one in use and its price, and under it, once Change is pressed, the list of its kind,
// each with its price. The list is long, so a name typed narrows it.

import { type ReactNode, useState } from "react";

import { Button } from "@/components/button";
import { Option } from "@/components/decision";
import { Field } from "@/components/field";
import { Line, Warning } from "@/components/surfaces";
import { refusalText } from "@/routes/settings/data";
import { idOf, type Picked } from "./data";
import { type Choice, type Kind, type Offered, useOffered } from "./offered";
import { voiceName } from "./words";

const SHOWN = 20;

/** Those whose name or maker holds every word typed. */
function matching<T extends Choice>(choices: readonly T[], typed: string): T[] {
  const words = typed.toLowerCase().split(/\s+/).filter(Boolean);
  return choices.filter(({ name, called }) => {
    const text = `${name} ${called}`.toLowerCase();
    return words.every((word) => text.includes(word));
  });
}

interface PickerProps<T extends Choice> {
  /** What it is for: "Main model". */
  title: string;
  /** What is picked: a model, or a voice. */
  noun?: string;
  choices: readonly T[];
  /** The id of the one in use. */
  chosen: string | null;
  onPick: (choice: T) => void;
  /** Beside Leave it: another way out, such as the model it follows. */
  end?: ReactNode;
  onClose: () => void;
}

function Picker<T extends Choice>({
  title,
  noun = "model",
  choices,
  chosen,
  onPick,
  end,
  onClose,
}: PickerProps<T>) {
  const [typed, setTyped] = useState("");
  const found = matching(choices, typed);
  const more = found.length - SHOWN;
  return (
    <div className="picker" role="group" aria-label={title}>
      <Field
        label={`Find a ${noun} for: ${title}`}
        hideLabel
        type="search"
        placeholder={`Find a ${noun}`}
        autoFocus
        value={typed}
        onChange={(event) => {
          setTyped(event.target.value);
        }}
        onKeyDown={(event) => {
          // Not the form around it
          if (event.key === "Enter") event.preventDefault();
          if (event.key === "Escape") onClose();
        }}
      />
      <div className="opts">
        {found.slice(0, SHOWN).map((choice) => (
          <Option
            key={choice.id}
            choice={{ id: choice.id, label: choice.name, line: choice.price }}
            pressed={choice.id === chosen}
            onPress={() => {
              onPick(choice);
            }}
          />
        ))}
      </div>
      {!found.length && <p className="small muted">No {noun} has that name.</p>}
      {more > 0 && (
        <p className="small muted">
          And <span className="num">{more}</span> more: type a name to find one.
        </p>
      )}
      <div className="flex flex-wrap gap-2">
        {end}
        <Button action="close" onClick={onClose}>
          Leave it
        </Button>
      </div>
    </div>
  );
}

type InUse = Picked & { gone?: boolean };

export interface ModelLineProps {
  title: string;
  /** What it does, before its price. */
  does?: string | undefined;
  /** For one that can be left out: what the line says until one is picked. */
  without?: string;
  /** The one in use; null while none is picked. `gone`: its place no longer lists it. */
  model: InUse | null;
  /** Only models that can call Jess's functions. */
  tools?: boolean;
  /** The kind of model it needs: one that writes text, unless said. */
  kind?: Kind;
  /** At its end, before the button: what it cost. */
  cost?: ReactNode;
  onPick: (model: Picked) => Promise<void>;
  /** Back to the model it follows, with that button's words. */
  reset?: { label: string; onReset: () => Promise<void> } | undefined;
  /** For a model with voices: the one in use, picked after its model. */
  voice?: { picked: string | null; onPick: (model: Picked, voice: string) => Promise<void> };
  /** Before the button: Listen, to try it. */
  listen?: ReactNode;
}

/** What the line says: the model's name and its price, or what is missing. Its id alone until the list is here. */
function noteOf(
  used: Offered | undefined,
  model: InUse | null,
  does: string | undefined,
  voice: string | null | undefined,
): string {
  const said = used
    ? `${used.name}${voice ? `, ${voiceName(voice)}` : ""} · ${used.price ?? ""}`
    : !model
      ? "Not picked yet"
      : model.gone
        ? `${model.model} is no longer offered: pick another`
        : model.model;
  return does ? `${does}. ${said}` : said;
}

export function ModelLine(props: ModelLineProps) {
  const {
    title,
    does,
    without,
    model,
    tools = false,
    kind = "text",
    cost,
    onPick,
    reset,
    voice,
    listen,
  } = props;
  const offered = useOffered(kind);
  const models = offered ?? [];
  // What is being picked: the model, then the voice of one that has several
  const [open, setOpen] = useState<"model" | "voice" | null>(null);
  const [refused, setRefused] = useState("");
  const used = model ? models.find(({ id }) => id === idOf(model)) : undefined;
  const note = !model && without ? without : noteOf(used, model, does, voice?.picked);
  const voices = used?.voices ?? [];
  const press = model ? "Change" : "Pick";
  const close = () => {
    setOpen(null);
  };
  const send = (write: Promise<void>, then: "voice" | null = null) => {
    setRefused("");
    write
      .then(() => {
        setOpen(then);
      })
      .catch((error: unknown) => {
        setRefused(refusalText(error, { not_found: "It is no longer offered." }));
      });
  };
  return (
    <div>
      <Line
        main={title}
        note={note}
        wrap={Boolean(cost)}
        end={
          <>
            {cost}
            {listen}
            <Button
              small
              action={model ? "edit" : "add"}
              aria-expanded={open !== null}
              aria-label={`${press}: ${title}`}
              onClick={() => {
                setOpen(open ? null : "model");
              }}
            >
              {!model && without ? "Pick one" : press}
            </Button>
          </>
        }
      />
      {refused && <Warning>{refused}</Warning>}
      {open === "voice" && model && voice && (
        <Picker
          title="Voice"
          noun="voice"
          choices={voices.map((each) => ({ id: each, name: voiceName(each), called: each }))}
          chosen={voice.picked}
          onPick={({ id }) => {
            send(voice.onPick(model, id));
          }}
          onClose={close}
        />
      )}
      {open === "model" && (
        <Picker
          title={title}
          choices={tools ? models.filter((each) => each.tools) : models}
          chosen={model && idOf(model)}
          onPick={(picked) => {
            send(onPick(picked.pick), (picked.voices?.length ?? 0) > 1 ? "voice" : null);
          }}
          end={
            <>
              {voice && voices.length > 1 && (
                <Button
                  action="edit"
                  onClick={() => {
                    setOpen("voice");
                  }}
                >
                  Change the voice
                </Button>
              )}
              {reset && (
                <Button
                  action="undo"
                  onClick={() => {
                    send(reset.onReset());
                  }}
                >
                  {reset.label}
                </Button>
              )}
            </>
          }
          onClose={close}
        />
      )}
    </div>
  );
}
