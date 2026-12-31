// Where a part of your own is kept (jess-automations.js, "Writing a part"): a page of the brain, or a template that gets
// a copy each time or each week.

import { useQuery } from "@tanstack/react-query";
import { type ReactNode, useId } from "react";

import { Line, Lines } from "@/components/surfaces";
import { Switch } from "@/components/switch";
import { brainQuery } from "@/routes/brain/data";
import type { TypedPart } from "./typed-part";

const KEEP = "Keep what comes out of it";
const COPIES: Record<TypedPart["copy"], { pick: string; said: string }> = {
  each_week: { pick: "A new page each week", said: "A new page each week, from your template" },
  each_time: { pick: "A new page each time", said: "A new page each time, from your template" },
  page: { pick: "The page itself", said: "On one page, which it adds to" },
};

function Select({
  label,
  value,
  onPick,
  children,
}: {
  label: string;
  value: string;
  onPick: (value: string) => void;
  children: ReactNode;
}) {
  const id = useId();
  return (
    <div className="min-w-0 grid flex-1 basis-[200px] gap-1">
      <label className="label" htmlFor={id}>
        {label}
      </label>
      <select
        id={id}
        className="field"
        required
        value={value}
        onChange={(event) => {
          onPick(event.target.value);
        }}
      >
        {children}
      </select>
    </div>
  );
}

function Pages({
  page,
  label,
  onPick,
}: {
  page: string;
  label: string;
  onPick: (page: string) => void;
}) {
  const { data: brain } = useQuery(brainQuery);
  const folders = (brain?.folders ?? [])
    .map(({ path, pages }) => ({
      path,
      pages: pages.filter((each) => each.path !== brain?.core_facts),
    }))
    .filter(({ pages }) => pages.length);
  const there = folders.some(({ pages }) => pages.some((each) => each.path === page));
  return (
    <Select label={label} value={page} onPick={onPick}>
      <option value="">Pick a page</option>
      {page && brain && !there && <option value={page}>The page is gone</option>}
      {folders.map(({ path, pages }) => (
        <optgroup key={path} label={path || "Brain"}>
          {pages.map((each) => (
            <option key={each.path} value={each.path}>
              {each.name}
            </option>
          ))}
        </optgroup>
      ))}
    </Select>
  );
}

function hint({ copy, page }: TypedPart): string {
  if (copy === "page")
    return "I add a line to its history. If you marked parts of it for me, I fill only those.";
  const folder = page.split("/").slice(0, -1).join("/");
  const goes = page ? ` New pages go in ${folder || "the brain"}, beside the template.` : "";
  return `I fill only the parts of the template you marked for me.${goes}`;
}

interface KeptOnProps {
  typed: TypedPart;
  onType: (typed: TypedPart) => void;
}

/** Which page or template, and what becomes of it. */
function Where({ typed, onType }: KeptOnProps) {
  return (
    <>
      <div className="flex flex-wrap gap-3">
        <Pages
          label={typed.copy === "page" ? "Page" : "Template"}
          page={typed.page}
          onPick={(page) => {
            onType({ ...typed, page });
          }}
        />
        <Select
          label="Goes in"
          value={typed.copy}
          onPick={(copy) => {
            onType({ ...typed, copy: copy as TypedPart["copy"] });
          }}
        >
          {Object.entries(COPIES).map(([copy, { pick }]) => (
            <option key={copy} value={copy}>
              {pick}
            </option>
          ))}
        </Select>
      </div>
      <p className="small muted">{hint(typed)}</p>
    </>
  );
}

export function KeptOn({ typed, onType }: KeptOnProps) {
  return (
    <>
      <Lines>
        <Line
          main={KEEP}
          note={typed.keep ? COPIES[typed.copy].said : "On a page of the brain"}
          end={
            <Switch
              label={KEEP}
              on={typed.keep}
              onChange={(keep) => {
                onType({ ...typed, keep });
              }}
            />
          }
        />
      </Lines>
      {typed.keep && <Where typed={typed} onType={onType} />}
    </>
  );
}
