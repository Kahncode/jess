// Writing a page (jess-brain-2-forms.js): its text, without its file header. A save over a newer version shows both.

import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { ApiError } from "@/api/client";
import { Button } from "@/components/button";
import { MarkdownField } from "@/components/markdown-field";
import { Warning } from "@/components/surfaces";
import type { Draft } from "@/routes/projects/page/drafts";
import { Versions } from "@/routes/projects/page/versions";
import { type Page, pageQuery } from "./data";
import { splitHeader, withHeader } from "./text";
import type { PageDraft } from "./use-draft";
import { folderOf, notSaved } from "./words";
import { useBrainWrites } from "./writes";

function useSaving(page: Page, draft: PageDraft) {
  const writes = useBrainWrites();
  const queryClient = useQueryClient();
  const [refused, setRefused] = useState("");
  const [saving, setSaving] = useState(false);
  const save = async ({ body, base }: Draft) => {
    setRefused("");
    setSaving(true);
    try {
      await writes.save(page.path, withHeader(page.text, body), base);
      draft.set(null);
    } catch (error) {
      if (
        error instanceof ApiError &&
        ["page_changed", "page_not_found"].includes(error.code ?? "")
      ) {
        // Both are shown once the newer one is read
        await queryClient.invalidateQueries({ queryKey: pageQuery(page.path).queryKey });
        draft.set({ body, base, conflict: true });
      } else setRefused(notSaved(error));
    } finally {
      setSaving(false);
    }
  };
  return { save, saving, refused };
}

export function Editing({ page, draft }: { page: Page; draft: PageDraft }) {
  const { save, saving, refused } = useSaving(page, draft);
  const written = draft.value;
  if (!written) return null;
  const saved = splitHeader(page.text).body;
  const heading = (
    <div>
      <p className="small muted">{folderOf(page)}</p>
      <h1>{page.name}</h1>
    </div>
  );
  return (
    <>
      {written.conflict && heading}
      {written.conflict ? (
        <Versions
          question="This page changed while you were writing. Yours isn't saved yet: which do you keep?"
          mine={written.body}
          saved={saved}
          onKeepMine={() => void save({ body: written.body, base: page.version })}
          onKeepSaved={() => {
            draft.set(null);
          }}
          onBoth={() => {
            draft.set({ body: `${written.body.trimEnd()}\n\n${saved}`, base: page.version });
          }}
        />
      ) : (
        <form
          className="sec"
          onSubmit={(event) => {
            event.preventDefault();
            if (!saving) void save(written);
          }}
        >
          <MarkdownField
            label={page.name}
            heading={heading}
            autoFocus
            value={written.body}
            onChange={(body) => {
              draft.set({ ...written, body });
            }}
          />
          <p className="small muted">
            A line you write under Facts is something you said. [[Marta]] links to Marta&apos;s
            page.
          </p>
          <div className="flex flex-wrap gap-2">
            <Button action="confirm" variant="primary" type="submit" disabled={saving}>
              Save
            </Button>
            <Button
              action="close"
              onClick={() => {
                draft.set(null);
              }}
            >
              Leave it
            </Button>
          </div>
        </form>
      )}
      {refused && <Warning>{refused}</Warning>}
    </>
  );
}

const KINDS: Record<string, "person" | "company" | "project"> = {
  people: "person",
  companies: "company",
  projects: "project",
};

/** The page went while you were writing: what you wrote can be a page again. */
export function Gone({
  path,
  draft,
  onMade,
}: {
  path: string;
  draft: PageDraft;
  onMade: (path: string) => void;
}) {
  const writes = useBrainWrites();
  const [refused, setRefused] = useState("");
  const text = draft.value?.body ?? "";
  const name = (path.split("/").at(-1) ?? path).replace(/\.md$/, "");
  const add = async () => {
    try {
      const made = await writes.create({
        kind: KINDS[path.split("/")[0] ?? ""] ?? "note",
        name,
        text,
      });
      draft.set(null);
      onMade(made.path);
    } catch (error) {
      setRefused(notSaved(error));
    }
  };
  return (
    <>
      <h1>{name}</h1>
      <Warning>
        This page was renamed or deleted while you were writing. Yours isn&apos;t saved.
      </Warning>
      <textarea className="write" rows={16} aria-label={name} readOnly value={text} />
      <div className="flex flex-wrap gap-2">
        <Button action="add" onClick={() => void add()}>
          Add it as a page
        </Button>
        <Button
          action="close"
          onClick={() => {
            draft.set(null);
          }}
        >
          Leave it
        </Button>
      </div>
      {refused && <Warning>{refused}</Warning>}
    </>
  );
}
