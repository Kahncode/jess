import { type SubmitEvent, useId } from "react";

import { Button } from "@/components/button";
import { Command } from "@/components/command";
import { Icon } from "@/components/icon";
import { Dot, Line, Lines } from "@/components/surfaces";
import type { Guide, GuideField, GuideStep, GuideTest, Results, Sentence } from "@/guides/guide";

function Words({ of }: { of: Sentence }) {
  return of.map((part) =>
    typeof part === "string" ? (
      part
    ) : (
      <a key={part.text} className="link" href={part.href} target="_blank" rel="noreferrer">
        {part.text}
      </a>
    ),
  );
}

function StepField({ field, value }: { field: GuideField<string>; value: string | undefined }) {
  const id = useId();
  return (
    <div className="grid gap-1">
      <label className="label" htmlFor={id}>
        {field.label}
      </label>
      <span className={field.secret ? "field secret" : "field"}>
        {field.secret && <Icon name="lock" />}
        <input
          id={id}
          name={field.id}
          type={field.secret ? "password" : "text"}
          defaultValue={field.secret ? undefined : value}
          placeholder={field.placeholder}
          pattern={field.pattern?.source}
          title={field.pattern?.words}
          required
          maxLength={500}
          autoComplete="off"
          autoCapitalize="none"
          spellCheck={false}
        />
      </span>
      {field.secret && (
        <span className="small muted">Goes straight to your vault. I never see it.</span>
      )}
    </div>
  );
}

function Step({
  step,
  n,
  values,
}: {
  step: GuideStep<string>;
  n: number;
  values: Readonly<Record<string, string>>;
}) {
  return (
    <section className="sec">
      <div>
        <h3>
          <span className="num">{n}.</span> {step.title}
        </h3>
        {step.line && (
          <p className="muted">
            <Words of={step.line} />
          </p>
        )}
      </div>
      {step.copy?.map(({ label, value }) => (
        <div key={label} className="grid gap-1">
          <span className="label">{label}</span>
          <Command>{value}</Command>
        </div>
      ))}
      {step.fields?.map((field) => (
        <StepField key={field.id} field={field} value={values[field.id]} />
      ))}
    </section>
  );
}

/** The button that ends the guide: its test, or the sign-in on their site. */
function End({
  test,
  busy,
  again,
}: {
  test: Guide["test"];
  busy: boolean | undefined;
  again: boolean | undefined;
}) {
  if ("none" in test) return null;
  const signsIn = "signIn" in test;
  return (
    <div>
      <Button
        type="submit"
        action={signsIn ? "connect" : "run"}
        variant={signsIn || again ? "primary" : undefined}
        aria-disabled={busy ? true : undefined}
      >
        {signsIn ? test.signIn : test.button}
      </Button>
    </div>
  );
}

export interface SetupGuideProps<F extends string> {
  guide: Guide<F>;
  /** What the fields hold at first: never a secret. */
  values?: Partial<Record<F, string>>;
  /** The test is under way: pressing again does nothing. */
  busy?: boolean;
  /** The button is the page's next step: the last test failed. */
  again?: boolean;
  /**
   * Start the test with what was typed. The fields keep it, so a test that failed is tried again without typing;
   * `clear` empties the secret ones, once saved.
   */
  onTest: (values: Record<F, string>, clear: () => void) => void;
}

/**
 * A guide to what you set up outside Jess (features §18c): its numbered steps, each with one action and its link in the
 * sentence, then its test. A secret is read from its field when the test starts, and is in no state.
 */
export function SetupGuide<F extends string>({
  guide,
  values = {},
  busy,
  again,
  onTest,
}: SetupGuideProps<F>) {
  const submit = (event: SubmitEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (busy) return;
    const form = event.currentTarget;
    const typed: Record<string, string> = {};
    new FormData(form).forEach((value, name) => {
      if (typeof value === "string") typed[name] = value.trim();
    });
    onTest(typed, () => {
      form.querySelectorAll<HTMLInputElement>("input[type=password]").forEach((input) => {
        input.value = "";
      });
    });
  };
  return (
    <form className="page" onSubmit={submit}>
      {guide.steps.map((step, i) => (
        <Step key={i} step={step} n={i + 1} values={values as Readonly<Record<string, string>>} />
      ))}
      <End test={guide.test} busy={busy} again={again} />
    </form>
  );
}

/** What the test found, check by check: a failure names the step that fixes it. */
export function GuideResults<C extends string, P extends string>({
  test,
  results,
}: {
  test: GuideTest<C, P>;
  results: Results<C, P>;
}) {
  return (
    <div role="status">
      <Lines>
        {(Object.keys(test.checks) as C[]).map((check) => {
          const found = results[check];
          const { text, note } = found === null ? test.checks[check] : test.problems[found];
          return (
            <Line
              key={check}
              main={
                <span className="flex items-center gap-2">
                  <Dot status={found === null ? "done" : "failed"} />
                  <span>
                    {text}
                    {note && (
                      <>
                        <br />
                        <span className="small muted">{note}</span>
                      </>
                    )}
                  </span>
                </span>
              }
            />
          );
        })}
      </Lines>
    </div>
  );
}
