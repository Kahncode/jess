// "Let another agent in" (features §18b, setup-agents.js): its name, what it may do, where and until when, then its key.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { type SubmitEvent, useState } from "react";

import { api, type Schemas, send } from "@/api/client";
import { Button } from "@/components/button";
import { Field } from "@/components/field";
import { Warning } from "@/components/surfaces";
import { LimitsPart, type Rights, RightsPart, SpacesPart } from "@/routes/settings/agent-fields";
import { NOT_AN_AMOUNT } from "@/routes/costs/words";
import { MadePane } from "@/routes/settings/agent-made";
import { AGENTS_KEY, mostOf, REFUSED, type ShownKey } from "@/routes/settings/agents-data";
import { refusalText } from "@/routes/settings/data";
import { spacesQuery } from "@/shell/queries";

const AT_FIRST: Rights = {
  can_read: true,
  can_add: true,
  can_update: true,
  can_talk: false,
  trusted: false,
};

/** What is asked, its most a month undefined while it isn't an amount. */
type Asked = Omit<Schemas["NewAgentKey"], "most_a_month"> & {
  most_a_month: number | null | undefined;
};

/** What is missing before its key can be made. */
function missing({ can_read, can_add, can_update, space_ids, most_a_month }: Asked): string {
  if (!can_read && !can_add && !can_update) return "Turn on something it may do.";
  if (!space_ids.length) return "Pick at least one space.";
  return most_a_month === undefined ? NOT_AN_AMOUNT : "";
}

function useMake() {
  const queryClient = useQueryClient();
  // The secret is in this state alone: gone with the page
  const [made, setMade] = useState<ShownKey>();
  const [busy, setBusy] = useState(false);
  const [refused, setRefused] = useState("");
  const make = async (asked: Asked) => {
    const lacks = missing(asked);
    setRefused(lacks);
    if (lacks || busy) return;
    setBusy(true);
    const body = { ...asked, most_a_month: asked.most_a_month ?? null };
    try {
      const { value } = await send((init) => api.POST("/api/agents", { body, ...init }));
      setMade(value);
    } catch (error) {
      setRefused(refusalText(error, REFUSED));
    }
    setBusy(false);
    void queryClient.invalidateQueries({ queryKey: AGENTS_KEY });
  };
  return { made, busy, refused, make };
}

/** What is asked, as it is typed; the only space there is needs no choice. */
function useDraft() {
  const { data: spaces = [] } = useQuery(spacesQuery);
  const [name, setName] = useState("");
  const [rights, setRights] = useState(AT_FIRST);
  const [picked, setPicked] = useState<string[]>();
  const [day, setDay] = useState<string | null>(null);
  const [most, setMost] = useState("");
  const chosen = picked ?? (spaces.length === 1 ? spaces.map(({ id }) => id) : []);
  const limits = { ends_on: day, most_a_month: mostOf(most) };
  const body = { name: name.trim(), ...rights, space_ids: chosen, ...limits };
  const shown = { day, onDay: setDay, most, onMost: setMost };
  return { name, setName, rights, setRights, chosen, setPicked, limits: shown, body };
}

function NewAgentForm({ busy, refused, make }: Omit<ReturnType<typeof useMake>, "made">) {
  const draft = useDraft();
  const submit = (event: SubmitEvent) => {
    event.preventDefault();
    void make(draft.body);
  };
  return (
    <form className="page" aria-label="Let another agent in" onSubmit={submit}>
      <div>
        <h2>Let another agent in</h2>
        <p className="muted">Any agent on your own devices. Each gets a key of its own.</p>
      </div>
      <div className="two">
        <div className="page">
          <Field
            label="Its name"
            placeholder="Claude Code"
            required
            pattern=".*\S.*"
            title="A name"
            maxLength={60}
            autoComplete="off"
            value={draft.name}
            onChange={(event) => {
              draft.setName(event.target.value);
            }}
          />
          <RightsPart
            rights={draft.rights}
            onChange={(change) => {
              draft.setRights({ ...draft.rights, ...change });
            }}
          />
        </div>
        <div className="page">
          <SpacesPart chosen={draft.chosen} onChange={draft.setPicked} />
          <LimitsPart {...draft.limits} />
          {refused && <Warning>{refused}</Warning>}
          <div>
            <Button type="submit" variant="primary" disabled={busy}>
              Make its key
            </Button>
          </div>
        </div>
      </div>
    </form>
  );
}

export function NewAgentPane({ onMade }: { onMade: (id: string) => void }) {
  const { made, ...making } = useMake();
  if (!made) return <NewAgentForm {...making} />;
  return (
    <MadePane
      made={made}
      onDone={() => {
        onMade(made.key.id);
      }}
    />
  );
}
