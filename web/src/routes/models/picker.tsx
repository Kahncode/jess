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
import { type Model, modelsQuery } from "./data";
import { priceWords } from "./words";

const SHOWN = 20;

/** Those whose name or maker holds every word typed. */
function matching(models: readonly Model[], typed: string): Model[] {
  const words = typed.toLowerCase().split(/\s+/).filter(Boolean);
  return models.filter((model) => {
    const text = `${model.name} ${model.model}`.toLowerCase();
    return words.every((word) => text.includes(word));
  });
}

interface PickerProps {
  /** What it is for: "Main model". */
  title: string;
  models: readonly Model[];
  chosen: string | null;
  onPick: (model: string) => void;
  /** Beside Leave it: another way out, such as the model it follows. */
  end?: ReactNode;
  onClose: () => void;
}

function Picker({ title, models, chosen, onPick, end, onClose }: PickerProps) {
  const format = useFormat();
  const [typed, setTyped] = useState("");
  const found = matching(models, typed);
  const more = found.length - SHOWN;
  return (
    <div className="picker" role="group" aria-label={title}>
      <Field
        label={`Find a model for: ${title}`}
        hideLabel
        type="search"
        placeholder="Find a model"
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
            choice={{ id: model.model, label: model.name, line: priceWords(format, model) }}
            pressed={model.model === chosen}
            onPress={() => {
              onPick(model.model);
            }}
          />
        ))}
      </div>
      {!found.length && <p className="small muted">No model has that name.</p>}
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
  does?: string;
  /** The one in use; null while none is picked. */
  model: string | null;
  /** Only models that can call Jess's functions. */
  tools: boolean;
  /** At its end, before the button: what it cost. */
  cost?: ReactNode;
  onPick: (model: string) => Promise<void>;
  /** Back to the model it follows, with that button's words. */
  reset?: { label: string; onReset: () => Promise<void> } | undefined;
}

/** What the line says: the model's name and its price, or what is missing. Its id alone until the list is here. */
function useNote(model: string | null, does: string | undefined): string {
  const format = useFormat();
  const { data: models } = useQuery(modelsQuery);
  const used = models?.find((each) => each.model === model);
  const said = used
    ? `${used.name} · ${priceWords(format, used)}`
    : !model
      ? "Not picked yet"
      : models
        ? `OpenRouter no longer offers ${model}: pick another`
        : model;
  return does ? `${does}. ${said}` : said;
}

export function ModelLine({ title, does, model, tools, cost, onPick, reset }: ModelLineProps) {
  const { data: models = [] } = useQuery(modelsQuery);
  const [open, setOpen] = useState(false);
  const [refused, setRefused] = useState("");
  const note = useNote(model, does);
  const send = (write: Promise<void>) => {
    setRefused("");
    write
      .then(() => {
        setOpen(false);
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
            <Button
              small
              action={model ? "edit" : "add"}
              aria-expanded={open}
              aria-label={`${model ? "Change" : "Pick"}: ${title}`}
              onClick={() => {
                setOpen(!open);
              }}
            >
              {model ? "Change" : "Pick"}
            </Button>
          </>
        }
      />
      {refused && <Warning>{refused}</Warning>}
      {open && (
        <Picker
          title={title}
          models={tools ? models.filter((each) => each.tools) : models}
          chosen={model}
          onPick={(picked) => {
            send(onPick(picked));
          }}
          end={
            reset && (
              <Button
                action="undo"
                onClick={() => {
                  send(reset.onReset());
                }}
              >
                {reset.label}
              </Button>
            )
          }
          onClose={() => {
            setOpen(false);
          }}
        />
      )}
    </div>
  );
}
