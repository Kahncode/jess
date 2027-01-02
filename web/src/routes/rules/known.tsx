// The rules of the kinds Jess knows (setup-rules.js), whichever page set them, and adding one: its kind, then what it
// applies to and its value.

import { useQuery } from "@tanstack/react-query";
import { useId, useState } from "react";

import { Button } from "@/components/button";
import { isProject, itemsQuery } from "@/routes/projects/data";
import { OPEN } from "@/routes/projects/statuses";
import { spacesQuery } from "@/shell/queries";
import type { Kind, Rules, Scope } from "./data";
import { RuleForm } from "./form";
import { isPace } from "./pace-rules";
import { RuleRow } from "./row";
import { MODES } from "./words";

const KINDS: { kind: Kind; label: string }[] = [
  { kind: "hours", label: "Hours" },
  { kind: "gap", label: "Gap" },
  { kind: "no_go", label: "No-go time" },
  { kind: "limit_day", label: "Limit a day" },
  { kind: "limit_travel_day", label: "Limit a travel day" },
  { kind: "limit_week", label: "Limit a week" },
  { kind: "longest_task", label: "Longest task" },
  { kind: "preferred", label: "Preferred time" },
];

const EVERYTHING = "";

/** What a choice of the list stands for: "space:<id>", "mode:call", "item:<id>", or everything. */
function scopeOf(choice: string): Scope {
  const [what, id = ""] = choice.split(":");
  if (what === "space") return { space_id: id };
  if (what === "item") return { item_id: id };
  return what === "mode" ? { mode: id as NonNullable<Scope["mode"]> } : {};
}

function Group({ label, options }: { label: string; options: [string, string][] }) {
  if (!options.length) return null;
  return (
    <optgroup label={label}>
      {options.map(([value, name]) => (
        <option key={value} value={value}>
          {name}
        </option>
      ))}
    </optgroup>
  );
}

function AppliesTo({ value, onChange }: { value: string; onChange: (value: string) => void }) {
  const id = useId();
  const { data: spaces = [] } = useQuery(spacesQuery);
  const { data: items = [] } = useQuery(itemsQuery(false));
  const projects = items.filter((item) => isProject(item) && OPEN.includes(item.status));
  return (
    <div className="grid gap-1">
      <label className="label" htmlFor={id}>
        For
      </label>
      <select
        id={id}
        className="field"
        value={value}
        onChange={(event) => {
          onChange(event.target.value);
        }}
      >
        <option value={EVERYTHING}>Everything</option>
        <Group label="Spaces" options={spaces.map((s) => [`space:${s.id}`, s.name])} />
        <Group
          label="Kinds of work"
          options={Object.entries(MODES).map(([mode, name]) => [`mode:${mode}`, name])}
        />
        <Group label="Projects" options={projects.map((p) => [`item:${p.id}`, p.title])} />
      </select>
    </div>
  );
}

function AddRule({ rules }: { rules: Rules }) {
  const [kind, setKind] = useState<Kind | null>(null);
  const [scope, setScope] = useState(EVERYTHING);
  const chosen = KINDS.find((each) => each.kind === kind);
  const close = () => {
    setKind(null);
    setScope(EVERYTHING);
  };
  return (
    <>
      <div className="flex flex-wrap items-center gap-2">
        <span className="small muted">Add</span>
        {KINDS.map((each) => (
          <Button
            key={each.kind}
            small
            aria-expanded={each.kind === kind}
            onClick={() => {
              setKind(each.kind === kind ? null : each.kind);
            }}
          >
            {each.label}
          </Button>
        ))}
      </div>
      {chosen && (
        <RuleForm
          key={chosen.kind}
          title={chosen.label}
          kind={chosen.kind}
          adding
          before={<AppliesTo value={scope} onChange={setScope} />}
          onSave={(parameters) => {
            void rules.add(parameters, scopeOf(scope)).then((saved) => {
              if (saved) close();
            });
          }}
          onClose={close}
        />
      )}
    </>
  );
}

export function KnownRules({ rules }: { rules: Rules }) {
  if (!rules.rules) return null;
  const all = rules.rules;
  return (
    <>
      <div className="rules">
        {all
          .filter((rule) => !isPace(all, rule))
          .map((rule) => (
            <RuleRow key={rule.id} rule={rule} rules={rules} />
          ))}
      </div>
      <AddRule rules={rules} />
      <p className="small muted">Meetings are never planned over.</p>
    </>
  );
}
