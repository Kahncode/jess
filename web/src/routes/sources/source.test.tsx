// A source open (features §5b): at its passage, as text alone, and deleted once you confirmed it.

import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import type { Schemas } from "@/api/client";
import { renderAt } from "@/test/app";
import { fakeCaptures } from "@/test/fake-captures";
import { pages, readsSource, source } from "@/test/fake-sources";
import { type Answer, fakeEventSource } from "@/test/fakes";

beforeEach(() => {
  fakeEventSource();
});

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

function open(there: Schemas["SourceText"], passage?: number, more: Record<string, Answer> = {}) {
  let kept: typeof there | null = there;
  const deleted: string[] = [];
  fakeCaptures({
    "GET /api/sources/*": readsSource(() => kept),
    "DELETE /api/sources/*": (url) => {
      deleted.push(url.pathname);
      kept = null;
      return Response.json({ change_set_id: "c", summary: "Deleted", value: null });
    },
    ...more,
  });
  const at = passage === undefined ? "" : `?passage=${String(passage)}`;
  return { deleted, ...renderAt(`/sources/lease${at}`) };
}

it("opens a passage at its place in a long document, with the rest around it", async () => {
  const texts = Array.from({ length: 250 }, (_, i) => `Words of page ${String(i + 1)}.`);
  open(source("lease", { passages: pages(texts) }), 142);
  const marked = await screen.findByText("Words of page 143.");
  expect(marked.tagName).toBe("MARK");
  expect(marked).toHaveFocus();
  expect(screen.queryByText("Words of page 1.")).toBeNull();

  fireEvent.click(screen.getByRole("button", { name: "Show what comes before" }));
  expect(await screen.findByText("Words of page 1.")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Show more" }));
  expect(await screen.findByText("Words of page 250.")).toBeVisible();
  expect(screen.queryByRole("button", { name: /^Show/ })).toBeNull();
});

it("keeps the excerpts of a thread apart, though one began where the other ended", async () => {
  const texts = ["Friday is enough for the quote.", "They pay in two parts."];
  const ends = [0, 38, 61];
  const passages = pages(texts).map((each, i) => ({
    ...each,
    label: "Marta, 10/12",
    start: ends[i] ?? 0,
    end: ends[i + 1] ?? 0,
  }));
  open(source("lease", { kind: "thread", linked: true, name: "Next quarter", passages }));
  const text = await screen.findByText(/Friday is enough/);
  expect(text.textContent).toBe("Friday is enough for the quote.\n\nThey pay in two parts.");
});

it("shows a saved page's code, and its name, as text", async () => {
  const code = `<img src=x onerror="alert(1)"><script>alert(2)</script> **bold**`;
  const { container } = open(
    source("lease", { name: "<b>Offer</b>.html", passages: pages([code]) }),
  );
  expect(await screen.findByText(code)).toBeVisible();
  expect(screen.getByRole("heading", { name: "<b>Offer</b>.html" })).toBeVisible();
  expect(container.querySelector("main script, main img, main b, main strong")).toBeNull();
  const download = screen.getByRole("link", { name: "Download <b>Offer</b>.html" });
  expect(download).toHaveAttribute("href", "/api/sources/lease/file");
  expect(download).toHaveAttribute("download");
});

it("offers to download a file it can't read, and deletes it for good once you confirm", async () => {
  const { deleted, router } = open(source("lease", { name: "tools.zip", state: "unreadable" }));
  expect(
    await screen.findByText(/I couldn't work out how to read this kind of file/),
  ).toBeVisible();
  expect(screen.getByRole("link", { name: "Download tools.zip" })).toBeVisible();

  fireEvent.click(screen.getByRole("button", { name: "Delete" }));
  const dialog = screen.getByRole("dialog", { name: 'Delete "tools.zip"?' });
  expect(within(dialog).getByText(/you kept from it stay/)).toBeVisible();
  expect(deleted).toEqual([]);
  fireEvent.click(within(dialog).getByRole("button", { name: "Delete" }));
  await waitFor(() => {
    expect(router.state.location.pathname).toBe("/brain");
  });
  expect(deleted).toEqual(["/api/sources/lease"]);
});
