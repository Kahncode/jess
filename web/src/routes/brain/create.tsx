// A new page (jess-brain-2-forms.js): its name, what it is about, and what you know.

import { useState } from "react";

import { Button } from "@/components/button";
import { Field } from "@/components/field";
import { MarkdownField } from "@/components/markdown-field";
import { PageLinks } from "@/components/page-links";
import { Segmented } from "@/components/segmented";
import { Warning } from "@/components/surfaces";
import type { Schemas } from "@/api/client";
import { KINDS, notSaved } from "./words";
import { useBrainWrites } from "./writes";

const OFFERED = ["note", "person", "company", "project"] as const;
// Which pages it will lead to is known once it is saved: until then a link is its name
const NO_PAGES = new Map<string, string | null>();

export function NewPage({
  onMade,
  onClose,
}: {
  onMade: (path: string, replace: boolean) => void;
  onClose: () => void;
}) {
  const writes = useBrainWrites();
  const [page, setPage] = useState<Schemas["CreatePage"]>({ name: "", kind: "note", text: "" });
  const [refused, setRefused] = useState("");
  const [saving, setSaving] = useState(false);
  const add = async () => {
    setRefused("");
    setSaving(true);
    try {
      const made = await writes.create({ ...page, name: page.name.trim() });
      onMade(made.path, true);
    } catch (error) {
      setRefused(notSaved(error));
      setSaving(false);
    }
  };
  return (
    <>
      <h1>New page</h1>
      <form
        className="read grid gap-4"
        onSubmit={(event) => {
          event.preventDefault();
          if (page.name.trim() && !saving) void add();
        }}
      >
        <Field
          label="Name"
          placeholder="Boiler prices"
          maxLength={100}
          autoComplete="off"
          required
          autoFocus
          value={page.name}
          onChange={(event) => {
            setPage({ ...page, name: event.target.value });
          }}
        />
        <div className="grid gap-1">
          <span className="label">Kind</span>
          <Segmented
            label="Kind"
            segments={OFFERED.map((id) => ({ id, label: KINDS[id] }))}
            value={page.kind}
            onChange={(id) => {
              setPage({ ...page, kind: id as Schemas["PageKind"] });
            }}
          />
        </div>
        <PageLinks value={NO_PAGES}>
          <MarkdownField
            label="What you know"
            value={page.text}
            onChange={(text) => {
              setPage({ ...page, text });
            }}
          />
        </PageLinks>
        {refused && <Warning>{refused}</Warning>}
        <div className="flex flex-wrap gap-2">
          <Button action="add" variant="primary" type="submit" disabled={saving}>
            Add
          </Button>
          <Button action="close" onClick={onClose}>
            Leave it
          </Button>
        </div>
      </form>
    </>
  );
}
