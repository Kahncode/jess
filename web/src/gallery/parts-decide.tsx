import { useState } from "react";

import { ACTION_ICONS, type Action } from "@/components/actions";
import { ApprovalCard } from "@/components/approval";
import { Button } from "@/components/button";
import { DecisionCard } from "@/components/decision";
import { Fact } from "@/components/fact";
import { FailureCard } from "@/components/failure";
import { CodeInput, Field, JessBar, SecretField, SecretInput } from "@/components/field";
import { Icon } from "@/components/icon";
import { GuideResults, SetupGuide } from "@/components/guide";
import { InjectionCard } from "@/components/injection";
import { Markdown } from "@/components/markdown";
import { OutsideLink } from "@/components/outside-link";
import { Outside } from "@/components/surfaces";
import { UndoLine } from "@/components/undo-line";
import { BUCKET_GUIDES } from "@/guides/bucket";
import { homeRouteGuide } from "@/guides/home-route";
import { Answerable, Part } from "@/gallery/frame";
import {
  DENTIST,
  EMAIL,
  FAILED,
  GIFT,
  INJECTION,
  LISBON,
  MOVE,
  WEEKLY,
  WHICH,
} from "@/gallery/data";
import { FIRST, IMITATED, UNKNOWN } from "@/gallery/data-warnings";

const ignore = () => undefined;
const ACTIONS = Object.keys(ACTION_ICONS) as Action[];

/** Buttons and their icons. */
export function Buttons() {
  return (
    <>
      <Part name="Buttons">
        <div className="card">
          <div className="flex flex-wrap gap-2">
            <Button variant="primary" action="connect">
              Reconnect
            </Button>
            <Button action="later">Later</Button>
            <Button variant="delete" action="delete">
              Remove
            </Button>
          </div>
          <div className="flex flex-wrap gap-2">
            <Button small action="edit">
              Change
            </Button>
            <Button disabled>Can&apos;t yet</Button>
            <Button>07:00</Button>
          </div>
        </div>
      </Part>
      <Part name="One icon per action">
        <div className="card">
          <div className="flex flex-wrap gap-2">
            {ACTIONS.map((action) => (
              <Button key={action} small action={action}>
                {action}
              </Button>
            ))}
          </div>
        </div>
      </Part>
    </>
  );
}

/** As the shell's MicButton draws it (src/shell/adding/mic.tsx). */
const Mic = () => (
  <button type="button" className="mic" aria-label="Record" title="Record">
    <Icon name="mic" />
  </button>
);

/** Fields, plain and secret. */
export function Fields() {
  return (
    <>
      <Part name="Fields">
        <div className="card">
          <Field
            label="Amount in euros"
            defaultValue="60"
            inputMode="numeric"
            hint="Last year you spent 55."
          />
          <JessBar label="Ask Jess" onSubmit={ignore} />
          <JessBar label="Reply" onStop={ignore} />
          <JessBar label="Ask, or say it" mic={<Mic />} onSubmit={ignore} />
        </div>
      </Part>
      <Part name="Secret field: the value never comes back">
        <div className="card">
          <SecretField
            label="OpenRouter key"
            saved="02/12/26"
            hint="Kept in your vault. The model never sees it."
            onReplace={ignore}
          />
        </div>
      </Part>
      <Part name="Secret field: a new value">
        <div className="card">
          <SecretInput
            label="New OpenRouter key"
            hint="Goes straight to your vault. I never see it."
            onSave={() => Promise.resolve()}
            onClose={ignore}
          />
          <CodeInput label="Client secret" ref={null} secret hint="Goes straight to your vault." />
        </div>
      </Part>
    </>
  );
}

const [R2] = BUCKET_GUIDES;
const HOME = homeRouteGuide();

/** A setup guide, and its test in each state. */
export function Guides() {
  if (!R2) return null;
  return (
    <>
      <Part name="Setup guide">
        <SetupGuide guide={R2} values={{ name: "jess-backups", limit: "5 GB" }} onTest={ignore} />
      </Part>
      <Part name="Setup guide: a step that ends with what Jess has to show">
        <SetupGuide guide={HOME} inside={{ 3: <p>desk-computer</p> }} onTest={ignore} />
      </Part>
      <Part name="Its test: a failure names the step that fixes it">
        <div className="card">
          <GuideResults test={R2.test} results={{ write_read: "cannot_write" }} />
        </div>
      </Part>
    </>
  );
}

/** Decision cards in each template. */
export function Questions() {
  return (
    <>
      <Part name="Choose: one tap answers, then the next question takes its place">
        <Answerable
          render={(onDone) => <DecisionCard {...DENTIST} onAnswer={ignore} onDone={onDone} />}
        />
      </Part>
      <Part name="Choose, across: answered in a list of cards, it is ticked and folds">
        <Answerable
          render={(onDone) => <DecisionCard {...LISBON} fold onAnswer={ignore} onDone={onDone} />}
        />
      </Part>
      <Part name="Choose, with what a tick allows for good, and a quiet answer that changes nothing">
        <Answerable
          render={(onDone) => <DecisionCard {...WHICH} onAnswer={ignore} onDone={onDone} />}
        />
      </Part>
      <Part name="Confirm: buttons, marked by their fill">
        <Answerable
          render={(onDone) => <DecisionCard {...WEEKLY} onAnswer={ignore} onDone={onDone} />}
        />
      </Part>
      <Part name="Fill in: a decision with a value">
        <Answerable
          render={(onDone) => <DecisionCard {...GIFT} onAnswer={ignore} onDone={onDone} />}
        />
      </Part>
      <Part name="A failure: its failed mark, what that means, plain buttons">
        <Answerable
          render={(onDone) => <FailureCard {...FAILED} onAnswer={ignore} onDone={onDone} />}
        />
      </Part>
    </>
  );
}

/** The approval, with and without a warning. */
export function Approvals() {
  return (
    <>
      <Part name="Approval: the reserved frame, no pencil, no bounce">
        <Answerable
          render={(onDone) => <ApprovalCard {...EMAIL} onAnswer={ignore} onDone={onDone} />}
        />
      </Part>
      <Part name="Approval you can allow: no key sets the tick">
        <Answerable
          render={(onDone) => <ApprovalCard {...MOVE} onAnswer={ignore} onDone={onDone} />}
        />
      </Part>
      <Part name="Prompt injection: someone else's words, as text, never in the frame">
        <Answerable
          render={(onDone) => <InjectionCard {...INJECTION} onAnswer={ignore} onDone={onDone} />}
        />
      </Part>
      <Part name="Approval with a warning">
        <Answerable
          render={(onDone) => (
            <ApprovalCard
              {...{ ...EMAIL, quoted: undefined }}
              warning={
                <>
                  The text uses notes from <b>Northwind</b>, and this goes to <b>Contoso</b>.
                </>
              }
              onAnswer={ignore}
              onDone={onDone}
            />
          )}
        />
      </Part>
      <Part name="Large warning: not the address you know, and only no has a key">
        <Answerable
          render={(onDone) => <ApprovalCard {...IMITATED} onAnswer={ignore} onDone={onDone} />}
        />
      </Part>
      <Part name="Large warning: no address you know to send it to">
        <Answerable
          render={(onDone) => <ApprovalCard {...UNKNOWN} onAnswer={ignore} onDone={onDone} />}
        />
      </Part>
      <Part name="Approval with a note under a fact">
        <Answerable
          render={(onDone) => <ApprovalCard {...FIRST} onAnswer={ignore} onDone={onDone} />}
        />
      </Part>
    </>
  );
}

/** What comes after an answer, and what sits beside one. */
export function Around() {
  return (
    <>
      <Part name="Undo line">
        <UndoAfter />
      </Part>
      <Part name="Undo line of what still waits">
        <UndoLine
          text="Moving the event"
          seconds={8}
          after="Next time I'll just tell you."
          onUndo={ignore}
        />
      </Part>
      <Part name="Jess's text, as Markdown: a tag in it is only text">
        <div className="card">
          <Markdown
            text={
              "The quote is **€4,800**, as in *March*.\n\n- Setup, 4 days\n- Training, 2 days\n\nIt keeps <b>this</b> as text."
            }
          />
        </div>
      </Part>
      <Part name="From outside: never styled as Jess">
        <Outside source="Email from Contoso, 14/12/26">
          &quot;Could you send the revised quote before Thursday?&quot;
        </Outside>
        <p className="small">
          <OutsideLink href="https://mail.example/quote">Open the email</OutsideLink>
        </p>
      </Part>
      <Part name="How sure Jess is of a fact">
        <div className="card">
          <Fact text="Prefers morning trains" sureness="stated" how="You said so" />
          <Fact
            text="Works from home on Thursdays"
            sureness="inferred"
            how="Worked out from your calendar"
          />
          <Fact text="The office moves in March" sureness="claimed" how="An email says so" />
        </div>
      </Part>
    </>
  );
}

function UndoAfter() {
  const [undone, setUndone] = useState(false);
  return undone ? (
    <UndoLine text="Back on Thursday 14:00" />
  ) : (
    <UndoLine
      text="Moved to Saturday 10:00"
      onUndo={() => {
        setUndone(true);
      }}
    />
  );
}
