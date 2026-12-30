// One rule (setup-rules.js): what it says, its value, which opens its form, and how strict it is.

import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { useState } from "react";

import { Button } from "@/components/button";
import { Segmented } from "@/components/segmented";
import { Switch } from "@/components/switch";
import { windowsQuery } from "@/routes/windows/data";
import { useFormat } from "@/shell/format";
import type { Rule, Rules } from "./data";
import { RuleForm } from "./form";
import { capital, STRENGTHS, subjectOf, wordsOf } from "./words";

/** What it applies to, then what it says: a project's opens its page. */
function Name({ rule, says }: { rule: Rule; says: string }) {
  const subject = subjectOf(rule);
  const item = rule.applies_to.item_id;
  if (!subject) return capital(says);
  return (
    <>
      {item ? (
        <Link to="/projects/$itemId" params={{ itemId: item }}>
          {subject}
        </Link>
      ) : (
        subject
      )}
      , {says}
    </>
  );
}

function HowStrict({ rule, rules }: { rule: Rule; rules: Rules }) {
  return (
    <Segmented
      label="How strict"
      segments={STRENGTHS}
      value={rule.strength}
      onChange={(id) => {
        const strength = STRENGTHS.find((each) => each.id === id)?.id;
        if (strength && strength !== rule.strength) void rules.change(rule, { strength });
      }}
    />
  );
}

/** One in your own words: on or off, and how strict. It says something else only through another yes to its card. */
function OwnWordsRow({ rule, rules, said }: { rule: Rule; rules: Rules; said: string }) {
  const note = [subjectOf(rule), rule.is_on ? null : "Off"].filter(Boolean).join(", ");
  return (
    <div className="rule" role="group" aria-label={said}>
      <span>
        “{said}”
        {note && (
          <>
            <br />
            <span className="small muted">{note}</span>
          </>
        )}
      </span>
      <span className="flex items-center gap-2">
        <Switch
          label="Follow this rule"
          on={rule.is_on}
          onChange={(on) => void rules.change(rule, { is_on: on })}
        />
        <Button small onClick={() => void rules.remove(rule)}>
          Remove
        </Button>
      </span>
      <HowStrict rule={rule} rules={rules} />
    </div>
  );
}

export function RuleRow({
  rule,
  rules,
  name,
  note,
  fixed,
}: {
  rule: Rule;
  rules: Rules;
  /** In place of its usual words. */
  name?: string;
  note?: string;
  /** One of the defaults of how full a day gets: changed, never removed. */
  fixed?: boolean;
}) {
  const format = useFormat();
  const { data: windows = [] } = useQuery(windowsQuery);
  const [editing, setEditing] = useState(false);
  const subject = subjectOf(rule);
  const words = wordsOf(format, rule.parameters, windows, subject === null);
  const shownNote = note ?? words.note;
  const title = name ?? capital([subject, words.says].filter(Boolean).join(", "));
  const parameters = rule.parameters;
  if (parameters.kind === "own_words")
    return <OwnWordsRow rule={rule} rules={rules} said={parameters.words} />;
  const close = () => {
    setEditing(false);
  };
  return (
    <div className="rule" role="group" aria-label={title}>
      <span>
        {name ?? <Name rule={rule} says={words.says} />}
        {shownNote && (
          <>
            <br />
            <span className="small muted">{shownNote}</span>
          </>
        )}
      </span>
      <button
        type="button"
        className="btn sm num"
        aria-expanded={editing}
        aria-label={`Change it: ${words.value}`}
        onClick={() => {
          setEditing(!editing);
        }}
      >
        {words.value}
      </button>
      <HowStrict rule={rule} rules={rules} />
      {editing && (
        <RuleForm
          title={title}
          kind={parameters.kind}
          parameters={parameters}
          onSave={(changed) => {
            close();
            void rules.change(rule, { parameters: changed });
          }}
          onRemove={fixed ? undefined : () => void rules.remove(rule)}
          onClose={close}
        />
      )}
    </div>
  );
}
