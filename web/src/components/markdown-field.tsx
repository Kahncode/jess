// Where a text in Markdown is written (features §3): Write, and Preview as it will look once saved. It keeps nothing:
// what is typed, its draft and its save are the screen's.

import { type ReactNode, useId, useLayoutEffect, useRef, useState } from "react";

import { Markdown } from "@/components/markdown";
import { Segmented } from "@/components/segmented";

export interface MarkdownFieldProps {
  /** What is written: "Notes". */
  label: string;
  /** Shown in place of the label, when it is a heading. */
  heading?: ReactNode | undefined;
  value: string;
  onChange: (value: string) => void;
  autoFocus?: boolean | undefined;
}

export function MarkdownField({ label, heading, value, onChange, autoFocus }: MarkdownFieldProps) {
  const id = useId();
  const [side, setSide] = useState("write");
  const area = useRef<HTMLTextAreaElement>(null);
  // The text area stays, hidden, with what is selected in it. How far it was scrolled is lost with its box
  const scrolled = useRef(0);
  const writing = side === "write";
  useLayoutEffect(() => {
    if (writing && area.current) area.current.scrollTop = scrolled.current;
  }, [writing]);
  return (
    <div className="md-field">
      <div className="head">
        {heading ?? (
          <label className="label" htmlFor={id}>
            {label}
          </label>
        )}
        <Segmented
          label={`${label}, as`}
          segments={[
            { id: "write", label: "Write" },
            { id: "preview", label: "Preview" },
          ]}
          value={side}
          onChange={(next) => {
            if (writing) scrolled.current = area.current?.scrollTop ?? 0;
            setSide(next);
          }}
        />
      </div>
      <textarea
        ref={area}
        id={id}
        aria-label={`${label}, in Markdown`}
        hidden={!writing}
        autoFocus={autoFocus}
        value={value}
        onChange={(event) => {
          onChange(event.target.value);
        }}
      />
      {!writing && (
        <div className="preview">
          {value.trim() ? (
            <Markdown page text={value} />
          ) : (
            <p className="muted">Nothing written yet.</p>
          )}
        </div>
      )}
    </div>
  );
}
