// Settings, Backups, Set up backups (setup-backups.js): the guide of your storage provider, what the bucket's test found,
// and once it is saved, the new recovery kit and the heartbeat, which is optional.

import { useQuery } from "@tanstack/react-query";
import { useRef, useState } from "react";

import { Button } from "@/components/button";
import { GuideResults } from "@/components/guide";
import { Working } from "@/components/progress";
import { Segmented } from "@/components/segmented";
import { Warning } from "@/components/surfaces";
import { BUCKET_GUIDES, BUCKET_TEST, type BucketField, type BucketGuide } from "@/guides/bucket";
import { fillIn } from "@/lib/fill-in";
import { HelpedGuide } from "@/routes/chats/guide-help";
import type { Backups } from "@/routes/settings/backups-data";
import { readAddress, useBucketSetup } from "@/routes/settings/bucket-setup-data";
import { HeartbeatSection } from "@/routes/settings/heartbeat";
import { NewKitSection } from "@/routes/settings/kit-section";
import { kitQuery } from "@/routes/settings/recovery-kit";
import { Section } from "@/routes/settings/section";
import { settingsQuery } from "@/shell/queries";

const [FIRST] = BUCKET_GUIDES as readonly [BucketGuide, ...BucketGuide[]];

/** The address names a bucket, and another one was typed. */
interface TwoNames {
  host: string;
  names: readonly [inAddress: string, typed: string];
}

/** Which bucket is meant. The answer goes on with the test: only the address's host and that name are left. */
function WhichBucket({ two, onChosen }: { two: TwoNames; onChosen: () => void }) {
  const [inAddress, typed] = two.names;
  return (
    <div className="grid gap-3" role="alert">
      <p>
        The address names the bucket {inAddress}, and you typed {typed}. Which one is it?
      </p>
      <div className="flex flex-wrap gap-2">
        {two.names.map((name) => (
          <Button
            key={name}
            action="confirm"
            onClick={({ currentTarget: { form } }) => {
              if (!form) return;
              fillIn(form, "address", two.host);
              fillIn(form, "name", name);
              onChosen();
              form.requestSubmit();
            }}
          >
            Use {name}
          </Button>
        ))}
      </div>
    </div>
  );
}

/** What the test left saved: the bucket and what is left to do, or nothing. */
function WhatIsSaved({ passed, backups }: { passed: boolean; backups: Backups }) {
  const { data: kit } = useQuery(kitQuery);
  if (!passed)
    return (
      <p>
        Nothing was saved.
        {backups.bucket && ` Backups still go to ${backups.bucket.name}.`}
      </p>
    );
  return (
    <p>
      The bucket is saved, and backups now go there.
      {!kit?.saved_at && " Your new recovery kit is still to be saved."}
    </p>
  );
}

/** The guide's fields: a bucket's name in the address fills in its own field, unless another was typed there. */
function BucketGuideForm({
  backups: { bucket },
  limit,
  setup: { test, busy, run },
}: {
  backups: Backups;
  limit: number;
  setup: ReturnType<typeof useBucketSetup>;
}) {
  const [chosen, setChosen] = useState(FIRST.id);
  const [two, setTwo] = useState<TwoNames | null>(null);
  const nameTyped = useRef(false);
  const guide = BUCKET_GUIDES.find(({ id }) => id === chosen) ?? FIRST;
  const onTyped = (field: BucketField, value: string, form: HTMLFormElement) => {
    if (field === "name") nameTyped.current = value.trim() !== "";
    if (field === "address" && !nameTyped.current)
      fillIn(form, "name", readAddress(value)?.name ?? null);
    if (field === "address" || field === "name") setTwo(null);
  };
  const onTest = (typed: Record<BucketField, string>, clear: () => void) => {
    const address = readAddress(typed.address);
    if (address?.name && address.name !== typed.name)
      setTwo({ host: address.host, names: [address.name, typed.name] });
    else void run(typed, clear);
  };
  return (
    <div className="page">
      <div>
        <Segmented
          label="Storage provider"
          segments={BUCKET_GUIDES.map(({ id, name }) => ({ id, label: name }))}
          value={guide.id}
          onChange={setChosen}
        />
      </div>
      <HelpedGuide
        guide={guide}
        values={{
          address: bucket?.address ?? "",
          name: bucket?.name ?? "jess-backups",
          limit: `${String(limit)} GB`,
        }}
        busy={busy}
        again={Boolean(test?.write_read)}
        results={test}
        after={
          two
            ? {
                3: (
                  <WhichBucket
                    two={two}
                    onChosen={() => {
                      setTwo(null);
                    }}
                  />
                ),
              }
            : {}
        }
        onTyped={onTyped}
        onTest={onTest}
      />
    </div>
  );
}

/** The address and name of the bucket there is are filled in. */
export function BucketSetup({ backups }: { backups: Backups }) {
  const { data: settings } = useQuery(settingsQuery);
  // Read here so that the test waits for its new version, before anything says whether it is saved
  useQuery(kitQuery);
  const setup = useBucketSetup();
  if (!settings) return null;
  const { test, refused, busy } = setup;
  const passed = test?.write_read === null;
  return (
    <div className="two">
      <Section
        title="Where should backups go?"
        about="A storage bucket you own, at another company than your server."
      >
        <BucketGuideForm backups={backups} limit={settings.backup_limit_gb} setup={setup} />
      </Section>
      <div className="page">
        {(busy || refused || test) && (
          <Section title="The test">
            {busy && <Working words="Testing the bucket" />}
            {test && <GuideResults test={BUCKET_TEST} results={test} />}
            {test && <WhatIsSaved passed={passed} backups={backups} />}
            {refused && <Warning>{refused}</Warning>}
          </Section>
        )}
        {passed && <NewKitSection />}
        {passed && !backups.heartbeat && <HeartbeatSection backups={backups} />}
      </div>
    </div>
  );
}
