// Settings, Backups (setup-backups.js): the latest backups, your bucket, the heartbeat, going back to a time, the recovery kit
// and what to run if the server is lost. `?open=bucket` is the bucket's setup (backups-setup.tsx), `?open=heartbeat` the
// heartbeat's, `?open=go-back&at=…` and `?open=undo` what your passkey confirms (going-back.tsx).

import { useQuery } from "@tanstack/react-query";
import { useRouter, useSearch } from "@tanstack/react-router";

import { Button } from "@/components/button";
import { Command } from "@/components/command";
import { SecretField } from "@/components/field";
import { Line, Lines, Warning } from "@/components/surfaces";
import {
  type Backups,
  backupsQuery,
  type Bucket,
  BUCKET_SETUP,
  inBucketText,
  lastTestText,
  onServerText,
} from "@/routes/settings/backups-data";
import { BucketSetup } from "@/routes/settings/backups-setup";
import { secretsQuery } from "@/routes/settings/connections-data";
import { GoBackPage, GoingBackSection, UndoPage } from "@/routes/settings/going-back";
import { HeartbeatSection, HeartbeatSetup } from "@/routes/settings/heartbeat";
import { KitSection } from "@/routes/settings/kit-section";
import { Section } from "@/routes/settings/section";
import { useFormat } from "@/shell/format";
import { settingsQuery } from "@/shell/queries";

function Latest({ backups }: { backups: Backups }) {
  const format = useFormat();
  const { data: settings } = useQuery(settingsQuery);
  const { bucket, last_test } = backups;
  return (
    <Section title="Latest backups" about="Nothing is sent when nothing changed.">
      <dl className="facts">
        <dt>On this server</dt>
        <dd>{onServerText(format, backups)}</dd>
        {bucket && (
          <>
            <dt>In your bucket</dt>
            <dd>{inBucketText(format, backups, bucket)}</dd>
            <dt>Size</dt>
            <dd>
              <span className="num">{format.size(bucket.size_bytes)}</span>
              {settings && (
                <>
                  {" of your "}
                  <span className="num">{settings.backup_limit_gb} GB</span> limit
                </>
              )}
            </dd>
          </>
        )}
        {(bucket ?? last_test) && (
          <>
            <dt>Last test</dt>
            <dd>{lastTestText(format, last_test)}</dd>
          </>
        )}
      </dl>
    </Section>
  );
}

function BucketFacts({ bucket, onSetUp }: { bucket: Bucket; onSetUp: () => void }) {
  const format = useFormat();
  const { data: secrets } = useQuery(secretsQuery);
  const key = secrets?.find((secret) => secret.id === bucket.secret_id);
  return (
    <>
      <dl className="facts">
        <dt>Bucket</dt>
        <dd>{bucket.name}</dd>
        <dt>Address</dt>
        <dd>{bucket.address}</dd>
      </dl>
      {key && (
        <SecretField
          label="Bucket key"
          saved={format.date(key.saved_at)}
          hint="Kept in your vault, and in your recovery kit."
          onReplace={onSetUp}
        />
      )}
      <p className="small muted">I never delete a backup there on my own.</p>
      <div>
        <Button action="edit" onClick={onSetUp}>
          Change the bucket
        </Button>
      </div>
    </>
  );
}

function Where({ backups }: { backups: Backups }) {
  const router = useRouter();
  const setUp = () => void router.navigate({ href: BUCKET_SETUP });
  return (
    <Section title="Where they go">
      {!backups.vault_answers && (
        <Warning>My vault doesn&apos;t answer, so I can&apos;t tell where they go.</Warning>
      )}
      {backups.vault_answers && !backups.bucket && (
        <Lines>
          <Line
            main="Only on this server"
            note="Keep a copy of everything in storage you own"
            end={
              <Button action="connect" small onClick={setUp}>
                Set up
              </Button>
            }
          />
        </Lines>
      )}
      {backups.bucket && <BucketFacts bucket={backups.bucket} onSetUp={setUp} />}
    </Section>
  );
}

export function BackupsSettings() {
  const { open, at }: { open?: string; at?: string } = useSearch({ strict: false });
  const { data: backups } = useQuery(backupsQuery);
  if (!backups) return null;
  if (open === "bucket") return <BucketSetup backups={backups} />;
  if (open === "heartbeat") return <HeartbeatSetup backups={backups} />;
  if (open === "undo") return <UndoPage backups={backups} />;
  const moment = new Date(at ?? NaN);
  if (open === "go-back" && !Number.isNaN(moment.getTime())) return <GoBackPage at={moment} />;
  return (
    <div className="two">
      <div className="page">
        <Latest backups={backups} />
        <Where backups={backups} />
        <HeartbeatSection backups={backups} />
      </div>
      <div className="page">
        <GoingBackSection backups={backups} />
        <KitSection />
        <Section title="If you lose the server">
          <Command>sudo jess restore</Command>
          <p className="muted">
            On a new server, with your recovery kit. You are back in about an hour, with up to an
            hour of changes lost.
          </p>
        </Section>
      </div>
    </div>
  );
}
