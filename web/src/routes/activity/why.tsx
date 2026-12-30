// "Why I could" (features §9, jess-activity.js): what allowed an entry of Jess, as Jess worked it out
// (jess/commands/activity_why.py), with the way to the rule that did, or to the chat where you or an agent asked.

import { Link } from "@tanstack/react-router";

import type { Schemas } from "@/api/client";
import type { Formatter } from "@/lib/format";
import { ALONE } from "@/routes/settings/alone-data";
import { useFormat } from "@/shell/format";

type Reason = Schemas["WhyCould"];

function byRule({ does, space, recipient, rule_id }: Reason): string {
  const where = space ? ` in ${space}` : "";
  const whom = recipient ? `, only for ${recipient}` : "";
  const what = does ? `You let me ${does}${where}${whom}.` : "You let me do this without asking.";
  return rule_id ? what : `${what} You took that back since.`;
}

const WORDS: Record<Reason["by"], (why: Reason, format: Formatter, now: Date) => string> = {
  message: () => "You asked me to in a chat.",
  agent: ({ agent }) => `${agent ?? "An agent of yours"} asked me to in a chat, with its own key.`,
  rule: byRule,
  approval: ({ at }, format, now) =>
    at ? `You said yes, ${format.when(at, now)}.` : "You said yes.",
  capture: () => "It comes from what you told me.",
  routine: ({ routine }) =>
    routine ? `It is one of your routines: ${routine}.` : "It is one of your routines.",
  itself: () => "It reaches nobody but you.",
};

export function Why({ why, now }: { why: Reason; now: Date }) {
  const format = useFormat();
  return (
    <dl className="facts one">
      <dt className="small">Why I could</dt>
      <dd>
        {WORDS[why.by](why, format, now)}{" "}
        {why.rule_id && (
          <Link
            className="link"
            to="/settings/$page"
            params={{ page: ALONE }}
            search={{ open: why.rule_id }}
          >
            Change that
          </Link>
        )}
        {why.chat_id && (
          <Link className="link" to="/chats" search={{ open: why.chat_id }}>
            Open the chat
          </Link>
        )}
      </dd>
    </dl>
  );
}
