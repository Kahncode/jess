// "Let another agent in" (features §18b, setup-agents.js): its name, what it may do, where and until when, then its key.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { type SubmitEvent, useState } from "react";

import { api, type Schemas, send } from "@/api/client";
import { Button } from "@/components/button";
import { Field } from "@/components/field";
import { Warning } from "@/components/surfaces";
import { LimitsPart, type Rights, RightsPart, SpacesPart } from "@/routes/settings/agent-fields";
import { MadePane } from "@/routes/settings/agent-made";
import { AGENTS_KEY, REFUSED, type ShownKey } from "@/routes/settings/agents-data";
import { refusalText } from "@/routes/settings/data";
import { spacesQuery } from "@/shell/queries";

const AT_FIRST: Rights = { can_read: true, can_add: true, can_update: true, trusted: false };

/** What is missing before its key can be made. */
function missing({ can_read, can_add, can_update, space_ids }: Schemas["NewAgentKey"]): string {
  if (!can_read && !can_add && !can_update) return "Turn on something it may do.";
  return space_ids.length ? "" : "Pick at least one space.";
}

function useMake() {
  const queryClient = useQueryClient();
  // The secret is in this state alone: gone with the page
  const [made, setMade] = useState<ShownKey>();
  const [busy, setBusy] = useState(false);
  const [refused, setRefused] = useState("");
  const make = async (body: Schemas["NewAgentKey"]) => {
    const lacks = missing(body);
    setRefused(lacks);
    if (lacks || busy) return;
    setBusy(true);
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
  const chosen = picked ?? (spaces.length === 1 ? spaces.map(({ id }) => id) : []);
  const body = { name: name.trim(), ...rights, space_ids: chosen, ends_on: day };
  return { name, setName, rights, setRights, chosen, setPicked, day, setDay, body };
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
          <LimitsPart day={draft.day} onDay={draft.setDay} />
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
