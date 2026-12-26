// The Inbox's cards about an account (daily-1-signin.js; features §18b): its sign-in ended, or something else stops it,
// and planning with it; or its sign-in ends soon. Reconnect goes straight to Google and answers nothing: Jess drops the
// card once the account works. Its words come from the typed problem beside the card, never from its text.

import { useRouter } from "@tanstack/react-router";

import { ShowWork } from "@/components/chat";
import { DecisionCard } from "@/components/decision";
import { FailureCard } from "@/components/failure";
import { Markdown } from "@/components/markdown";
import { Facts, Part } from "@/routes/inbox/beside";
import type { Answering } from "@/routes/inbox/answering";
import { type Card, isEnded } from "@/routes/inbox/data";
import { besideOf, type BesideOf, timeOrWhen } from "@/routes/inbox/time-words";
import { dayAndTime, FIX, type Problem } from "@/routes/settings/account-words";
import { accountAddress } from "@/routes/settings/connections-data";
import { Said } from "@/routes/settings/parts";
import { useReconnect } from "@/routes/settings/use-reconnect";
import { useFormat } from "@/shell/format";
import { useShortcutKey } from "@/shell/shortcut-registry";

type Account = BesideOf<"connection">;

/** What happened, before "so I've stopped planning". `when`: "today at 08:12". */
const HAPPENED: Record<Problem, (when: string) => string> = {
  not_signed_in: (when) => `My sign-in is gone since ${when}`,
  sign_in_ended: (when) => `Google ended the sign-in ${when}`,
  client_refused: (when) => `Google refuses its app's client ID or secret since ${when}`,
  permission_missing: (when) => `A permission I need is missing since ${when}`,
  api_switched_off: (when) => `Calendars are switched off in its Google app since ${when}`,
  refused_by_organization: (when) => `Its organization doesn't allow me since ${when}`,
  rate_limited: (when) => `Google asked me to wait ${when}`,
  unreachable: (when) => `Google stopped answering ${when}`,
  calendar_closed: (when) => `Google closed its calendars to me ${when}`,
};

const lost = "Nothing is lost";
/** What it takes. The end of a sign-in follows on from "Nothing is lost:", as the mockup says it. */
const wayOn = (problem: Problem) =>
  FIX[problem].startsWith(lost) ? FIX[problem] : `${lost}. ${FIX[problem]}`;

function useAccountCard(card: Card, account: Account | undefined) {
  const router = useRouter();
  const connection = account?.connection_id ?? card.matter_key.split(":")[1] ?? "";
  const { said, reconnect } = useReconnect({ connection, problem: account?.problem ?? null });
  return {
    said,
    reconnect: () => void reconnect(),
    open: () => void router.navigate({ href: accountAddress(connection) }),
  };
}

function Ended({ card, account }: { card: Card; account: Account | undefined }) {
  const format = useFormat();
  const keys = [useShortcutKey("one"), useShortcutKey("two")];
  const { said, reconnect, open } = useAccountCard(card, account);
  const line = "line" in card.payload ? card.payload.line : null;
  const why =
    account?.problem && account.since
      ? `${HAPPENED[account.problem](dayAndTime(format, account.since))}, so I've stopped planning. ${wayOn(account.problem)}`
      : line;
  return (
    <FailureCard
      title={card.payload.title}
      why={
        <>
          {why && <p>{why}</p>}
          {said && <Said text={said} />}
        </>
      }
      answers={[
        {
          id: "reconnect",
          label: "Reconnect",
          action: "connect",
          shortcut: keys[0],
          primary: true,
          onOpen: reconnect,
        },
        { id: "open", label: "Open Connections", action: "show", shortcut: keys[1], onOpen: open },
      ]}
      onAnswer={() => undefined}
    />
  );
}

/** Its sign-in ends soon: only Leave it is an answer. */
function Expiring({
  card,
  account,
  decideBy,
  ...on
}: { card: Card; account: Account; decideBy: { text: string; soon?: boolean } } & Answering) {
  const keys = [useShortcutKey("one"), useShortcutKey("two")];
  const { said, reconnect } = useAccountCard(card, account);
  const line = "line" in card.payload ? card.payload.line : null;
  const leave = "Leave it";
  return (
    <DecisionCard
      question={card.payload.title}
      why={
        <>
          {line && <Markdown className="muted" text={line} />}
          {said && <Said text={said} />}
        </>
      }
      decideBy={decideBy}
      answers={{
        kind: "confirm",
        buttons: [
          {
            id: "renew",
            label: "Reconnect",
            action: "connect",
            shortcut: keys[0],
            primary: true,
            onOpen: reconnect,
          },
          { id: "leave", label: leave, action: "close", shortcut: keys[1] },
        ],
      }}
      onAnswer={(option) => {
        on.onAnswer({ template: "choose", option }, leave);
      }}
      onDone={on.onDone}
    />
  );
}

export function AccountCard({
  card,
  decideBy,
  ...on
}: { card: Card; decideBy: { text: string; soon?: boolean } } & Answering) {
  const account = besideOf(card, "connection");
  if (isEnded(card) || !account) return <Ended card={card} account={account} />;
  return <Expiring card={card} account={account} decideBy={decideBy} {...on} />;
}

/** "Your work account, reminders and everything you add yourself." */
function stillWorking(accounts: string[]): string {
  const names = [...new Set(accounts)].map((name) => `your ${name.split(", ")[1] ?? name}`);
  const all = `${[...names, "reminders"].join(", ")} and everything you add yourself.`;
  return all.charAt(0).toUpperCase() + all.slice(1);
}

/** Beside it: which account, when it was last read, and what goes on without it. */
export function AccountAside({ card }: { card: Card }) {
  const format = useFormat();
  const account = besideOf(card, "connection");
  if (!account) return null;
  const { address, ends_at, last_read_at, problem } = account;
  const lastRead = last_read_at
    ? format.day(last_read_at) === "Today"
      ? `Today ${format.time(last_read_at)}`
      : timeOrWhen(format, last_read_at)
    : "Not yet";
  const facts: [string, string][] = [
    ["Account", account.name],
    ...(address ? [["Address", address] as [string, string]] : []),
    ["Last read", lastRead],
  ];
  if (problem) facts.push(["Affects", "Planning, and the Week from today on"]);
  else if (ends_at) facts.push(["Sign-in ends", format.when(ends_at)]);
  return (
    <aside className="inbox-aside">
      <Part title={problem ? "What happened" : "The account"}>
        <Facts rows={facts} />
      </Part>
      {problem && (
        <>
          <Part title="Still working">
            <p className="muted">{stillWorking(account.working)}</p>
          </Part>
          <ShowWork steps={[`${account.name.split(",")[0] ?? ""}: ${problem}`]} />
        </>
      )}
    </aside>
  );
}
