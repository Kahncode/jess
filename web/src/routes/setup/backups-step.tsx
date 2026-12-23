// Onboarding, Backups (setup-onboarding-2.js), the last step: Set up opens the bucket's setup, in Settings.

import { useQuery } from "@tanstack/react-query";
import { useRouter } from "@tanstack/react-router";

import { Button } from "@/components/button";
import { Card, Line, Lines } from "@/components/surfaces";
import { backupsQuery, BUCKET_SETUP } from "@/routes/settings/backups-data";
import { Say, StepEnd } from "@/routes/setup/frame";
import { useStep } from "@/routes/setup/step";
import { NAVIGATION } from "@/screens";

export function BackupsStep() {
  const router = useRouter();
  const { next } = useStep();
  const { data: backups } = useQuery(backupsQuery);
  if (!backups) return null;
  // The first tab, which the app opens on
  const home = NAVIGATION.tabs[0]?.label ?? "the app";
  return (
    <form
      className="contents"
      onSubmit={(event) => {
        event.preventDefault();
        next();
      }}
    >
      <Say title="Keep a copy somewhere safe">
        If you lose the server, this and your recovery kit bring everything back.
      </Say>
      <Card>
        <Lines>
          <Line
            main="Backups"
            note={
              backups.bucket
                ? `A copy of everything goes to ${backups.bucket.name}`
                : "A copy of everything, in storage you own"
            }
            end={
              !backups.bucket && (
                <Button
                  action="connect"
                  small
                  onClick={() => void router.navigate({ href: BUCKET_SETUP })}
                >
                  Set up
                </Button>
              )
            }
          />
        </Lines>
        {!backups.bucket && (
          <p className="small muted">
            Setting up backups changes your recovery kit, so I&apos;ll ask you to save it again.
          </p>
        )}
      </Card>
      <StepEnd go={`Open ${home}`} />
    </form>
  );
}
