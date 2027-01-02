// Writing a skill as a page, or a script's code and its tests. What is refused stays typed, with why.

import { type ReactNode, useId } from "react";

import { Button } from "@/components/button";
import { MarkdownField } from "@/components/markdown-field";
import { Working } from "@/components/progress";
import { Warning } from "@/components/surfaces";
import type { SkillText } from "./data";
import type { Edit } from "./use-edit";
import type { OneWrite } from "./use-sending";
import type { CodeText } from "./writes";

interface FormProps<Text> {
  edit: Edit<Text>;
  onType: (edit: Edit<Text>) => void;
  /** `over`: over what changed since. */
  onSave: (over: boolean) => void;
  onLeave: () => void;
  sending: OneWrite;
  /** "Save", or "Use it" for a change that waits. */
  save?: string;
}

function Area({
  label,
  hint,
  rows,
  code,
  value,
  onType,
  autoFocus,
}: {
  label: string;
  hint?: string;
  rows: number;
  code?: boolean;
  value: string;
  onType: (value: string) => void;
  autoFocus?: boolean;
}) {
  const id = useId();
  return (
    <div className="grid gap-1">
      <label className="label" htmlFor={id}>
        {label}
      </label>
      <textarea
        id={id}
        className={code ? "write code" : "write"}
        rows={rows}
        autoFocus={autoFocus}
        spellCheck={!code}
        aria-describedby={hint && `${id}-hint`}
        value={value}
        onChange={(event) => {
          onType(event.target.value);
        }}
      />
      {hint && (
        <span id={`${id}-hint`} className="small muted">
          {hint}
        </span>
      )}
    </div>
  );
}

function Form<Text>({
  label,
  working,
  children,
  edit,
  onSave,
  onLeave,
  sending: { busy, refused },
  save = "Save",
}: FormProps<Text> & { label: string; working?: string; children: ReactNode }) {
  return (
    <form
      className="sec"
      aria-label={label}
      onSubmit={(event) => {
        event.preventDefault();
        if (!busy) onSave(edit.conflict ?? false);
      }}
    >
      {children}
      {edit.conflict && (
        <Warning>
          This changed while you were writing, and yours isn&apos;t saved yet. Leave it to see what
          is there now, or save yours in its place.
        </Warning>
      )}
      {refused && <Warning>{refused}</Warning>}
      {busy && working && <Working words={working} />}
      <div className="flex flex-wrap gap-2">
        <Button action="confirm" variant="primary" type="submit" disabled={busy}>
          {edit.conflict ? "Save mine in its place" : save}
        </Button>
        <Button action="close" disabled={busy} onClick={onLeave}>
          Leave it
        </Button>
      </div>
    </form>
  );
}

export function SkillForm(props: FormProps<SkillText> & { title: string }) {
  const { edit, onType, title } = props;
  const type = (more: Partial<SkillText>) => {
    onType({ ...edit, text: { ...edit.text, ...more } });
  };
  return (
    <Form {...props} label={`Edit ${title}`}>
      <Area
        label="When I use it"
        hint="I read this to know when it helps. One or two sentences."
        rows={3}
        autoFocus
        value={edit.text.description}
        onType={(description) => {
          type({ description });
        }}
      />
      <MarkdownField
        label="How I do it"
        value={edit.text.body}
        onChange={(body) => {
          type({ body });
        }}
      />
    </Form>
  );
}

export function ScriptForm(props: FormProps<CodeText> & { title: string }) {
  const { edit, onType, title } = props;
  const type = (more: Partial<CodeText>) => {
    onType({ ...edit, text: { ...edit.text, ...more } });
  };
  return (
    <Form {...props} label={`Edit ${title}`} working="I'm running its checks">
      <Area
        label="Code"
        rows={20}
        code
        autoFocus
        value={edit.text.code}
        onType={(code) => {
          type({ code });
        }}
      />
      <Area
        label="Tests"
        hint="It is in use only once its tests pass."
        rows={12}
        code
        value={edit.text.tests}
        onType={(tests) => {
          type({ tests });
        }}
      />
    </Form>
  );
}
