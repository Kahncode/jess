// Onboarding, Models (setup-onboarding-1.js; D71, D100): OpenRouter's key, then the main and the cheap model from its
// live list, each with its price, those for brain search and reading aloud if you want them, and the limit a month. The models can be picked once the key works.

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { Button, LinkButton } from "@/components/button";
import { SecretField } from "@/components/field";
import { GuideResults } from "@/components/guide";
import { Working } from "@/components/progress";
import { Card, Line, Lines, Warning } from "@/components/surfaces";
import { OPENROUTER_GUIDE } from "@/guides/openrouter";
import { HelpedGuide } from "@/routes/chats/guide-help";
import { limitsQuery } from "@/routes/costs/data";
import { LimitField } from "@/routes/costs/limit-field";
import { BrainSearch } from "@/routes/models/brain-search";
import { type Choices, choicesQuery, isPicked, modelsQuery } from "@/routes/models/data";
import { ReadingAloud } from "@/routes/models/reading-aloud";
import { TwoModels } from "@/routes/models/two-models";
import { type ModelsKey, useModelsKey } from "@/routes/models/use-key";
import { SLOTS } from "@/routes/models/words";
import { Section } from "@/routes/settings/section";
import { Say, StepEnd } from "@/routes/setup/frame";
import { useStep } from "@/routes/setup/step";
import { useFormat } from "@/shell/format";

function Why() {
  return (
    <Say title="Give me a model to think with">
      I need one to talk with you and to sort what you tell me. You pay the provider directly.
    </Say>
  );
}

/** The limit for everything, a button that opens its field. */
function LimitLine() {
  const format = useFormat();
  const { data: limits } = useQuery(limitsQuery);
  const [open, setOpen] = useState(false);
  const amount = limits?.[0]?.amount;
  if (amount === undefined) return null;
  const said = `${format.dollars(amount)} a month`;
  return (
    <div>
      <Line
        main="Spending limit"
        note="For my models and searches. What I do by myself stops when it is reached."
        end={
          <Button
            small
            aria-label={`Spending limit: ${said}`}
            aria-expanded={open}
            onClick={() => {
              setOpen(!open);
            }}
          >
            <span className="num">{said}</span>
          </Button>
        }
      />
      {open && (
        <LimitField
          target={{}}
          name="everything"
          label="Most per month, in dollars"
          amount={amount}
          onSaved={() => {
            setOpen(false);
          }}
        />
      )}
    </div>
  );
}

/** Until a test here passed: the guide, with the key saved if there is one, and what is picked next. */
function KeyPart({ modelsKey }: { modelsKey: ModelsKey }) {
  const format = useFormat();
  const { saved, results, refused, busy, replace, check } = modelsKey;
  const held = saved && (
    <SecretField label="Key" saved={format.date(saved.saved_at)} onReplace={replace} />
  );
  return (
    <>
      <HelpedGuide
        guide={OPENROUTER_GUIDE}
        results={results}
        busy={busy}
        saved={held ? { key: held } : {}}
        onTest={({ key }, clear) => void check(key, clear)}
        end={
          <>
            {busy && <Working words="Asking OpenRouter" />}
            {refused && <Warning>{refused}</Warning>}
            {results && (
              <Section title="Something is missing">
                <GuideResults test={OPENROUTER_GUIDE.test} results={results} />
              </Section>
            )}
            <Card>
              <Lines>
                <Line main={SLOTS.main.title} note={`${SLOTS.main.does}. You pick it next.`} />
                <Line main={SLOTS.cheap.title} note={`${SLOTS.cheap.does}. You pick it next.`} />
              </Lines>
            </Card>
            <StepEnd go={OPENROUTER_GUIDE.test.button} action="confirm" busy={busy} />
          </>
        }
      />
    </>
  );
}

/** Once it works: the models and the limit. */
function PickPart({ choices, modelsKey }: { choices: Choices; modelsKey: ModelsKey }) {
  const { next } = useStep();
  const [missing, setMissing] = useState(false);
  const { results, replace } = modelsKey;
  const picked = isPicked(choices);
  return (
    <>
      <Section title="The key works">
        {results && <GuideResults test={OPENROUTER_GUIDE.test} results={results} />}
        <div>
          <LinkButton onClick={replace}>Use another key</LinkButton>
        </div>
      </Section>
      <Card>
        <Lines>
          <TwoModels choices={choices} />
          <BrainSearch choices={choices} explained />
          <ReadingAloud choices={choices} explained />
          <LimitLine />
        </Lines>
      </Card>
      {missing && !picked && <Warning>Pick a main and a cheap model first.</Warning>}
      <form
        className="contents"
        onSubmit={(event) => {
          event.preventDefault();
          if (picked) next();
          else setMissing(true);
        }}
      >
        <StepEnd go="Continue" />
      </form>
    </>
  );
}

export function ModelsStep() {
  const modelsKey = useModelsKey();
  const { data: models } = useQuery(modelsQuery);
  const { data: choices } = useQuery(choicesQuery);
  if (!models || !choices) return null;
  const { results, busy } = modelsKey;
  // Only a test passed here says so: a key saved earlier may have been refused, with the last one's models still listed
  const passed = results !== null && (results.key ?? results.credit) === null;
  const works = passed && models.length > 0 && !busy;
  return (
    <>
      <Why />
      {works ? (
        <PickPart choices={choices} modelsKey={modelsKey} />
      ) : (
        <KeyPart modelsKey={modelsKey} />
      )}
    </>
  );
}
