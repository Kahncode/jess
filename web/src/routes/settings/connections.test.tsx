import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { opensSecret } from "@/routes/settings/connections-data";
import { renderAt } from "@/test/app";
import { fakeEventSource } from "@/test/fakes";
import { fakeSettings, secret } from "@/test/fake-settings";

const VALUE = "sk-typed-4f1d";

beforeEach(() => {
  fakeEventSource();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

it("lists the secrets of no connection, and says where the open one goes", async () => {
  fakeSettings({
    secrets: [
      secret("a", "OpenRouter key"),
      {
        ...secret("b", "Backup bucket key"),
        kind: "bucket_key",
        allowed_hosts: ["s3.example.com"],
      },
      secret("c", "Slack token", false),
    ],
  });
  renderAt("/settings/connections");

  const list = await screen.findByRole("region", { name: "Keys and logins" });
  expect(
    within(list)
      .getAllByRole("button")
      .map((row) => row.textContent),
  ).toEqual(["OpenRouter key", "Backup bucket key"]);
  fireEvent.click(within(list).getByRole("button", { name: "Backup bucket key" }));

  const pane = await screen.findByRole("region", { name: "Backup bucket key" });
  expect(pane).toHaveTextContent("Goes only toyour bucket at s3.example.com");
});

it("posts a new value to its one-time path alone, and keeps it nowhere on the page", async () => {
  const jess = fakeSettings({ secrets: [secret("a", "OpenRouter key")] });
  const card = { kind: "secrets.expiring", matter_key: "secrets.expiring:a" };
  // As "Replace it" on its card opens it
  const address = opensSecret(card, { template: "choose", option: "renew" });
  const { queryClient } = renderAt(address ?? "");

  const field = await screen.findByLabelText("New OpenRouter key");
  fireEvent.change(field, { target: { value: ` ${VALUE}\n` } });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));

  await waitFor(() => {
    expect(screen.queryByLabelText("New OpenRouter key")).toBeNull();
  });
  expect(jess.writes).toEqual([
    ["POST /api/secrets/a/fields", {}],
    ["POST /api/secure-fields/once", VALUE],
  ]);
  const cached = queryClient.getQueryCache().getAll();
  expect(JSON.stringify(cached.map((query) => query.state.data))).not.toContain(VALUE);
  expect(document.documentElement.outerHTML).not.toContain(VALUE);
});

it.each([
  ["opens a connection's secret, which the list leaves out", "b", ["Slack token"]],
  ["opens no other secret in place of one that is gone", "gone", []],
])("%s", async (_, id, open) => {
  fakeSettings({ secrets: [secret("a", "OpenRouter key"), secret("b", "Slack token", false)] });
  renderAt(`/settings/connections?open=${id}&replace=true`);

  await screen.findByRole("region", { name: "Keys and logins" });
  const panes = screen.queryAllByRole("region", { name: /^(OpenRouter key|Slack token)$/ });
  expect(panes.map((pane) => pane.getAttribute("aria-label"))).toEqual(open);
  expect(screen.queryAllByLabelText(/^New /)).toHaveLength(open.length);
});

it("deletes a secret only once confirmed, with nothing to undo", async () => {
  const jess = fakeSettings({ secrets: [secret("a", "OpenRouter key")] });
  renderAt("/settings/connections?open=a");

  fireEvent.click(await screen.findByRole("button", { name: "Delete" }));
  expect(jess.writes).toEqual([]);
  const dialog = screen.getByRole("dialog", { name: "Delete OpenRouter key?" });
  fireEvent.click(within(dialog).getByRole("button", { name: "Delete" }));

  expect(await screen.findByText("Deleted OpenRouter key")).toBeInTheDocument();
  expect(jess.writes).toEqual([["DELETE /api/secrets/a", undefined]]);
  expect(screen.queryByRole("button", { name: /Undo/ })).toBeNull();
  expect(await screen.findByText(/None yet/)).toBeInTheDocument();
});
