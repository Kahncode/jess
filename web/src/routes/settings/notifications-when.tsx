// "Tell me when" (features §22, setup-notices.js): what Jess watches for to tell you, each opened in Automations, and a
// new one said in a chat, where Jess works out how to check it.

import { useQuery } from "@tanstack/react-query";
import { Link, useRouter } from "@tanstack/react-router";
import { type SubmitEvent, useState } from "react";

import { Button } from "@/components/button";
import { Line, Lines } from "@/components/surfaces";
import { type Automation, automationsQuery, idOf } from "@/routes/automations/data";
import { pausedWords } from "@/routes/automations/words";
import { Section } from "@/routes/settings/parts";
import { MicButton } from "@/shell/adding/mic";
import { useChats } from "@/shell/chats-context";
import { useFormat } from "@/shell/format";
import { useSay } from "@/shell/undo-context";

/** What it waits for, and until when: "When Book the room is done, or Fri 18/12 09:00 at the latest". */
function useNote() {
  const format = useFormat();
  return (automation: Automation): string => {
    const { waits, next_at } = automation;
    const latest = next_at ? `, or ${format.when(next_at)} at the latest` : "";
    const when = `When ${waits?.said ?? ""}${latest}`;
    const unread = waits?.unread ? ". I can't read its calendar right now" : "";
    const paused = pausedWords(format, automation);
    return `${when}${unread}${paused ? `. ${paused}` : ""}`;
  };
}

function Conditions() {
  const noteOf = useNote();
  const { data: automations = [] } = useQuery(automationsQuery);
  // An email nobody answered is a follow-up of its own: it asks again, it tells nothing
  const conditions = automations.filter((each) => each.waits && !each.follow_id);
  if (!conditions.length) return null;
  return (
    <Lines>
      {conditions.map((each) => (
        <Line
          key={idOf(each)}
          main={
            <Link className="link" to="/automations" search={{ open: idOf(each) }}>
              {each.name}
            </Link>
          }
          note={noteOf(each)}
        />
      ))}
    </Lines>
  );
}

const ASKED = "Tell me when";

function AddOne() {
  const router = useRouter();
  const { say } = useChats();
  const line = useSay();
  const [text, setText] = useState("");
  const [sending, setSending] = useState(false);
  const ask = async () => {
    const typed = text.trim();
    setSending(true);
    const whole = typed.toLowerCase().startsWith(ASKED.toLowerCase());
    const said = await say({ chatId: null }, whole ? typed : `${ASKED} ${typed}`);
    setSending(false);
    if ("refused" in said) {
      line(said.refused);
      return;
    }
    setText("");
    void router.navigate({ to: "/chats", search: { open: "held" in said ? "new" : said.chatId } });
  };
  return (
    <form
      className="add"
      onSubmit={(event: SubmitEvent) => {
        event.preventDefault();
        if (text.trim() && !sending) void ask();
      }}
    >
      <span className="field">
        <input
          aria-label={ASKED}
          placeholder="Tell me when the dentist's appointment ends"
          autoComplete="off"
          value={text}
          onChange={(event) => {
            setText(event.target.value);
          }}
        />
        <MicButton inField chat={() => ({ chatId: null, itemIds: [] })} />
      </span>
      <Button type="submit" action="add">
        Add
      </Button>
    </form>
  );
}

export function TellMeWhen() {
  return (
    <Section title={ASKED} sub="Say it in your words. I work out how to check it, in a chat.">
      <Conditions />
      <AddOne />
      <p className="small muted">
        Each one is also in{" "}
        <Link className="link" to="/automations">
          Automations
        </Link>
        .
      </p>
    </Section>
  );
}
