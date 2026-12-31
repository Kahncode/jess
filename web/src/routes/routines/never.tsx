// "Things you never get to", on the weekly review's page (features §11, D158): in which spaces, and how many a week.

import { useQuery } from "@tanstack/react-query";
import { type SubmitEvent, useState } from "react";

import { Card, Line, Lines, Warning } from "@/components/surfaces";
import { Switch } from "@/components/switch";
import { refusalText, useChangeSettings } from "@/routes/settings/data";
import { settingsQuery } from "@/shell/queries";
import { slowBurnQuery } from "./data";
import type { RoutineWrites } from "./writes";

const MOST = 7;
const A_WEEK = "How many a week";

/** Saved on Enter, or on leaving the field. */
function HowMany({ held, onRefused }: { held: number; onRefused: (why: string) => void }) {
  const change = useChangeSettings();
  const [typed, setTyped] = useState<string | null>(null);
  const save = async () => {
    const text = (typed ?? "").trim();
    if (typed === null || text === String(held)) {
      setTyped(null);
      onRefused("");
      return;
    }
    const many = Number(text);
    if (!/^\d$/.test(text) || many < 1 || many > MOST) {
      onRefused(`Type a number from 1 to ${String(MOST)}.`);
      return;
    }
    try {
      await change({ slow_burn_a_week: many });
      setTyped(null);
      onRefused("");
    } catch (error) {
      onRefused(refusalText(error, {}));
    }
  };
  return (
    <form
      noValidate
      onSubmit={(event: SubmitEvent) => {
        event.preventDefault();
        void save();
      }}
    >
      <span className="field short">
        <input
          className="num"
          inputMode="numeric"
          autoComplete="off"
          aria-label={A_WEEK}
          value={typed ?? String(held)}
          onChange={(event) => {
            setTyped(event.target.value);
          }}
          onBlur={() => void save()}
        />
      </span>
    </form>
  );
}

export function NeverGotTo({ writes }: { writes: RoutineWrites }) {
  const { data: spaces = [] } = useQuery(slowBurnQuery);
  const { data: settings } = useQuery(settingsQuery);
  const [refused, setRefused] = useState("");
  const turn = async (id: string, on: boolean) => {
    setRefused("");
    try {
      await writes.turnSlowBurn(id, on);
    } catch (error) {
      setRefused(refusalText(error, {}));
    }
  };
  return (
    <Card label="Things you never get to">
      <h3>Things you never get to</h3>
      <p className="muted">
        Not planned, chosen or worked on for 4 weeks. I bring up a few, and ask what is in the way
        when you pass three times.
      </p>
      <Lines>
        {spaces.map(({ id, name, on }) => (
          <Line
            key={id}
            main={`In ${name}`}
            // The space the onboarding offers under this name
            note={name === "Work" ? "Work has other people to remind you" : undefined}
            end={<Switch label={`In ${name}`} on={on} onChange={(next) => void turn(id, next)} />}
          />
        ))}
        {settings && (
          <Line
            main={A_WEEK}
            end={<HowMany held={settings.slow_burn_a_week} onRefused={setRefused} />}
          />
        )}
      </Lines>
      {refused && <Warning>{refused}</Warning>}
    </Card>
  );
}
