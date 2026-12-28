// Picking a model: a line with the one in use and its price, and under it, once Change is pressed, the provider's list,
// each with its price. The list is long, so a name typed narrows it.

import { useQuery } from "@tanstack/react-query";
import { type ReactNode, useState } from "react";

import { Button } from "@/components/button";
import { Option } from "@/components/decision";
import { Field } from "@/components/field";
import { Line, Warning } from "@/components/surfaces";
import { refusalText } from "@/routes/settings/data";
import { useFormat } from "@/shell/format";
import { embeddingsQuery, modelsQuery, speechQuery, voicesQuery } from "./data";
import { briefWords, hourWords, priceWords, readWords, voiceName } from "./words";

const SHOWN = 20;

interface Offered {
  model: string;
  name: string;
  /** Its price, in words: a voice has none. */
  price?: string;
  /** Whether it can call Jess's functions. */
  tools: boolean;
  /** Of one that reads aloud: its voices. */
  voices?: string[];
}

/** What a model gives: text, a recording's words, what a text means, or a voice. The provider lists each apart. */
type Kind = "text" | "speech" | "embeddings" | "voice";

/** The provider's list of a kind; undefined until it is here. */
function useOffered(kind: Kind): Offered[] | undefined {
  const format = useFormat();
  const { data: models } = useQuery({ ...modelsQuery, enabled: kind === "text" });
  const { data: speaking } = useQuery({ ...speechQuery, enabled: kind === "speech" });
  const { data: finding } = useQuery({ ...embeddingsQuery, enabled: kind === "embeddings" });
  const { data: reading } = useQuery({ ...voicesQuery, enabled: kind === "voice" });
  switch (kind) {
    case "text":
      return models?.map((each) => ({ ...each, price: priceWords(format, each) }));
    case "speech":
      return speaking?.map((each) => ({ ...each, price: hourWords(format, each), tools: false }));
    case "embeddings":
      return finding?.map((each) => ({ ...each, price: readWords(format, each), tools: false }));
    case "voice":
      return reading?.map((each) => ({ ...each, price: briefWords(format, each), tools: false }));
  }
}

/** Those whose name or maker holds every word typed. */
function matching(models: readonly Offered[], typed: string): Offered[] {
  const words = typed.toLowerCase().split(/\s+/).filter(Boolean);
  return models.filter((model) => {
    const text = `${model.name} ${model.model}`.toLowerCase();
    return words.every((word) => text.includes(word));
  });
}

interface PickerProps {
  /** What it is for: "Main model". */
  title: string;
  /** What is picked: a model, or a voice. */
  noun?: string;
  models: readonly Offered[];
  chosen: string | null;
  onPick: (model: string) => void;
  /** Beside Leave it: another way out, such as the model it follows. */
  end?: ReactNode;
  onClose: () => void;
}

function Picker({ title, noun = "model", models, chosen, onPick, end, onClose }: PickerProps) {
  const [typed, setTyped] = useState("");
  const found = matching(models, typed);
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
        {found.slice(0, SHOWN).map((model) => (
          <Option
            key={model.model}
            choice={{ id: model.model, label: model.name, line: model.price }}
            pressed={model.model === chosen}
            onPress={() => {
              onPick(model.model);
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

export interface ModelLineProps {
  title: string;
  /** What it does, before its price. */
  does?: string | undefined;
  /** For one that can be left out: what the line says until one is picked. */
  without?: string;
  /** The one in use; null while none is picked. */
  model: string | null;
  /** Only models that can call Jess's functions. */
  tools?: boolean;
  /** The kind of model it needs: one that writes text, unless said. */
  kind?: Kind;
  /** At its end, before the button: what it cost. */
  cost?: ReactNode;
  onPick: (model: string) => Promise<void>;
  /** Back to the model it follows, with that button's words. */
  reset?: { label: string; onReset: () => Promise<void> } | undefined;
  /** For a model with voices: the one in use, picked after its model. */
  voice?: { picked: string | null; onPick: (model: string, voice: string) => Promise<void> };
  /** Before the button: Listen, to try it. */
  listen?: ReactNode;
}

/** What the line says: the model's name and its price, or what is missing. Its id alone until the list is here. */
function noteOf(
  models: readonly Offered[] | undefined,
  model: string | null,
  does: string | undefined,
  voice: string | null | undefined,
): string {
  const used = models?.find((each) => each.model === model);
  const said = used
    ? `${used.name}${voice ? `, ${voiceName(voice)}` : ""} · ${used.price ?? ""}`
    : !model
      ? "Not picked yet"
      : models
        ? `OpenRouter no longer offers ${model}: pick another`
        : model;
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
  const note = !model && without ? without : noteOf(offered, model, does, voice?.picked);
  const voices = models.find((each) => each.model === model)?.voices ?? [];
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
        setRefused(refusalText(error, { not_found: "OpenRouter no longer offers it." }));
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
          models={voices.map((each) => ({ model: each, name: voiceName(each), tools: false }))}
          chosen={voice.picked}
          onPick={(picked) => {
            send(voice.onPick(model, picked));
          }}
          onClose={close}
        />
      )}
      {open === "model" && (
        <Picker
          title={title}
          models={tools ? models.filter((each) => each.tools) : models}
          chosen={model}
          onPick={(picked) => {
            const several = models.find((each) => each.model === picked)?.voices?.length ?? 0;
            send(onPick(picked), several > 1 ? "voice" : null);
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
