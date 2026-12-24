// How full a day gets (D85, setup-rules.js): the three rules Jess starts with. They are rules like the others.

import { useState } from "react";

import type { Rules } from "./data";
import { RuleForm } from "./form";
import { PACE, type Pace, paceRule } from "./pace-rules";
import { RuleRow } from "./row";

/** One removed elsewhere, such as by an Undo. */
function Unset({ pace: { kind, name }, rules }: { pace: Pace; rules: Rules }) {
  const [editing, setEditing] = useState(false);
  return (
    <div className="rule" role="group" aria-label={name}>
      <span>{name}</span>
      <button
        type="button"
        className="btn sm"
        aria-expanded={editing}
        onClick={() => {
          setEditing(!editing);
        }}
      >
        Not set
      </button>
      {editing && (
        <RuleForm
          title={name}
          kind={kind}
          onSave={(parameters) => {
            setEditing(false);
            void rules.add(parameters);
          }}
          onClose={() => {
            setEditing(false);
          }}
        />
      )}
    </div>
  );
}

export function PaceRules({ rules }: { rules: Rules }) {
  if (!rules.rules) return null;
  const all = rules.rules;
  return (
    <div className="rules">
      {PACE.map((pace) => {
        const rule = paceRule(all, pace.kind);
        if (!rule) return <Unset key={pace.kind} pace={pace} rules={rules} />;
        const { name, note } = pace;
        return (
          <RuleRow
            key={pace.kind}
            rule={rule}
            rules={rules}
            name={name}
            fixed
            {...(note && { note })}
          />
        );
      })}
    </div>
  );
}
