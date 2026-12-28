// How far back to look for the people you know (setup-0-google-mail.js, D146), once an account's mail works: after
// connecting it, and in Connections, where it can be changed. Nothing is looked at before you say.

import { useQuery } from "@tanstack/react-query";

import { type Choice, Option } from "@/components/decision";
import { Working } from "@/components/progress";
import { Warning } from "@/components/surfaces";
import type { Connection } from "@/routes/connect/data";
import { isWithoutMail } from "@/routes/connect/mail-data";
import {
  type Back,
  type LookingBack,
  lookingBackQuery,
  useLookBack,
} from "@/routes/connect/people-data";
import { FIX, WHY } from "@/routes/settings/account-words";
import { Section } from "@/routes/settings/section";
import { useFormat } from "@/shell/format";

const CHOICES: (Choice & { id: Back })[] = [
  { id: "three_months", label: "3 months" },
  { id: "year", label: "A year", note: "Suggested. About 10 min, in the background" },
  { id: "everything", label: "Everything", note: "About an hour for 40,000 emails" },
  { id: "none", label: "Don't look back", note: "I learn who you know from now on" },
];

const count = (n: number, one: string, more: string) => `${String(n)} ${n === 1 ? one : more}`;

/** Where it is, once you said how far. */
function Progress({ looking }: { looking: LookingBack }) {
  const format = useFormat();
  const { back, state, emails, people, problem, reached_at } = looking;
  if (back === "none") return null;
  const found = `${count(people, "person", "people")} in ${count(emails, "email", "emails")}`;
  if (problem) {
    const why =
      problem === "api_switched_off"
        ? "Mail is switched off in its Google app."
        : `${WHY[problem]} ${FIX[problem]}`;
    return (
      <Warning>
        I got back to {format.date(reached_at)}, then stopped. {why}
      </Warning>
    );
  }
  if (state === "done")
    return (
      <p className="small muted" role="status">
        Done: {found}
      </p>
    );
  return <Working words={`Back to ${format.date(reached_at)} so far: ${found}`} />;
}

export function PeopleBack({ account }: { account: Connection }) {
  const { data } = useQuery(lookingBackQuery);
  const { look, asked, refused } = useLookBack(account.id);
  if (!data || isWithoutMail(account)) return null;
  const looking = data.find(({ connection_id }) => connection_id === account.id);
  const chosen = asked ?? looking?.back;
  return (
    <Section
      title="How far back should I look for people?"
      about="I add everyone you wrote to, with when you last spoke. I read only names, addresses and dates, so it costs nothing."
    >
      <div className="opts" role="group" aria-label="How far back">
        {CHOICES.map((choice) => (
          <Option
            key={choice.id}
            choice={choice}
            pressed={chosen === choice.id}
            onPress={() => {
              if (!asked && chosen !== choice.id) void look(choice.id);
            }}
          />
        ))}
      </div>
      {looking && !asked && <Progress looking={looking} />}
      {refused && <Warning>{refused}</Warning>}
    </Section>
  );
}
