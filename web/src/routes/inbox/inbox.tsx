// The Inbox (features §9b, daily-2-inbox.js): everything waiting for you, by when it is needed, beside the card open
// now; on a phone, one card at a time. One tap answers and the next card opens, also offline (D47); leaving the screen
// does nothing. Questions answer with 1 2 3, approvals with y, e and n, so going fast never approves anything.

import { useRouter } from "@tanstack/react-router";
import { type RefObject, useContext, useRef, useState } from "react";

import { Empty } from "@/components/nav";
import { useUpdatingBackInS } from "@/lib/updating";
import { AccountAside } from "@/routes/inbox/account-card";
import { InboxCard } from "@/routes/inbox/card";
import { KitAside } from "@/routes/inbox/kit-card";
import { type Shown, useInbox, useOnline } from "@/routes/inbox/data";
import { Band, Keys, List, PhoneTop, Refused } from "@/routes/inbox/parts";
import { CleanupAside } from "@/routes/inbox/backup-cards";
import { PlanAside } from "@/routes/inbox/plan-cards";
import { TimeAside } from "@/routes/inbox/beside";
import { UpdateAside } from "@/routes/inbox/update-card";
import { opensSecret } from "@/routes/settings/connections-data";
import { opensStep, stepAddress } from "@/routes/setup/data";
import { useAnswers } from "@/shell/answers-context";
import type { ShortcutAction } from "@/shell/keys";
import { KeysContext, useShortcut } from "@/shell/shortcut-registry";
import { useUndoSlot } from "@/shell/undo-context";

// How long a card that took the place of an answered one ignores presses, when it asks for a yes: a second tap meant
// for the question before lands on nothing
const ARMING_MS = 600;

type AnswerValue = Parameters<ReturnType<typeof useAnswers>["answer"]>[1];

/**
 * The card open, and the one stepping out after its answer, which keeps its place until it has; then the next one opens
 * where it was. A card asking for a yes that opens that way ignores presses for a moment.
 */
function useFlow(cards: Shown[]) {
  const answers = useAnswers();
  const [openId, setOpenId] = useState<string | null>(null);
  const [leaving, setLeaving] = useState<Shown | null>(null);
  const [place, setPlace] = useState(0);
  const armedAt = useRef(0);
  const found = cards.findIndex((shown) => shown.card.id === openId);
  const at = found >= 0 ? found : Math.min(place, cards.length - 1);
  const show = (shown: Shown | undefined) => {
    if (!shown) return;
    setOpenId(shown.card.id);
    setPlace(cards.indexOf(shown));
  };
  const answer = (shown: Shown, value: AnswerValue, label: string) => {
    setLeaving(shown);
    setPlace(cards.indexOf(shown));
    setOpenId(null);
    answers.answer(shown.card, value, label, () => {
      setOpenId(shown.card.id);
    });
  };
  const done = () => {
    setLeaving(null);
    armedAt.current = Date.now() + ARMING_MS;
  };
  const armed = () => leaving === null && Date.now() >= armedAt.current;
  const step = (by: number) => {
    show(cards[at + by]);
  };
  useShortcut("next", () => {
    step(1);
  });
  useShortcut("previous", () => {
    step(-1);
  });
  return { open: leaving ?? cards[at], at, show, step, answer, done, armed };
}

/** Answer keys press the button that shows the key, in the card open. */
function useAnswerKeys(pane: RefObject<HTMLElement | null>) {
  const keys = useContext(KeysContext);
  const press = (action: ShortcutAction) => () => {
    const key = keys[action];
    const shown = [...(pane.current?.querySelectorAll("kbd") ?? [])].find(
      (kbd) => key && kbd.textContent === key,
    );
    shown?.closest("button")?.click();
  };
  useShortcut("one", press("one"));
  useShortcut("two", press("two"));
  useShortcut("three", press("three"));
  useShortcut("yes", press("yes"));
  useShortcut("change", press("change"));
  useShortcut("no", press("no"));
}

export function InboxScreen() {
  const { query, cards } = useInbox();
  const online = useOnline();
  const backInS = useUpdatingBackInS();
  const pane = useRef<HTMLDivElement>(null);
  const [showList, setShowList] = useState(false);
  const flow = useFlow(cards);
  useAnswerKeys(pane);

  const data = query.data;
  const offlineSince = data && (!online || data.saved) ? data.at : null;
  return (
    <div className="inbox" data-show={showList ? "list" : "card"}>
      <Band offlineSince={offlineSince} backInS={offlineSince === null ? backInS : null} />
      <PhoneTop
        at={flow.at}
        total={cards.length}
        showList={showList}
        onStep={flow.step}
        onToggle={() => {
          setShowList(!showList);
        }}
      />
      <div className="inbox-body">
        <div className="inbox-side">
          <h1>Inbox</h1>
          <List
            cards={cards}
            open={flow.open}
            onOpen={(shown) => {
              flow.show(shown);
              setShowList(false);
            }}
          />
        </div>
        <div className="inbox-pane">
          <div className="inbox-scroll" ref={pane}>
            {flow.open ? (
              <Pane flow={flow} shown={flow.open} />
            ) : (
              data && <Empty title="Nothing needs you." />
            )}
          </div>
          <Foot />
        </div>
      </div>
    </div>
  );
}

/** Under the pane: the undo line, and on a computer the keys. */
function Foot() {
  const slot = useUndoSlot();
  return (
    <div className="inbox-foot">
      <div className="min-w-0 grow" ref={slot} />
      <Keys />
    </div>
  );
}

/** The card open, with why its answer came back, if it did. */
function Pane({ flow, shown }: { flow: ReturnType<typeof useFlow>; shown: Shown }) {
  const { forget } = useAnswers();
  const router = useRouter();
  const { card, refusal, closed } = shown;
  const onClose = () => {
    forget(card.id);
  };
  return (
    <div className="inbox-item" key={`${card.id}:${String(card.version)}`}>
      <div className="grid content-start gap-4">
        {refusal && <Refused because={refusal.because} onClose={closed ? onClose : undefined} />}
        {closed ? (
          <section className="card">
            <h3>{card.payload.title}</h3>
          </section>
        ) : (
          <InboxCard
            card={card}
            soon={shown.group === "today"}
            armed={flow.armed}
            onAnswer={(value, label) => {
              flow.answer(shown, value, label);
              // Something new to set up: its step opens, then the Inbox again
              const step = opensStep(card, value);
              if (step) void router.navigate({ href: stepAddress(step, "/inbox") });
              // A secret about to stop working: it opens in Settings, ready for its new value
              const secret = opensSecret(card, value);
              if (secret) void router.navigate({ href: secret });
            }}
            onDone={flow.done}
          />
        )}
      </div>
      {!closed && <UpdateAside card={card} />}
      {!closed && <KitAside card={card} />}
      {!closed && <TimeAside card={card} />}
      {!closed && <PlanAside card={card} />}
      {!closed && <CleanupAside card={card} />}
      {!closed && <AccountAside card={card} />}
    </div>
  );
}
