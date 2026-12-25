// Settings, Connections, Google Maps key (setup-0-google.js; tech §5.1): its guide, then what one request to each of
// Google's two APIs found. A key that passed is saved, and no other.

import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { api, ApiError, type Schemas } from "@/api/client";
import { Button } from "@/components/button";
import { GuideResults } from "@/components/guide";
import { Working } from "@/components/progress";
import { Warning } from "@/components/surfaces";
import { mapsGuide } from "@/guides/maps";
import { saveValue } from "@/lib/secure-field";
import { HelpedGuide } from "@/routes/chats/guide-help";
import { PageFrame } from "@/routes/settings/connect-page";
import { REFUSED, secretsQuery } from "@/routes/settings/connections-data";
import { refusalText } from "@/routes/settings/data";
import { Section } from "@/routes/settings/section";

type Test = Schemas["MapsKeyTest"];

function failedTest(error: unknown): Test | null {
  if (!(error instanceof ApiError) || error.code !== "maps_key_refused") return null;
  return (error.body as { test: Test }).test;
}

/** Check the key typed, and save it once it passed: `saved` is then its secret's id. */
function useMapsKey() {
  const queryClient = useQueryClient();
  const [test, setTest] = useState<Test | null>(null);
  const [saved, setSaved] = useState<string | null>(null);
  const [refused, setRefused] = useState("");
  const [busy, setBusy] = useState(false);
  const run = async (key: string, clear: () => void) => {
    setBusy(true);
    setRefused("");
    setTest(null);
    try {
      const secret = await saveValue((init) => api.POST("/api/places/maps-key/fields", init), key);
      clear();
      setTest({ places: null, routes: null, project: null });
      setSaved(secret.id);
    } catch (error) {
      const failed = failedTest(error);
      if (failed) setTest(failed);
      else setRefused(refusalText(error, REFUSED));
    } finally {
      // Saved or not: the vault may have it though its answer was lost
      await queryClient.invalidateQueries({ queryKey: secretsQuery.queryKey });
      await queryClient.invalidateQueries({ queryKey: ["places"] });
      setBusy(false);
    }
  };
  return { test, saved, refused, busy, run };
}

function Results({ test }: { test: Test }) {
  const guide = mapsGuide(test.project ?? null);
  return <GuideResults test={guide.test} results={{ places: test.places, routes: test.routes }} />;
}

function Saved({ test, onDone }: { test: Test | null; onDone: () => void }) {
  return (
    <>
      <Section title="It works">{test && <Results test={test} />}</Section>
      <div>
        <Button action="confirm" variant="primary" onClick={onDone}>
          Done
        </Button>
      </div>
    </>
  );
}

function KeyGuide({ test, refused, busy, run }: Omit<ReturnType<typeof useMapsKey>, "saved">) {
  const guide = mapsGuide(test?.project ?? null);
  return (
    <>
      <HelpedGuide
        guide={guide}
        busy={busy}
        results={test && { places: test.places, routes: test.routes }}
        onTest={({ key }, clear) => void run(key, clear)}
        end={
          <div>
            <Button
              type="submit"
              action="confirm"
              variant="primary"
              aria-disabled={busy ? true : undefined}
            >
              {guide.test.button}
            </Button>
          </div>
        }
      />
      {busy && <Working words="Asking Google" />}
      {refused && <Warning>{refused}</Warning>}
      {test && (
        <Section title="Something is missing">
          <Results test={test} />
        </Section>
      )}
    </>
  );
}

interface MapsKeyPageProps {
  onBack: () => void;
  onDone: (secretId: string) => void;
}

export function MapsKeyPage({ onBack, onDone }: MapsKeyPageProps) {
  const { saved, ...key } = useMapsKey();
  return (
    <PageFrame
      title="Google Maps key"
      about="So I can look places up. Without it, I keep addresses as you type them."
      onBack={onBack}
    >
      {saved ? (
        <Saved
          test={key.test}
          onDone={() => {
            onDone(saved);
          }}
        />
      ) : (
        <KeyGuide {...key} />
      )}
    </PageFrame>
  );
}
