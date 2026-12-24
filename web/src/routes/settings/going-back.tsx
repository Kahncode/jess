// Going back to an earlier time in Settings, Backups (setup-backups.js, "Go back"): the time, what it does, your passkey,
// and Undo for 7 days.

import { useRouter } from "@tanstack/react-router";
import { type ReactNode, type SubmitEvent, useEffect, useState } from "react";

import { Button } from "@/components/button";
import { Command } from "@/components/command";
import { Field } from "@/components/field";
import { Icon } from "@/components/icon";
import { Working } from "@/components/progress";
import { Line, Lines, Warning } from "@/components/surfaces";
import type { Backups } from "@/routes/settings/backups-data";
import { inSentence } from "@/routes/settings/device-names";
import {
  type Change,
  fieldValue,
  goBackAddress,
  UNDO_ADDRESS,
  useGoingBack,
  whyNot,
} from "@/routes/settings/going-back-data";
import { Section } from "@/routes/settings/section";
import { useFormat } from "@/shell/format";
import { useSay } from "@/shell/undo-context";

const HOUR_MS = 3600_000;

/** The time to go back to: an hour ago, until another is picked. */
function PickTime({ earliest }: { earliest: string }) {
  const router = useRouter();
  const [when, setWhen] = useState(() =>
    fieldValue(new Date(Math.max(Date.now() - HOUR_MS, new Date(earliest).getTime() + 60_000))),
  );
  const [refused, setRefused] = useState("");
  const submit = (event: SubmitEvent<HTMLFormElement>) => {
    event.preventDefault();
    const at = new Date(when);
    const why = whyNot(at, earliest);
    setRefused(why ?? "");
    if (why === null) void router.navigate({ href: goBackAddress(at) });
  };
  return (
    <form className="grid gap-3" onSubmit={submit} noValidate>
      <Field
        label="When"
        type="datetime-local"
        min={fieldValue(new Date(earliest))}
        max={fieldValue(new Date())}
        value={when}
        onChange={(event) => {
          setWhen(event.target.value);
        }}
      />
      {refused && <Warning>{refused}</Warning>}
      <div>
        <Button type="submit" action="undo">
          Go back to this time
        </Button>
      </div>
    </form>
  );
}

export function GoingBackSection({ backups }: { backups: Backups }) {
  const format = useFormat();
  const router = useRouter();
  const { earliest, undo } = backups.going_back;
  return (
    <Section
      title="Go back to an earlier time"
      about="Tasks, settings, your brain and files go back together. You can undo it for 7 days."
    >
      {undo && (
        <Lines>
          <Line
            main={`Went back to ${inSentence(format.when(undo.at))}`}
            note={`You can undo it until ${inSentence(format.when(undo.until))}`}
            end={
              <Button
                action="undo"
                small
                aria-label="Undo going back"
                onClick={() => void router.navigate({ href: UNDO_ADDRESS })}
              >
                Undo
              </Button>
            }
          />
        </Lines>
      )}
      {earliest ? (
        <PickTime earliest={earliest} />
      ) : (
        <p className="muted">There is no backup to go back to yet.</p>
      )}
    </Section>
  );
}

const BACKUPS = "/settings/backups";

/** What is confirmed, and its passkey; then the wait, until Jess is back in the other database. */
function Confirm({
  title,
  change,
  refuse,
  done,
  children,
}: {
  title: string;
  change: Change;
  /** The button that changes nothing. */
  refuse: string;
  /** Said once it is done. */
  done: string;
  children: ReactNode;
}) {
  const router = useRouter();
  const say = useSay();
  const going = useGoingBack();
  const leave = () => void router.navigate({ href: BACKUPS });
  const { done: isDone, readAgain } = going;
  useEffect(() => {
    if (!isDone) return;
    void readAgain();
    say(done);
    void router.navigate({ href: BACKUPS });
    // eslint-disable-next-line react-hooks/exhaustive-deps -- once, when it is done
  }, [isDone]);
  return (
    <div className="page confirm">
      <button type="button" className="link back" onClick={leave}>
        <Icon name="left" />
        Backups
      </button>
      <Section title={title}>
        <Lines>{children}</Lines>
      </Section>
      {going.refused && <Warning>{going.refused}</Warning>}
      {going.waiting ? (
        <Working words="I stop now, and open again in about 5 min" />
      ) : (
        <div className="flex flex-wrap items-center gap-2">
          <Button
            variant="primary"
            action="passkey"
            aria-disabled={going.busy ? true : undefined}
            onClick={() => {
              if (!going.busy) void going.confirm(change);
            }}
          >
            Confirm with your passkey
          </Button>
          <Button action="close" onClick={leave}>
            {refuse}
          </Button>
        </div>
      )}
      {going.late && (
        <>
          <Warning>It takes longer than it should. This says where it is, on your server.</Warning>
          <Command>sudo jess status</Command>
        </>
      )}
    </div>
  );
}

const KEPT = <Line main="Your connections and keys stay as they are now" />;

export function GoBackPage({ at }: { at: Date }) {
  const format = useFormat();
  const when = inSentence(format.when(at));
  return (
    <Confirm
      title={`Go back to ${when}?`}
      change={{ action: "go_back", at: at.toISOString() }}
      refuse="Don't go back"
      done={`Went back to ${when}`}
    >
      <Line main="I stop for about 5 min" note={`Then I open as I was at ${format.time(at)}`} />
      <Line
        main="What changed since stays on this server"
        note="For 7 days. Come back to it from Backups"
      />
      {KEPT}
    </Confirm>
  );
}

export function UndoPage({ backups }: { backups: Backups }) {
  const format = useFormat();
  // Kept from the start: once it is undone, the backups no longer have it
  const [undone] = useState(backups.going_back.undo);
  if (!undone) return <Warning>There is nothing to undo any more.</Warning>;
  return (
    <Confirm
      title={`Undo going back to ${inSentence(format.when(undone.at))}?`}
      change={{ action: "undo", undoes: undone.id }}
      refuse="Don't undo it"
      done="Undid going back"
    >
      <Line main="I stop for about 5 min" note="Then I open as I was before going back" />
      <Line main="What changed since you went back is deleted" />
      {KEPT}
    </Confirm>
  );
}
