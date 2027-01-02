// Settings, Notifications (features §22, setup-notices.js): the five kinds that may interrupt, what you want less of,
// what to tell you of, how many a day, the quiet hours your windows leave, and each device.

import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { type SubmitEvent, useState } from "react";

import { api, type Schemas } from "@/api/client";
import { Button } from "@/components/button";
import { Line, Lines } from "@/components/surfaces";
import { Switch } from "@/components/switch";
import { automationsQuery } from "@/routes/automations/data";
import { routinesQuery } from "@/routes/routines/data";
import { refusalText, type Settings, useChangeSettings } from "@/routes/settings/data";
import { Where } from "@/routes/settings/notifications-devices";
import { lessQuery, quietLines, quietQuery } from "@/routes/settings/notifications-data";
import { TellMeWhen } from "@/routes/settings/notifications-when";
import { Section } from "@/routes/settings/parts";
import { windowsQuery } from "@/routes/windows/data";
import { useFormat } from "@/shell/format";
import { useNow } from "@/shell/now";
import { settingsQuery } from "@/shell/queries";
import { useSay, useWrite } from "@/shell/undo-context";

type KindSetting = keyof Settings &
  `notify_${"decisions" | "failures" | "asked" | "check_ins" | "together"}`;

const KINDS: { setting: KindSetting; what: string; when: string }[] = [
  {
    setting: "notify_decisions",
    what: "A question that can't wait",
    when: "Its time runs out before your next check-in",
  },
  {
    setting: "notify_failures",
    what: "Something you depend on failed",
    when: "One alert per problem",
  },
  {
    setting: "notify_asked",
    what: "Something you asked for",
    when: "A reminder, or anything in the list below",
  },
  { setting: "notify_check_ins", what: "Your check-ins", when: "At the times you chose" },
  {
    setting: "notify_together",
    what: "A task we do together starts",
    when: "At its time in your week",
  },
];

const DAY_MS = 24 * 60 * 60 * 1000;

/** "Morning brief 07:00, Evening wrap 18:00": your check-ins that are on, with when each comes next. */
function useCheckIns(): string | null {
  const format = useFormat();
  const now = useNow();
  const { data: routines = [] } = useQuery(routinesQuery);
  const { data: automations = [] } = useQuery(automationsQuery);
  const named = routines
    .filter((routine) => routine.is_on)
    .map(({ name, runs_as }) => {
      const next = automations.find((each) => each.routine === runs_as)?.next_at;
      if (!next) return name;
      const soon = new Date(next).getTime() - now.getTime() <= DAY_MS;
      return `${name} ${soon ? format.time(next) : format.when(next, now)}`;
    });
  return named.length ? named.join(", ") : null;
}

function Kinds({ settings }: { settings: Settings }) {
  const change = useChangeSettings();
  const say = useSay();
  const checkIns = useCheckIns();
  return (
    <Section
      title="Why I may interrupt you"
      sub="Only these five, and you can turn each one off. Everything else waits in the Inbox."
    >
      <Lines>
        {KINDS.map(({ setting, what, when }) => (
          <Line
            key={setting}
            main={what}
            note={setting === "notify_check_ins" ? (checkIns ?? when) : when}
            end={
              <Switch
                label={what}
                on={settings[setting]}
                onChange={(on) => {
                  change({ [setting]: on }).catch((error: unknown) => {
                    say(refusalText(error, {}));
                  });
                }}
              />
            }
          />
        ))}
      </Lines>
    </Section>
  );
}

function Less() {
  const format = useFormat();
  const write = useWrite();
  const say = useSay();
  const { data: less = [] } = useQuery(lessQuery);
  if (!less.length) return null;
  const again = ({ id }: Schemas["LessView"]) => {
    write((init) =>
      api.DELETE("/api/notifications/less/{less_id}", {
        params: { path: { less_id: id } },
        ...init,
      }),
    ).catch((error: unknown) => {
      say(refusalText(error, { not_found: "I tell you of this already." }));
    });
  };
  return (
    <Section title="Less of this" sub="What you asked me to keep for later.">
      <Lines>
        {less.map((each) => (
          <Line
            key={each.id}
            wrap
            main={each.name}
            note={`Since ${format.shortDay(each.created_at)}. It waits for your check-in`}
            end={
              <Button
                action="repeat"
                small
                aria-label={`Tell me again: ${each.name}`}
                onClick={() => {
                  again(each);
                }}
              >
                Tell me again
              </Button>
            }
          />
        ))}
      </Lines>
    </Section>
  );
}

const MOST = 100;

/** Saved on Enter or on leaving the field; emptied, there is no limit. */
function AtMost({ limit }: { limit: number | null }) {
  const change = useChangeSettings();
  const [typed, setTyped] = useState<string | null>(null);
  const [refused, setRefused] = useState("");
  const held = limit === null ? "" : String(limit);
  const save = async () => {
    const text = (typed ?? held).trim();
    const next = text === "" ? null : Number(text);
    if (next !== null && !(/^\d+$/.test(text) && next >= 1 && next <= MOST)) {
      setRefused(`Type a number from 1 to ${String(MOST)}, or nothing.`);
      return;
    }
    try {
      if (next !== limit) await change({ notify_limit: next });
      setTyped(null);
      setRefused("");
    } catch (error) {
      setRefused(refusalText(error, {}));
    }
  };
  return (
    <Section
      title="At most"
      sub="Leave it empty for no limit. Your reminders and check-ins never count."
    >
      <form
        className="grid gap-1"
        noValidate
        onSubmit={(event: SubmitEvent) => {
          event.preventDefault();
          void save();
        }}
      >
        <span className="flex items-center gap-2">
          <span className="field short">
            <input
              className="num"
              inputMode="numeric"
              autoComplete="off"
              aria-label="Notifications a day"
              aria-invalid={refused ? true : undefined}
              placeholder="No limit"
              value={typed ?? held}
              onChange={(event) => {
                setTyped(event.target.value);
              }}
              onBlur={() => void save()}
            />
          </span>
          a day
        </span>
        {refused && (
          <span className="small" role="alert">
            {refused}
          </span>
        )}
      </form>
    </Section>
  );
}

function QuietHours() {
  const format = useFormat();
  const now = useNow();
  const { data: times } = useQuery(quietQuery);
  const { data: windows } = useQuery(windowsQuery);
  const lines = quietLines(format, times ?? [], now);
  return (
    <Section
      title="Quiet hours"
      sub="The time outside your windows, where you are. Only your reminders and check-ins come through; the rest arrives when they end."
    >
      {lines.length > 0 && (
        <Lines>
          {lines.map(({ days, times: at, note }) => (
            <Line key={at} main={days} note={note} end={<span className="num">{at}</span>} />
          ))}
        </Lines>
      )}
      {times && windows && !lines.length && (
        <p>
          {windows.length
            ? "None: your windows leave no time outside them."
            : "None until you have a window: they are the time outside your windows."}
        </p>
      )}
      <Link
        className="link justify-self-start"
        to="/settings/$page"
        params={{ page: "schedule-rules" }}
      >
        Change your windows
      </Link>
    </Section>
  );
}

export function NotificationsPage() {
  const { data: settings } = useQuery(settingsQuery);
  if (!settings) return null;
  return (
    <div className="two">
      <div className="page">
        <Kinds settings={settings} />
        <Less />
        <TellMeWhen />
      </div>
      <div className="page">
        <AtMost limit={settings.notify_limit ?? null} />
        <QuietHours />
        <Where />
      </div>
    </div>
  );
}
