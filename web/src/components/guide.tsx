import { Fragment, type ReactNode, type SubmitEvent, useId } from "react";

import { Button } from "@/components/button";
import { Command } from "@/components/command";
import { Icon } from "@/components/icon";
import { Dot, Line, Lines, type Status } from "@/components/surfaces";
import type {
  Finding,
  Guide,
  GuideField,
  GuideStep,
  GuideTest,
  Results,
  Sentence,
} from "@/guides/guide";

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
        <span className="small muted">
          {field.hint ?? "Goes straight to your vault. I never see it."}
        </span>
      )}
    </div>
  );
}

type Values = Readonly<Record<string, string>>;
type Saved = Readonly<Record<string, ReactNode>>;

function Step({
  step,
  n,
  values,
  saved,
  inside,
  onStep,
}: {
  step: GuideStep<string>;
  n: number;
  values: Values;
  saved: Saved;
  inside: ReactNode;
  onStep: SetupGuideProps<string>["onStep"];
}) {
  return (
    <section
      className="sec"
      onFocusCapture={() => {
        onStep?.(n);
      }}
    >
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
        <div key={value} className="grid gap-1">
          {label && <span className="label">{label}</span>}
          <Command>{value}</Command>
        </div>
      ))}
      {step.then && (
        <p className="muted">
          <Words of={step.then} />
        </p>
      )}
      {step.fields?.map((field) =>
        field.id in saved ? (
          <Fragment key={field.id}>{saved[field.id]}</Fragment>
        ) : (
          <StepField key={field.id} field={field} value={values[field.id]} />
        ),
      )}
      {inside}
    </section>
  );
}

export interface SetupGuideProps<F extends string> {
  guide: Guide<F>;
  /** What the fields hold at first: never a secret. */
  values?: Partial<Record<F, string>>;
  /** Shown in place of a field whose value is saved already. */
  saved?: Partial<Record<F, ReactNode>>;
  /**
   * Told of what is typed in a field, never in a secret one: a link may depend on it, or another field, which `fillIn`
   * (lib/fill-in.ts) fills.
   */
  onTyped?: (field: F, value: string, form: HTMLFormElement) => void;
  /** The step you went to, from 1: a field or a link of it. */
  onStep?: ((step: number) => void) | undefined;
  /** The end of a step itself, by its number: what Jess has to show or ask there, such as a list only it knows. */
  inside?: Readonly<Record<number, ReactNode>>;
  /** Shown after a step, by its number: what to choose before the next one. */
  after?: Readonly<Record<number, ReactNode>>;
  /** In place of the test's button: what ends the page this guide is on, with a button that submits. */
  end?: ReactNode;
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

/** What a form's fields hold, without the spaces around it. */
function typedIn(form: HTMLFormElement): Record<string, string> {
  const typed: Record<string, string> = {};
  new FormData(form).forEach((value, name) => {
    if (typeof value === "string") typed[name] = value.trim();
  });
  return typed;
}

/**
 * A guide to what you set up outside Jess (features §18c): its numbered steps, each with one action and its link in the
 * sentence, then its test. A secret is read from its field when the test starts, and is in no state.
 */
export function SetupGuide<F extends string>({
  guide,
  values = {},
  saved = {},
  onTyped,
  onStep,
  inside = {},
  after = {},
  end,
  busy,
  again,
  onTest,
}: SetupGuideProps<F>) {
  const submit = (event: SubmitEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (busy) return;
    const form = event.currentTarget;
    onTest(typedIn(form), () => {
      form.querySelectorAll<HTMLInputElement>("input[type=password]").forEach((input) => {
        input.value = "";
      });
    });
  };
  return (
    <form
      className="page"
      onSubmit={submit}
      onInput={(event) => {
        const input = event.target;
        if (!(input instanceof HTMLInputElement) || input.type === "password") return;
        onTyped?.(input.name as F, input.value, event.currentTarget);
      }}
    >
      {guide.steps.map((step, i) => (
        <Fragment key={i}>
          <Step
            step={step}
            n={i + 1}
            values={values as Values}
            saved={saved as Saved}
            inside={inside[i + 1]}
            onStep={onStep}
          />
          {after[i + 1]}
        </Fragment>
      ))}
      {end}
      {!end && "button" in guide.test && (
        <div>
          <Button
            type="submit"
            action="run"
            variant={again ? "primary" : undefined}
            aria-disabled={busy ? true : undefined}
          >
            {guide.test.button}
          </Button>
        </div>
      )}
    </form>
  );
}

export interface Found extends Finding {
  id: string;
  ok: boolean;
  /** Its mark, when it is neither done nor failed. */
  status?: Status | undefined;
  /** What fixes it from here, at its end. */
  end?: ReactNode;
}

/** What a test found, line by line, in words. */
export function Findings({ found }: { found: readonly Found[] }) {
  return (
    <div role="status">
      <Lines>
        {found.map(({ id, ok, status, text, note, end }) => (
          <Line
            key={id}
            wrap={Boolean(end)}
            end={end}
            main={
              <span className="flex items-center gap-2">
                <Dot status={status ?? (ok ? "done" : "failed")} />
                <span>
                  {text}
                  {note && (
                    <>
                      <br />
                      <span className="small muted">
                        <Words of={typeof note === "string" ? [note] : note} />
                      </span>
                    </>
                  )}
                </span>
              </span>
            }
          />
        ))}
      </Lines>
    </div>
  );
}

/** What the test found, check by check: a failure names the step that fixes it, once if it stopped several checks. */
export function GuideResults<C extends string, P extends string>({
  test,
  results,
}: {
  test: GuideTest<C, P>;
  results: Results<C, P>;
}) {
  const checks = Object.keys(test.checks) as C[];
  const isRepeated = (check: C, i: number) =>
    results[check] !== null && checks.findIndex((each) => results[each] === results[check]) < i;
  const shown = checks.filter((check, i) => !isRepeated(check, i));
  const found = shown.map((check) => {
    const problem = results[check];
    return {
      id: check,
      ok: problem === null,
      ...(problem === null ? test.checks[check] : test.problems[problem]),
    };
  });
  return <Findings found={found} />;
}
