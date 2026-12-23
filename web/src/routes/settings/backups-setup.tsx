// Settings, Backups, Set up backups (setup-backups.js): the guide of your storage provider, what the bucket's test found,
// and once it is saved, the new recovery kit.

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { GuideResults, SetupGuide } from "@/components/guide";
import { Working } from "@/components/progress";
import { Segmented } from "@/components/segmented";
import { Warning } from "@/components/surfaces";
import { BUCKET_GUIDES, type BucketGuide } from "@/guides/bucket";
import { type Bucket, useBucketSetup } from "@/routes/settings/backups-data";
import { NewKitSection } from "@/routes/settings/kit-section";
import { Section } from "@/routes/settings/section";
import { settingsQuery } from "@/shell/queries";

const [FIRST] = BUCKET_GUIDES as readonly [BucketGuide, ...BucketGuide[]];

/** `bucket`: the one there is, whose address and name are filled in. */
export function BucketSetup({ bucket }: { bucket: Bucket | null }) {
  const [chosen, setChosen] = useState(FIRST.id);
  const { data: settings } = useQuery(settingsQuery);
  const { test, refused, busy, run } = useBucketSetup();
  if (!settings) return null;
  const guide = BUCKET_GUIDES.find(({ id }) => id === chosen) ?? FIRST;
  const failed = test !== null && Object.values(test).some((problem) => problem !== null);
  return (
    <div className="two">
      <Section
        title="Where should backups go?"
        about="A storage bucket you own, at another company than your server."
      >
        <div className="page">
          <div>
            <Segmented
              label="Storage provider"
              segments={BUCKET_GUIDES.map(({ id, name }) => ({ id, label: name }))}
              value={guide.id}
              onChange={setChosen}
            />
          </div>
          <SetupGuide
            guide={guide}
            values={{
              address: bucket?.address ?? "",
              name: bucket?.name ?? "jess-backups",
              limit: `${String(settings.backup_limit_gb)} GB`,
            }}
            busy={busy}
            again={failed}
            onTest={(typed, clear) => void run(typed, clear)}
          />
        </div>
      </Section>
      <div className="page">
        {(busy || refused || test) && (
          <Section title="The test">
            {busy && !test && <Working words="Testing the bucket" />}
            {refused && <Warning>{refused}</Warning>}
            {test && <GuideResults test={guide.test} results={test} />}
          </Section>
        )}
        {test && !failed && <NewKitSection />}
      </div>
    </div>
  );
}
