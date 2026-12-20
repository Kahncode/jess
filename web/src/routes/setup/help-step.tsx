// Onboarding, What to help with (setup-onboarding-1.js): your spaces, and the parts of your life to make room for as
// labels. Going through it again shows what there is, chosen; Continue sends the whole choice, and Jess adds what is
// new and removes what you left out, nothing twice (`PUT /api/onboarding/help`).

import { useQuery } from "@tanstack/react-query";
import { type SubmitEvent, useState } from "react";

import { api } from "@/api/client";
import { Card, Warning } from "@/components/surfaces";
import { labelsQuery, refusalText } from "@/routes/settings/data";
import { Say, StepEnd } from "@/routes/setup/frame";
import { useStep } from "@/routes/setup/step";
import { spacesQuery } from "@/shell/queries";
import { useWrite } from "@/shell/undo-context";

const SPACES = ["Work", "Personal"];
const LABELS = ["Home", "Health", "Family", "Friends", "Money", "Learning"];
// Chosen the first time, before you have any space
const FIRST_LABELS = ["Home", "Health"];

const REFUSED = {
  space_not_empty:
    "A space you left out still holds something, so it stays. Move what is in it from Settings, Spaces first.",
};

/** The names, each once whatever its case, in their order. */
function unique(names: string[]): string[] {
  const seen = new Map<string, string>();
  for (const name of names) if (!seen.has(name.toLowerCase())) seen.set(name.toLowerCase(), name);
  return [...seen.values()];
}

function Picks({
  label,
  names,
  chosen,
  onChange,
}: {
  label: string;
  names: string[];
  chosen: string[];
  onChange: (chosen: string[]) => void;
}) {
  const on = (name: string) => chosen.some((c) => c.toLowerCase() === name.toLowerCase());
  return (
    <div className="sec">
      <span className="label">{label}</span>
      <div className="flex flex-wrap gap-2" role="group" aria-label={label}>
        {names.map((name) => (
          <button
            key={name}
            type="button"
            className="pick"
            aria-pressed={on(name)}
            onClick={() => {
              onChange(
                on(name)
                  ? chosen.filter((c) => c.toLowerCase() !== name.toLowerCase())
                  : [...chosen, name],
              );
            }}
          >
            {name}
          </button>
        ))}
      </div>
    </div>
  );
}

function HelpForm({ spaces, labels }: { spaces: string[]; labels: string[] }) {
  const { next } = useStep();
  const write = useWrite();
  const first = spaces.length === 0;
  const [chosenSpaces, setSpaces] = useState(first ? SPACES : spaces);
  const [chosenLabels, setLabels] = useState(first ? unique([...labels, ...FIRST_LABELS]) : labels);
  const [refused, setRefused] = useState("");
  const [busy, setBusy] = useState(false);

  const submit = (event: SubmitEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (busy) return;
    if (!chosenSpaces.length) {
      setRefused("Choose at least one space.");
      return;
    }
    setBusy(true);
    setRefused("");
    const body = { spaces: chosenSpaces, labels: chosenLabels };
    write((init) => api.PUT("/api/onboarding/help", { body, ...init }))
      .then(next)
      .catch((error: unknown) => {
        setRefused(refusalText(error, REFUSED));
      })
      .finally(() => {
        setBusy(false);
      });
  };

  return (
    <form className="contents" onSubmit={submit}>
      <Say title="What should I help with?">
        Work and personal life share one plan, and keep their own accounts and rules.
      </Say>
      {refused && <Warning>{refused}</Warning>}
      <Card>
        <Picks
          label="Spaces"
          names={unique([...SPACES, ...spaces])}
          chosen={chosenSpaces}
          onChange={setSpaces}
        />
        <Picks
          label="Parts of your life to make room for"
          names={unique([...LABELS, ...labels])}
          chosen={chosenLabels}
          onChange={setLabels}
        />
      </Card>
      <StepEnd go="Continue" busy={busy} />
    </form>
  );
}

export function HelpStep() {
  const { data: spaces } = useQuery(spacesQuery);
  const { data: labels } = useQuery(labelsQuery);
  if (!spaces || !labels) return null;
  return (
    <HelpForm
      spaces={spaces.map((space) => space.name)}
      labels={labels.filter((label) => label.state === "in_use").map((label) => label.name)}
    />
  );
}
