// The outside heartbeat in Settings, Backups (setup-backups.js; tech §1.15): where each sign goes, when it last
// arrived, and its setup.

import { useRouter } from "@tanstack/react-router";

import { Button } from "@/components/button";
import { GuideResults } from "@/components/guide";
import { Working } from "@/components/progress";
import { Dot, Line, Lines, Warning } from "@/components/surfaces";
import { type HeartbeatField, heartbeatGuide } from "@/guides/heartbeat";
import { HelpedGuide } from "@/routes/chats/guide-help";
import {
  type Backups,
  type Heartbeat,
  HEARTBEAT_SETUP,
  signSeen,
  useHeartbeatSetup,
} from "@/routes/settings/backups-data";
import { Section } from "@/routes/settings/section";
import { useFormat } from "@/shell/format";

function SignLine({
  name,
  sign,
  address,
  at,
  everyMinutes,
}: {
  name: string;
  address: string;
  sign: HeartbeatField;
  at: string | null;
  everyMinutes: number;
}) {
  const { text, late } = signSeen(useFormat(), sign, at, everyMinutes);
  return (
    <Line
      main={
        <span className="flex items-center gap-2">
          <Dot status={late ? "failed" : "done"} />
          <span>
            {name}
            <br />
            <span className="small muted">{text}</span>
            <br />
            <span className="small muted break-all">{address}</span>
          </span>
        </span>
      }
    />
  );
}

function Signs({ heartbeat, everyMinutes }: { heartbeat: Heartbeat; everyMinutes: number }) {
  return (
    <>
      <SignLine
        name="I am running"
        sign="alive"
        address={heartbeat.addresses.alive}
        at={heartbeat.alive_at}
        everyMinutes={everyMinutes}
      />
      <SignLine
        name="Backups reach the bucket"
        sign="backups"
        address={heartbeat.addresses.backups}
        at={heartbeat.backups_at}
        everyMinutes={everyMinutes}
      />
    </>
  );
}

/** Its two signs, or how to set it up: once there is a bucket, as the second sign is about it. */
export function HeartbeatSection({ backups }: { backups: Backups }) {
  const router = useRouter();
  const { heartbeat, bucket } = backups;
  if (!heartbeat && !bucket) return null;
  const setUp = () => void router.navigate({ href: HEARTBEAT_SETUP });
  return (
    <Section
      title="Heartbeat"
      about="If either sign stops, the heartbeat service emails you, even when I am down."
    >
      <Lines>
        {heartbeat ? (
          <Signs heartbeat={heartbeat} everyMinutes={backups.off_site_every_minutes} />
        ) : (
          <Line
            main="Not set up"
            note="Optional. It takes a free account at an outside service"
            end={
              <Button action="connect" small aria-label="Set up the heartbeat" onClick={setUp}>
                Set up
              </Button>
            }
          />
        )}
      </Lines>
      {heartbeat && (
        <div>
          <Button action="edit" onClick={setUp}>
            Change the addresses
          </Button>
        </div>
      )}
    </Section>
  );
}

/** Settings, Backups, the heartbeat's setup: its guide, then what the test signs found. The addresses there are are filled in. */
export function HeartbeatSetup({ backups }: { backups: Backups }) {
  const { test, refused, busy, run } = useHeartbeatSetup();
  const guide = heartbeatGuide(backups.off_site_every_minutes);
  const failed = test !== null && Object.values(test).some((problem) => problem !== null);
  return (
    <div className="two">
      <Section
        title="Who tells you when I am down?"
        about="An outside service waits for my signs, and emails you when one stops."
      >
        <HelpedGuide
          guide={guide}
          values={backups.heartbeat?.addresses ?? {}}
          busy={busy}
          again={failed}
          results={test}
          onTest={(typed) => void run(typed)}
        />
      </Section>
      <div className="page">
        {(busy || refused || test) && (
          <Section title="The test">
            {busy && !test && <Working words="Sending a sign to each" />}
            {refused && <Warning>{refused}</Warning>}
            {test && <GuideResults test={guide.test} results={test} />}
          </Section>
        )}
      </div>
    </div>
  );
}
